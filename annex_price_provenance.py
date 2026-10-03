"""Existing price/date and explicit local-artifact inventory. No inferred repairs."""
from datetime import timedelta
import hashlib
from pathlib import Path

import annex_sources as sources
from analyzers.execution_lineage import latest_completed_xnys_session, _is_xnys_session
from research_observations import ResearchError, day, digest, instant, number

CONTRACT = "chronos.price_provenance_inventory.v1"
MAX_ARTIFACT_BYTES = 32_000_000


def artifact_inventory(paths):
    if len(paths) > 16:
        raise ResearchError("PRICE_ARTIFACT_COUNT")
    seen, result = set(), []
    for name in paths:
        path = Path(name).resolve(strict=True)
        if path in seen or not path.is_file() or path.suffix.lower() not in (".json", ".csv", ".parquet"):
            raise ResearchError("PRICE_ARTIFACT_PATH")
        seen.add(path)
        before = path.stat()
        if before.st_size > MAX_ARTIFACT_BYTES:
            raise ResearchError("PRICE_ARTIFACT_SIZE")
        hasher, size = hashlib.sha256(), 0
        with path.open("rb") as stream:
            while chunk := stream.read(131072):
                size += len(chunk)
                if size > MAX_ARTIFACT_BYTES:
                    raise ResearchError("PRICE_ARTIFACT_SIZE")
                hasher.update(chunk)
        after = path.stat()
        if before.st_size != size or before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
            raise ResearchError("PRICE_ARTIFACT_CHANGED_DURING_READ")
        result.append({"path": str(path), "bytes": size, "sha256": hasher.hexdigest(),
                       "review_state": "UNREVIEWED_ARTIFACT_ONLY", "price_semantics": "UNKNOWN",
                       "original_row_lineage_certified": False, "historical_public_availability_certified": False})
    return result


def classify_price(row, completed):
    try:
        number(row[3], 1e-12)
    except (TypeError, ValueError):
        return "INVALID_PRICE_VALUE", None
    try:
        observed = day(row[4])
    except (TypeError, ValueError):
        return "UNKNOWN_OR_INVALID_PRICE_ASOF", None
    if not _is_xnys_session(observed):
        return "NON_TRADING_SESSION", None
    try:
        materialized = day(row[1])
    except (TypeError, ValueError):
        return "INVALID_MATERIALIZATION_DATE", None
    if observed > completed or observed > materialized:
        return "FUTURE_PRICE_ASOF", None
    return "KNOWN_DATE_ORIGINAL_LINEAGE_UNVERIFIED", observed


def capture(con, read_at, artifact_paths=()):
    if not con.in_transaction:
        raise ResearchError("PRICE_INVENTORY_OWNER_TRANSACTION_REQUIRED")
    instant(read_at)
    raw = sources.capture_raw(con, read_at)
    completed = day(latest_completed_xnys_session(read_at)["latest_completed_session_date"])
    start = completed-timedelta(days=365)
    rows, date_rows = [], {}
    for row in raw["rows"]["portfolio_etf"]:
        state, observed = classify_price(row, completed)
        rows.append({"row_id": row[0], "materialization_date": row[1], "stored_price_asof": row[4],
                     "row_sha256": digest(row), "review_state": state,
                     "original_row_lineage_certified": False, "repair_authority": False})
        if observed is not None:
            date_rows.setdefault(observed.isoformat(), []).append(digest(row))
    required, current = [], start
    while current <= completed:
        if _is_xnys_session(current):
            required.append(current.isoformat())
        current += timedelta(days=1)
    missing = [d for d in required if d not in date_rows]
    body = {"contract": CONTRACT, "scope": "READ_ONLY_PRICE_AND_ARTIFACT_INVENTORY",
            "read_at": read_at, "source_sha256": digest(raw), "ticker": "QQQ",
            "expected_price_semantics": "USD_UNADJUSTED_CLOSE",
            "expected_price_semantics_certified_for_stored_rows": False,
            "latest_completed_session": completed.isoformat(), "window_start": start.isoformat(),
            "price_schema_available": raw["schemas"]["portfolio_etf"] == list(sources.COLUMNS["portfolio_etf"]),
            "rows": rows, "missing_stored_date_sessions": missing,
            "repeated_date_row_counts": {d: len(v) for d, v in sorted(date_rows.items()) if len(v) > 1},
            "artifacts": artifact_inventory(artifact_paths),
            "repair_candidates_certified": False, "db_writes": False,
            "production_connected": False, "execution_authority": False}
    return {"payload": body, "sha256": digest(body)}
