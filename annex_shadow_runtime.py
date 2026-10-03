"""Explicit bounded shadow operations; import never opens/writes/collects.

All-history audit stays outside the write transaction. A same-connection
VerifiedCursor then checks schema/head/source changes inside a short write.
A timeout defers shadow; it never reuses an unaudited prefix or promotes state.
"""
from datetime import datetime, timezone
import sqlite3
import time

import annex_history as history
import annex_writer as writer
from database import require_database_target
from research_observations import ResearchError

READ_BUDGET_SECONDS = 8.0
WRITE_BUDGET_SECONDS = 3.0
BUSY_MILLISECONDS = 250


def _connect(*, write):
    target = require_database_target(write=write)
    # mode=rw prevents accidental bootstrap of a missing operational DB.
    from pathlib import Path
    uri = Path(target.path).resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    con = sqlite3.connect(uri, uri=True, timeout=BUSY_MILLISECONDS / 1000)
    con.execute(f"PRAGMA busy_timeout={BUSY_MILLISECONDS}")
    if not write:
        con.execute("PRAGMA query_only=ON")
    return con


def _budget(con, seconds):
    deadline = time.monotonic() + seconds
    con.set_progress_handler(lambda: int(time.monotonic() >= deadline), 500)
    return deadline


def _prepare(con, at):
    deadline = _budget(con, READ_BUDGET_SECONDS)
    con.execute("BEGIN")
    try:
        verified = history.verified_cursor(con, deadline=deadline)
        candidate = history.prepare(con, at, verified=verified)
        history.check_deadline(deadline)
        return verified, candidate
    finally:
        con.rollback()
        con.set_progress_handler(None, 0)


def _summary(candidate):
    batch, cp = candidate["batch"], candidate["checkpoint"]
    runs = batch["payload"]["raw"]["rows"]["collection_run"]
    return {"decision_at": batch["payload"]["decision_at"],
            "source_sha256": batch["payload"]["source_sha256"],
            "source_run_id": runs[0][0] if runs else None,
            "batch_sha256": batch["sha256"], "checkpoint_sha256": cp["sha256"],
            "sequence": cp["payload"]["sequence"], "market_state": cp["payload"]["market_state"],
            "production_connected": False, "execution_authority": False}


def _decision_now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def preview():
    con = _connect(write=False)
    try:
        _, item = _prepare(con, _decision_now())
        return {"status": "PREVIEW", "writes": False, **_summary(item)}
    finally:
        con.close()


def publish_existing(token, *, diagnostic=False, expected_source_sha256=None):
    """Caller already holds the lease. No acquisition/backup/collection here."""
    con = _connect(write=True)
    try:
        at = _decision_now()
        verified, item = _prepare(con, at)
        if expected_source_sha256 is not None and item["batch"]["payload"]["source_sha256"] != expected_source_sha256:
            raise ResearchError("ANNEX_SOURCE_CHANGED")
        deadline = _budget(con, WRITE_BUDGET_SECONDS)
        try:
            if diagnostic:
                writer.publish_diagnostic(con, item, token, verified=verified, deadline=deadline)
            else:
                writer.publish_shadow(con, item, token, verified=verified, deadline=deadline)
        finally:
            con.set_progress_handler(None, 0)
        # No fallible DB re-audit after commit that could report false rollback.
        return {"status": "PUBLISHED", "writes": True, **_summary(item), "receipt": verified.receipt}
    finally:
        con.close()


def after_collect(token):
    """Independent optional result after completed run log, inside its lease."""
    try:
        return publish_existing(token)
    except Exception as exc:
        return {"status": "DEFERRED", "writes": False, "reason": str(exc),
                "production_connected": False, "execution_authority": False}
