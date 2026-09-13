"""Local adjusted-price exchange file. No network or import-time filesystem work."""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile

import pandas as pd

SNAPSHOT_PATH = Path(__file__).resolve().parents[1] / "logs" / "advisor_adjusted_prices.json"
CONTRACT = "chronos.adjusted_prices.v1"
MAX_BYTES = 16_000_000
MAX_CELLS = 500_000


class PriceSnapshotError(RuntimeError):
    pass


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _safe(path):
    for entry in (path, *path.parents):
        if entry.is_symlink() or (hasattr(entry, "is_junction") and entry.is_junction()):
            raise PriceSnapshotError("PRICE_SNAPSHOT_LINK_NOT_ALLOWED")


def _validate(payload):
    if not isinstance(payload, dict) or payload.get("contract") != CONTRACT:
        raise PriceSnapshotError("PRICE_SNAPSHOT_CONTRACT_INVALID")
    if payload.get("provider") != "YAHOO_FINANCE_YFINANCE" or payload.get("auto_adjust") is not True:
        raise PriceSnapshotError("PRICE_SNAPSHOT_NOT_DECLARED_ADJUSTED")
    fetched = datetime.fromisoformat(payload["fetched_at"])
    if fetched.tzinfo is None or fetched > datetime.now(timezone.utc):
        raise PriceSnapshotError("PRICE_SNAPSHOT_FETCH_TIME_INVALID")
    start = date.fromisoformat(payload["requested_start"])
    columns, dates, values = payload["tickers"], payload["dates"], payload["values"]
    if (not columns or not dates or len(columns) > 100 or len(dates) > 20_000 or
            len(columns) * len(dates) > MAX_CELLS or len(values) != len(dates) or
            columns != sorted(set(columns)) or any(not re.fullmatch(r"[A-Z^][A-Z0-9.^=-]{0,15}", c) for c in columns) or
            dates != sorted(set(dates))):
        raise PriceSnapshotError("PRICE_SNAPSHOT_SHAPE_INVALID")
    for day, row in zip(dates, values):
        if date.fromisoformat(day) < start or date.fromisoformat(day) > fetched.date() or len(row) != len(columns):
            raise PriceSnapshotError("PRICE_SNAPSHOT_DATE_OR_ROW_INVALID")
        for value in row:
            if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or value <= 0):
                raise PriceSnapshotError("PRICE_SNAPSHOT_PRICE_INVALID")
    return pd.DataFrame(values, index=pd.to_datetime(dates), columns=columns, dtype=float)


def save_snapshot(prices: pd.DataFrame, requested_start: str) -> str:
    """Only called after the UI's explicit download/save button; no DB writes."""
    if os.environ.get("CHRONOS_FORCE_READ_ONLY", "").strip().lower() in {"1", "true", "yes", "on"}:
        raise PriceSnapshotError("PRICE_SNAPSHOT_READ_ONLY")
    if prices.size > MAX_CELLS:
        raise PriceSnapshotError("PRICE_SNAPSHOT_SIZE_LIMIT")
    # Preserve actual download provenance carried through the one-hour UI cache.
    if prices.attrs.get("provider") != "YAHOO_FINANCE_YFINANCE" or prices.attrs.get("auto_adjust") is not True:
        raise PriceSnapshotError("PRICE_SNAPSHOT_PROVENANCE_MISSING")
    if prices.attrs.get("requested_start") != requested_start:
        raise PriceSnapshotError("PRICE_SNAPSHOT_REQUEST_MISMATCH")
    frame = prices.sort_index().sort_index(axis=1)
    payload = {"contract": CONTRACT, "provider": prices.attrs["provider"], "auto_adjust": True,
               "requested_start": requested_start, "fetched_at": prices.attrs["fetched_at"],
               "tickers": list(frame.columns), "dates": [str(day.date()) for day in frame.index],
               "values": [[None if pd.isna(v) else float(v) for v in row] for row in frame.to_numpy()]}
    _validate(payload)
    checksum = hashlib.sha256(_encode(payload)).hexdigest()
    encoded = _encode({"payload": payload, "payload_sha256": checksum})
    if len(encoded) > MAX_BYTES:
        raise PriceSnapshotError("PRICE_SNAPSHOT_SIZE_LIMIT")
    path = SNAPSHOT_PATH
    temporary = None
    try:
        _safe(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        _safe(path)
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".adjusted-prices-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        _safe(path)
        os.replace(temporary, path)
        temporary = None
        return checksum
    except OSError:
        raise PriceSnapshotError("PRICE_SNAPSHOT_SAVE_FAILED") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_snapshot():
    """Read only a fixed local file. Missing/invalid data never triggers download."""
    try:
        _safe(SNAPSHOT_PATH)
        with SNAPSHOT_PATH.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise PriceSnapshotError("PRICE_SNAPSHOT_SIZE_LIMIT")
        wrapper = json.loads(raw)
        payload = wrapper["payload"]
        if hashlib.sha256(_encode(payload)).hexdigest() != wrapper["payload_sha256"]:
            raise PriceSnapshotError("PRICE_SNAPSHOT_HASH_MISMATCH")
        frame = _validate(payload)
        source = {key: value for key, value in payload.items() if key not in ("values", "dates")}
        source.update(available_start=payload["dates"][0], available_end=payload["dates"][-1], rows=len(frame))
        return frame, source, hashlib.sha256(raw).hexdigest()
    except FileNotFoundError:
        raise PriceSnapshotError("PRICE_SNAPSHOT_NOT_SAVED: use the main performance download/save button") from None
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        raise PriceSnapshotError("PRICE_SNAPSHOT_UNAVAILABLE_OR_INVALID") from None
