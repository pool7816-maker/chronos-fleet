"""Explicit single-session QQQ research. Import/plan/inspection never fetch.

Separate from production and the frozen v1 research format. Returned frame and
selected metadata are captured before normalization, never called raw HTTP.
"""
from datetime import datetime, timedelta, timezone
from importlib import metadata
import hashlib
from pathlib import Path
import re
import subprocess
import sys
from zoneinfo import ZoneInfo

from analyzers.execution_lineage import _is_xnys_session, latest_completed_xnys_session
from research_observations import ResearchError, day, digest, encode, instant, keys, number, read_json

CONTRACT = "chronos.qqq_single_session_plan.v1"
RECEIPT = "chronos.qqq_single_session_receipt.v1"
SUBDIRECTORY = "qqq-session-evidence"
MAX_BYTES = 1_000_000
REVIEW_SECONDS = 3600
WORKER_SECONDS = 30
META_FIELDS = ("symbol", "currency", "instrumentType", "exchangeTimezoneName", "dataGranularity")
DATA_FILES = ("frame.json", "metadata.json", "normalized.json", "prices.csv")
ARTIFACT_FILES = ("request.json", *DATA_FILES, "receipt.json", "complete.json")
CODE_FILES = ("research_session_acquisition.py", "research_session_worker.py", "research_observations.py",
              "analyzers/execution_lineage.py", "advisor/contracts.py", "config.py", "indicator_registry.py")
ROOT = Path(__file__).resolve().parent


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ResearchError("SESSION_HASH_REQUIRED")
    return value


def _now():
    return datetime.now(timezone.utc)


def plan(session, reviewed_at, research_root, *, context_sha256, library_version):
    target = day(session)
    instant(reviewed_at)
    completed = day(latest_completed_xnys_session(reviewed_at)["latest_completed_session_date"])
    path = Path(research_root)
    if (not _is_xnys_session(target) or not 0 <= (completed-target).days <= 600
            or not path.is_absolute() or ".." in path.parts
            or not isinstance(library_version, str) or not re.fullmatch(r"[0-9][A-Za-z0-9.+_-]{0,63}", library_version)):
        raise ResearchError("SESSION_PLAN_SCOPE")
    body = {"contract": CONTRACT, "session": session, "reviewed_at": reviewed_at,
            "review_completed_session": completed.isoformat(), "research_root": str(path),
            "context_sha256": _hash(context_sha256), "library": "yfinance", "library_version": library_version,
            "ticker": "QQQ", "metadata_source": "SDK_CACHED_HISTORY_RESPONSE", "history_options": {"start": session, "end": (target+timedelta(days=1)).isoformat(),
                "interval": "1d", "auto_adjust": False, "back_adjust": False, "repair": False,
                "actions": True, "keepna": True, "rounding": False, "prepost": False,
                "timeout": 10, "raise_errors": True},
            "review_expiration_seconds": REVIEW_SECONDS, "worker_wall_seconds": WORKER_SECONDS,
            "worker_retries": 0, "scope": "ONE_SESSION_SEPARATE_RETROSPECTIVE_FILES",
            "db_writes": False, "original_date_repair": False, "production_connected": False,
            "execution_authority": False, "paid_api": False, "raw_http_captured": False}
    return {"payload": body, "sha256": digest(body)}


def validate_plan(proposal):
    keys(proposal, ("payload", "sha256"))
    p = proposal["payload"]
    try:
        expected = plan(p.get("session"), p.get("reviewed_at"), p.get("research_root"),
                        context_sha256=p.get("context_sha256"), library_version=p.get("library_version")) if isinstance(p, dict) else None
    except (ValueError, TypeError, OverflowError):
        raise ResearchError("SESSION_PLAN_CHANGED") from None
    # JSON types are part of the hash contract: Python considers False == 0.
    if expected is None or encode(proposal) != encode(expected):
        raise ResearchError("SESSION_PLAN_CHANGED")
    return p


def _path(path):
    path = Path(path).absolute()
    if ".." in path.parts or any(p.is_symlink() or p.is_junction() for p in (path, *path.parents)):
        raise ResearchError("SESSION_REDIRECTED_PATH")
    return path.resolve(strict=True)


