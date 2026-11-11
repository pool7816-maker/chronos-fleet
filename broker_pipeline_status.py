"""Protected completion receipt for collection, publication and ledger admission."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import uuid

import broker_collection_state as state
from broker_service_storage import STATE_ROOT, verify_path

NAME = "pipeline-status.json"
CONTRACT = "chronos.broker_pipeline_status.v1"
_STATES = {"COMPLETE", "PARTIAL", "FAILED", "NO_READY_WINDOWS", "CURRENT", "PUBLISHED",
           "ADMISSION_PENDING", "REVIEW_REQUIRED", "NOT_CONFIGURED"}


def write(lock, result, *, state_root=STATE_ROOT):
    state._assert_lock(lock)
    root = state._root(state_root, private=True)
    if Path(lock.path).parent != root:
        raise ValueError("PIPELINE_LOCK_SCOPE")
    head = state._read_pointer(root)
    if head is None:
        raise ValueError("PIPELINE_COLLECTION_REQUIRED")
    ledger = result.get("ledger") or {"status": "NOT_CONFIGURED"}
    value = {"contract": CONTRACT, "collection_pointer_sha256": state._hash(head),
             "finished_at": datetime.now(timezone.utc).isoformat(),
             "collection": result["status"], "publication": result.get("rollforward", {}).get("status", "FAILED"),
             "ledger": ledger["status"], "intraday_attempted": result.get("intraday_attempted", 0),
             "intraday_failed": result.get("intraday_failed", 0),
             "needs_review": ledger.get("needs_review", 0), "unknown_rows": result.get("unknown_rows", 0)}
    _validate(value)
    raw = (json.dumps(value, sort_keys=True, allow_nan=False) + "\n").encode()
    path = root / (".pipeline_" + uuid.uuid4().hex + ".tmp")
    with path.open("xb") as stream:
        verify_path(path, directory=False)
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    if state._read_bound(path, limit=4096) != raw or state._read_pointer(root) != head:
        raise ValueError("PIPELINE_SOURCE_CHANGED")
    state._assert_lock(lock)
    target = root / NAME
    if target.exists():
        verify_path(target, directory=False)
    os.replace(path, target)
    if state._read_bound(target, limit=4096) != raw:
        raise ValueError("PIPELINE_READBACK")
    return value


def _validate(value):
    if (type(value) is not dict or set(value) != {"contract", "collection_pointer_sha256", "finished_at",
            "collection", "publication", "ledger", "intraday_attempted", "intraday_failed", "needs_review", "unknown_rows"}
            or value["contract"] != CONTRACT):
        raise ValueError("PIPELINE_CONTRACT")
    state._pin(value["collection_pointer_sha256"])
    stamp = datetime.fromisoformat(value["finished_at"])
    if stamp.utcoffset() is None:
        raise ValueError("PIPELINE_CLOCK")
    for name in ("collection", "publication", "ledger"):
        if value[name] not in _STATES:
            raise ValueError("PIPELINE_STATE")
    for name in ("intraday_attempted", "intraday_failed", "needs_review", "unknown_rows"):
        if type(value[name]) is not int or not 0 <= value[name] <= 10000:
            raise ValueError("PIPELINE_COUNT")


def read(*, state_root=STATE_ROOT, now=None):
    root = state._root(state_root, private=True)
    try:
        raw = state._read_bound(root / NAME, limit=4096)
    except FileNotFoundError:
        return {"status": "NOT_REPORTED"}
    value = state._parse(raw); _validate(value)
    if datetime.fromisoformat(value["finished_at"]) > (now or datetime.now(timezone.utc)):
        raise ValueError("PIPELINE_CLOCK")
    head = state._read_pointer(root)
    if head is None or state._hash(head) != value["collection_pointer_sha256"]:
        return {"status": "STALE"}
    return {"status": "CURRENT", **value}
