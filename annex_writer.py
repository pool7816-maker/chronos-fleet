"""Explicit shadow writer: same target, registered schema and live collection lease.

No import side effects, lease acquisition, migration, collection or page hook.
Call only after the collection run log is finished while its existing lease is
held. Publication does not enable production latch/regime or order authority.
"""
import os
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import socket

import collect_lease
from database import require_database_target
from schema_migrations import inspect_schema
from research_observations import ResearchError, instant
import annex_history as history
import annex_history_schema as schema


def _now():
    return datetime.now(timezone.utc)


def _writer_guard(con, batch, token):
    if not isinstance(token, collect_lease.LeaseToken):
        raise ResearchError("ANNEX_WRITER_LEASE_REQUIRED")
    if not con.in_transaction:
        raise ResearchError("ANNEX_WRITER_TRANSACTION_REQUIRED")
    target = require_database_target(write=True)
    databases = con.execute("PRAGMA database_list").fetchall()
    if len(databases) != 1 or databases[0][1] != "main" or not databases[0][2]:
        raise ResearchError("ANNEX_WRITER_TARGET")
    if Path(databases[0][2]).resolve() != Path(target.path).resolve():
        raise ResearchError("ANNEX_WRITER_TARGET")
    if target.mode == "local_dev":
        schema.require_temporary(con)
        if token.source != "test":
            raise ResearchError("ANNEX_WRITER_TEST_SOURCE_REQUIRED")
    elif target.mode != "shared" or token.source == "test":
        raise ResearchError("ANNEX_WRITER_TARGET")
    host = collect_lease.assert_primary_writer()
    if token.hostname.casefold() != host.casefold() or token.hostname.casefold() != socket.gethostname().casefold() or token.pid != os.getpid():
        raise ResearchError("ANNEX_WRITER_IDENTITY")
    if token.source not in collect_lease.VALID_SOURCES:
        raise ResearchError("ANNEX_WRITER_SOURCE")
    status = inspect_schema(con)
    if not status.compatible or status.current_version < schema.VERSION or schema.VERSION in status.pending_versions:
        raise ResearchError("ANNEX_WRITER_MIGRATION_REQUIRED")
    row = con.execute("SELECT owner_id,hostname,pid,run_id,source,acquired_at,heartbeat_at,expires_at FROM collect_lease WHERE lease_name=?", (collect_lease.LEASE_NAME,)).fetchone()
    now = _now()
    if now.tzinfo is None or now.utcoffset() is None:
        raise ResearchError("ANNEX_WRITER_CLOCK")
    if (not row or tuple(row[:6]) != (token.owner_id, token.hostname, token.pid, token.run_id, token.source, token.acquired_at)
            or instant(row[5]) > now or instant(row[6]) < instant(row[5]) or instant(row[6]) > now or instant(row[7]) <= now
            or instant(row[7]) <= instant(row[6])):
        raise ResearchError("ANNEX_WRITER_LEASE_LOST")
    cutoff = instant(batch["payload"]["decision_at"])
    runs = batch["payload"]["raw"]["rows"]["collection_run"]
    if not runs or runs[0][0] != token.run_id:
        raise ResearchError("ANNEX_WRITER_RUN_CHANGED")
    run = runs[0]
    provenance = con.execute("SELECT source,hostname,pid,db_path,lease_status FROM collection_run WHERE run_id=?", (token.run_id,)).fetchone()
    if (not provenance or tuple(provenance[:3]) != (token.source, token.hostname, token.pid)
            or Path(provenance[3]).resolve() != Path(target.path).resolve()
            or provenance[4] != token.acquisition or token.acquisition not in ("acquired", "stale_recovered")):
        raise ResearchError("ANNEX_WRITER_RUN_IDENTITY")
    started, finished = instant(run[2]), instant(run[3])
    if (not instant(token.acquired_at) <= started <= finished <= cutoff <= now
            or run[1] != cutoff.astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()):
        raise ResearchError("ANNEX_WRITER_RUN_UNFINISHED_OR_FUTURE")
    return {"mode": "LEASE_GUARDED_SHADOW", "owner_id": token.owner_id, "run_id": token.run_id,
            "source": token.source, "hostname": token.hostname, "pid": token.pid, "acquired_at": token.acquired_at}, now.isoformat(timespec="microseconds")


def publish_shadow(con, candidate, token, pin=None, verified=None):
    """Own BEGIN IMMEDIATE; require existing lease twice; never acquire it here."""
    return history._publish(con, candidate, lambda active, batch: _writer_guard(active, batch, token), pin, verified)