def _read(path):
    path = Path(path)
    if path.is_symlink() or path.is_junction() or not path.is_file():
        raise ResearchError("SESSION_ARTIFACT_PATH")
    before = path.stat()
    if before.st_size > MAX_BYTES:
        raise ResearchError("SESSION_ARTIFACT_SIZE")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES+1)
    after = path.stat()
    if len(data) > MAX_BYTES or before.st_size != len(data) or before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
        raise ResearchError("SESSION_ARTIFACT_CHANGED")
    return data


def _write(path, value):
    data = encode(value)
    if len(data) > MAX_BYTES:
        raise ResearchError("SESSION_ARTIFACT_SIZE")
    with Path(path).open("xb") as stream:
        stream.write(data)


def _artifact_json(data):
    value = read_json(data)
    if encode(value) != data:
        raise ResearchError("SESSION_ARTIFACT_ENCODING_CHANGED")
    return value


def _code():
    return {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in CODE_FILES}


def _eligible(p):
    age = (_now()-instant(p["reviewed_at"])).total_seconds()
    if not 0 <= age <= REVIEW_SECONDS:
        raise ResearchError("SESSION_REVIEW_EXPIRED")
    if metadata.version("yfinance") != p["library_version"]:
        raise ResearchError("SESSION_LIBRARY_CHANGED")


def snapshot_frame(frame):
    """Capture numeric SDK values losslessly, including invalid non-finite data."""
    import pandas as pd
    import numpy as np
    if (not isinstance(frame, pd.DataFrame) or not isinstance(frame.index, pd.DatetimeIndex)
            or frame.index.tz is None or len(frame) > 8 or not 1 <= len(frame.columns) <= 16
            or any(not isinstance(c, str) or not 1 <= len(c) <= 64 for c in frame.columns)
            or len(set(frame.columns)) != len(frame.columns)):
        raise ResearchError("SESSION_FRAME_CONTRACT")
    def cell(value):
        if value is None or value is pd.NA: return None
        if isinstance(value, (bool, np.bool_)): return {"bool": bool(value)}
        if isinstance(value, (int, np.integer)): return {"int": str(int(value))}
        if isinstance(value, (float, np.floating)): return {"float_hex": float(value).hex()}
        raise ResearchError("SESSION_FRAME_SCALAR")
    return {"scope": "SDK_RETURNED_FRAME_NOT_RAW_HTTP", "columns": list(frame.columns),
            "dtypes": [str(d) for d in frame.dtypes], "index_timezone": str(frame.index.tz),
            "index": [t.isoformat() for t in frame.index],
            "rows": [[cell(v) for v in row] for row in frame.itertuples(index=False, name=None)]}


