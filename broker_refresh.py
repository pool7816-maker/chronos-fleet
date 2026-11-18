"""A small local change marker. It is a refresh hint, never accounting evidence."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

import broker_collection_state as state
from broker_collection_plan import KST
from broker_monitor import _DUE
from broker_rollforward_store import CONFIG_NAME, POINTER_NAME, _optional
from broker_service_storage import STATE_ROOT
from platform_api_core import digest


def read_refresh_marker(*, now=None, state_root=STATE_ROOT, include_ledger=False):
    now = (now or datetime.now(timezone.utc)).astimezone(KST)
    required_day = (now.date() - timedelta(days=now.time() < _DUE)).isoformat()
    local_day = now.date().isoformat()  # current-day observations expire at midnight, before the daily due time
    try:
        ledger = None
        published_policy = None
        completed_session = None
        if include_ledger:
            from analyzers.execution_lineage import latest_completed_xnys_session
            from platform_api_core import readonly_snapshot, record_state
            from config import ADAPTIVE_GROWTH_POLICY
            completed_session = latest_completed_xnys_session(now)["latest_completed_session_date"]
            with readonly_snapshot() as snapshot:
                ledger = record_state(snapshot.connection)["state_token"]
                published_policy = snapshot.connection.execute(
                    "SELECT as_of_date,policy_json FROM strategy_policy_snapshot "
                    "WHERE policy_version=? AND as_of_date<=? ORDER BY as_of_date DESC LIMIT 1",
                    (ADAPTIVE_GROWTH_POLICY["policy_version"], local_day),
                ).fetchone()
        state_root = Path(state_root)
        if not state_root.exists():
            return {"key": digest(["NOT_CONFIGURED", required_day, local_day, ledger,
                                   published_policy, completed_session]),
                    "status": "NOT_CONFIGURED"}
        root = state._root(state_root, private=True)
        raw = [state._read_pointer(root), _optional(root / CONFIG_NAME, 65_536),
               _optional(root / POINTER_NAME, 2048), _optional(root / "pipeline-status.json", 4096)]
        return {"key": digest([required_day, local_day, ledger, published_policy, completed_session,
                               *[state._hash(value) if value is not None else None for value in raw]]),
                "status": "AVAILABLE"}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RuntimeError, sqlite3.Error):
        return {"key": digest(["UNAVAILABLE", required_day, local_day]), "status": "UNAVAILABLE"}