def normalize_snapshot(raw, meta, p):
    keys(raw, ("scope", "columns", "dtypes", "index_timezone", "index", "rows"))
    keys(meta, META_FIELDS)
    columns = raw["columns"]
    required = ("Close", "Adj Close", "Dividends", "Stock Splits")
    if (raw["scope"] != "SDK_RETURNED_FRAME_NOT_RAW_HTTP" or not isinstance(columns, list)
            or not 1 <= len(columns) <= 16 or any(not isinstance(c, str) or not 1 <= len(c) <= 64 for c in columns)
            or len(set(columns)) != len(columns) or not set(required) <= set(columns)
            or not isinstance(raw["dtypes"], list) or len(raw["dtypes"]) != len(columns)
            or any(not isinstance(t, str) or len(t) > 128 for t in raw["dtypes"])
            or not isinstance(raw["rows"], list) or len(raw["rows"]) != 1
            or not isinstance(raw["rows"][0], list) or len(raw["rows"][0]) != len(columns)
            or not isinstance(raw["index"], list) or len(raw["index"]) != 1
            or meta != dict(zip(META_FIELDS, ("QQQ", "USD", "ETF", "America/New_York", "1d")))):
        raise ResearchError("SESSION_RESPONSE_CONTRACT")
    stamp = instant(raw["index"][0])
    original = datetime.fromisoformat(raw["index"][0].replace("Z", "+00:00"))
    if (not isinstance(raw["index_timezone"], str) or len(raw["index_timezone"]) > 128
            or original.utcoffset() != stamp.astimezone(ZoneInfo(raw["index_timezone"])).utcoffset()
            or stamp.astimezone(ZoneInfo("America/New_York")).date().isoformat() != p["session"]):
        raise ResearchError("SESSION_RESPONSE_DATE")
    def scalar(value):
        if not isinstance(value, dict) or len(value) != 1: raise ResearchError("SESSION_RESPONSE_NUMBER")
        if set(value) == {"float_hex"} and isinstance(value["float_hex"], str):
            parsed = float.fromhex(value["float_hex"])
            if parsed.hex() != value["float_hex"]: raise ResearchError("SESSION_RESPONSE_NUMBER")
            return parsed
        if set(value) == {"int"} and isinstance(value["int"], str) and re.fullmatch(r"-?\d{1,20}", value["int"]): return int(value["int"])
        raise ResearchError("SESSION_RESPONSE_NUMBER")
    values = {c: number(scalar(v)) for c, v in zip(columns, raw["rows"][0])}
    close, adjusted = (number(values[k], 1e-12, 1e12) for k in required[:2])
    dividend, split = (number(values[k], 0, 1e12) for k in required[2:])
    if split != 0: raise ResearchError("SESSION_SPLIT_SEMANTICS_UNSUPPORTED")
    return {"session": p["session"], "ticker": "QQQ", "close": close,
            "provider_adjusted_close": adjusted, "dividend_usd": dividend, "stock_split": split}


def _csv(row):
    return ("session,ticker,close\n" + row["session"] + ",QQQ," + str(row["close"]) + "\n").encode("utf-8")


def inspect_artifact(directory, expected_plan_sha256, *, expected_receipt_sha256=None, read_at=None):
    path = _path(directory)
    expected_plan_sha256 = _hash(expected_plan_sha256)
    if path.name != expected_plan_sha256: raise ResearchError("SESSION_ARTIFACT_IDENTITY")
    return inspect_files({name: _read(path/name) for name in ARTIFACT_FILES}, expected_plan_sha256,
                         expected_receipt_sha256=expected_receipt_sha256, read_at=read_at)


def inspect_files(files, expected_plan_sha256, *, expected_receipt_sha256=None, read_at=None):
    """Pure byte-level replay, shared by directory and offline packet readers."""
    keys(files, ARTIFACT_FILES)
    if any(not isinstance(v, bytes) or len(v) > MAX_BYTES for v in files.values()):
        raise ResearchError("SESSION_ARTIFACT_SIZE")
    expected_plan_sha256 = _hash(expected_plan_sha256)
    request_bytes = files["request.json"]; request = _artifact_json(request_bytes)
    keys(request, ("plan", "producer"))
    p = validate_plan(request["plan"])
    if request["plan"]["sha256"] != expected_plan_sha256: raise ResearchError("SESSION_ARTIFACT_IDENTITY")
    receipt = _artifact_json(files["receipt.json"]); complete = _artifact_json(files["complete.json"])
    keys(complete, ("receipt_sha256",))
    keys(receipt, ("contract", "plan_sha256", "request_sha256", "producer", "library_version",
          "started_at", "frame_returned_at", "retrieved_at", "file_sha256", "history_calls", "metadata_accesses", "metadata_source", "worker_retries",
          "sdk_internal_request_count", "network_request_count_certified",
          "raw_http_captured", "cache_contents_archived", "source_authenticity_certified",
          "original_row_repair_certified", "historical_public_availability_certified", "production_connected", "execution_authority"))
    at = instant(read_at or _now().isoformat())
    if (receipt["contract"] != RECEIPT or receipt["plan_sha256"] != expected_plan_sha256
            or receipt["request_sha256"] != hashlib.sha256(request_bytes).hexdigest()
            or digest(receipt) != complete["receipt_sha256"]
            or expected_receipt_sha256 is not None and digest(receipt) != _hash(expected_receipt_sha256)
            or not isinstance(receipt["producer"], dict) or receipt["producer"] != request["producer"] or set(receipt["producer"]) != set(CODE_FILES)
            or any(_hash(v) != v for v in receipt["producer"].values())
            or receipt["library_version"] != p["library_version"]
            or receipt["metadata_source"] != p["metadata_source"]
            or not instant(p["reviewed_at"]) <= instant(receipt["started_at"]) <= instant(receipt["frame_returned_at"]) <= instant(receipt["retrieved_at"]) <= at
            or (instant(receipt["started_at"])-instant(p["reviewed_at"])).total_seconds() > REVIEW_SECONDS
            or receipt["sdk_internal_request_count"] is not None
            or any(type(receipt[k]) is not int or receipt[k] != v for k, v in (("history_calls",1),("metadata_accesses",1),("worker_retries",0)))
            or any(receipt[k] is not False for k in ("network_request_count_certified", "raw_http_captured", "cache_contents_archived", "source_authenticity_certified",
                "original_row_repair_certified", "historical_public_availability_certified", "production_connected", "execution_authority"))
            or not isinstance(receipt["file_sha256"], dict) or set(receipt["file_sha256"]) != set(DATA_FILES)
            or any(_hash(v) != v for v in receipt["file_sha256"].values())):
        raise ResearchError("SESSION_RECEIPT_CONTRACT")
    if any(hashlib.sha256(files[name]).hexdigest() != receipt["file_sha256"][name] for name in DATA_FILES):
        raise ResearchError("SESSION_ARTIFACT_HASH")
    row = normalize_snapshot(_artifact_json(files["frame.json"]), _artifact_json(files["metadata.json"]), p)
    if _artifact_json(files["normalized.json"]) != row or files["prices.csv"] != _csv(row):
        raise ResearchError("SESSION_NORMALIZATION_CHANGED")
    # Read-back bytes certify internal consistency only, never provider authenticity.
    return {"status": "VERIFIED_RETROSPECTIVE_SESSION", "plan_sha256": expected_plan_sha256,
            "receipt_sha256": digest(receipt), "session": p["session"], "known_at": receipt["retrieved_at"],
            "row": row, "frame_sha256": receipt["file_sha256"]["frame.json"],
            "source_authenticity_certified": False, "original_row_repair_certified": False,
            "historical_public_availability_certified": False, "db_writes": False, "production_connected": False}


def _failure(directory, code):
    try: _write(Path(directory)/"failure.json", {"code": code, "raw_details_omitted": True})
    except FileExistsError: pass


def _fetch(p, on_frame):
    import tempfile
    import yfinance as yf
    # SDK cookies/cache stay machine-local and are never part of the research artifact.
    yf.set_tz_cache_location(tempfile.mkdtemp(prefix="chronos-session-sdk-"))
    ticker = yf.Ticker("QQQ")
    frame = ticker.history(**p["history_options"])
    on_frame(frame)
    # The public getter can request another 5d/1h history. Read only the
    # metadata retained by the completed request (version-bound private SDK
    # layout); missing/changed layout fails closed, with no getter fallback.
    meta = getattr(getattr(ticker, "_price_history", None), "_history_metadata", None)
    if not isinstance(meta, dict):
        raise ResearchError("SESSION_CACHED_METADATA_UNAVAILABLE")
    return {k: meta.get(k) for k in META_FIELDS}


def worker(directory, expected_request_sha256):
    path = _path(directory); data = _read(path/"request.json")
    if hashlib.sha256(data).hexdigest() != _hash(expected_request_sha256): raise ResearchError("SESSION_REQUEST_CHANGED")
    request = _artifact_json(data); keys(request, ("plan", "producer"))
    p = validate_plan(request["plan"])
    expected_path = _path(p["research_root"])/SUBDIRECTORY/request["plan"]["sha256"]
    if path != expected_path or request["producer"] != _code(): raise ResearchError("SESSION_WORKER_IDENTITY")
    _eligible(p)
    started = _now().isoformat(timespec="microseconds")
    captured = []
    def on_frame(frame):
        captured.append(_now().isoformat(timespec="microseconds"))
        _write(path/"frame.json", snapshot_frame(frame))
    meta = _fetch(p, on_frame)
    retrieved = _now().isoformat(timespec="microseconds")
    if len(captured) != 1: raise ResearchError("SESSION_FRAME_CAPTURE_MISSING")
    # Only these five provider fields are retained; no HTTP headers/URLs/cookies.
    if (not isinstance(meta, dict) or set(meta) != set(META_FIELDS)
            or any(v is not None and (not isinstance(v, str) or len(v) > 128) for v in meta.values())):
        raise ResearchError("SESSION_METADATA_CONTRACT")
    _write(path/"metadata.json", meta)
    row = normalize_snapshot(_artifact_json(_read(path/"frame.json")), meta, p)
    if request["producer"] != _code(): raise ResearchError("SESSION_CODE_CHANGED")
    if not instant(p["reviewed_at"]) <= instant(started) <= instant(captured[0]) <= instant(retrieved): raise ResearchError("SESSION_CLOCK_REVERSED")
    _write(path/"normalized.json", row)
    with (path/"prices.csv").open("xb") as stream: stream.write(_csv(row))
    receipt = {"contract": RECEIPT, "plan_sha256": request["plan"]["sha256"],
        "request_sha256": hashlib.sha256(data).hexdigest(), "producer": request["producer"],
        "library_version": p["library_version"], "started_at": started, "frame_returned_at": captured[0], "retrieved_at": retrieved,
        "file_sha256": {name: hashlib.sha256(_read(path/name)).hexdigest() for name in DATA_FILES},
        "history_calls": 1, "metadata_accesses": 1, "metadata_source": p["metadata_source"], "worker_retries": 0,
        "sdk_internal_request_count": None, "network_request_count_certified": False,
        "raw_http_captured": False, "cache_contents_archived": False, "source_authenticity_certified": False,
        "original_row_repair_certified": False, "historical_public_availability_certified": False,
        "production_connected": False, "execution_authority": False}
    _write(path/"receipt.json", receipt)
    _write(path/"complete.json", {"receipt_sha256": digest(receipt)})


def _run_worker(path, request_sha):
    env = {k: v for k, v in __import__("os").environ.items() if not k.startswith("CHRONOS_")}
    process = subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", str(ROOT/"research_session_worker.py"), str(path), request_sha],
        cwd=path, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        code = process.wait(timeout=WORKER_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
        _failure(path, "SESSION_WORKER_TIMEOUT")
        raise ResearchError("SESSION_WORKER_TIMEOUT") from None
    if code != 0:
        _failure(path, "SESSION_WORKER_FAILED")
        raise ResearchError("SESSION_WORKER_FAILED")


def acquire(proposal, *, apply=False, expected_plan_sha256=None):
    p = validate_plan(proposal)
    if not apply:
        return {"status": "DRY_RUN", "plan": proposal, "network_calls": False, "filesystem_writes": False, "db_writes": False}
    if expected_plan_sha256 != proposal["sha256"]: raise ResearchError("SESSION_EXACT_PLAN_REQUIRED")
    root = _path(p["research_root"])
    if not root.is_dir(): raise ResearchError("SESSION_RESEARCH_ROOT_UNAVAILABLE")
    parent = root/SUBDIRECTORY
    if parent.exists(): _path(parent)
    target = parent/proposal["sha256"]
    if target.exists():
        result = inspect_artifact(target, proposal["sha256"])
        return {**result, "reused": True, "network_calls": False, "filesystem_writes": False}
    _eligible(p)
    parent.mkdir(exist_ok=True)
    _path(parent)
    target.mkdir()  # Atomic reservation; a concurrent request cannot start another worker.
    request = {"plan": proposal, "producer": _code()}
    _write(target/"request.json", request)
    request_sha = hashlib.sha256(_read(target/"request.json")).hexdigest()
    try:
        _run_worker(target, request_sha)
        if _code() != request["producer"]: raise ResearchError("SESSION_CODE_CHANGED")
        result = inspect_artifact(target, proposal["sha256"])
        return {**result, "reused": False, "network_calls": True, "filesystem_writes": True}
    except Exception:
        _failure(target, "SESSION_ATTEMPT_UNCONFIRMED")
        raise
