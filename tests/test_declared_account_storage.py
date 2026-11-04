"""Stored opening reads use real command receipts on disposable databases."""
from datetime import datetime, timezone
import json
import uuid

import pytest

import database
import platform_api_core as core
import platform_commands as commands
import platform_startpoint_commands as start
from declared_account_report import load_stored_opening
from research_observations import ResearchError
from tests.test_account_startpoint import candidate, AT
from tests.test_platform_api import OWNER
from tests.test_platform_portfolio_commands import request
from tests.test_declared_account_report import NOW


@pytest.fixture
def stored(temp_db, monkeypatch):
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromisoformat(AT).astimezone(tz or timezone.utc)
    monkeypatch.setattr(start, "now_utc", lambda: datetime.fromisoformat(AT))
    monkeypatch.setattr(commands, "datetime", FixedDatetime)
    value = candidate()
    body = {"candidate": value, "reviewed_at": AT, "review_sha256": start.review(value, AT)["sha256"]}
    envelope = request(start.COMMAND, start.TARGET, body)
    saved = commands.execute(OWNER, envelope, writes_enabled=True, new_record_guard=lambda _: {"synthetic": True})
    return envelope, saved


def test_exact_saved_version_and_receipt_recompute_without_any_db_write(stored):
    envelope, saved = stored
    with core.readonly_snapshot() as scope:
        con = scope.connection
        changes = con.execute("SELECT total_changes()").fetchone()[0]
        result = load_stored_opening(con, envelope["request_id"], NOW)
        assert con.execute("SELECT total_changes()").fetchone()[0] == changes == 0
    assert result["storage"]["request_id"] == envelope["request_id"] and result["storage"]["version"] == 1
    assert result["document"]["candidate"] == envelope["body"]["candidate"]
    assert result["document"]["review"]["sha256"] == envelope["body"]["review_sha256"]
    assert result["storage"]["recorded_at"] == saved["receipt"]["recorded_at"]
    assert result["receipt_integrity_checked"] and not result["source_authenticity_certified"]


def test_unknown_id_never_falls_back_to_latest_or_writable_connection(stored):
    with core.readonly_snapshot() as scope:
        with pytest.raises(ResearchError, match="NOT_UNIQUE"):
            load_stored_opening(scope.connection, str(uuid.uuid4()), NOW)
        with pytest.raises(ResearchError, match="REQUEST_ID"):
            load_stored_opening(scope.connection, "latest", NOW)
    with database.db_session() as con:
        with pytest.raises(ResearchError, match="READONLY_SNAPSHOT"):
            load_stored_opening(con, stored[0]["request_id"], NOW)


def test_old_version_stays_readable_after_new_candidate_and_mutations_are_detected(stored):
    first = stored[0]
    value = candidate()
    value["cash_usd"] += 20
    body = {"candidate": value, "reviewed_at": AT, "review_sha256": start.review(value, AT)["sha256"]}
    second = request(start.COMMAND, start.TARGET, body)
    commands.execute(OWNER, second, writes_enabled=True, new_record_guard=lambda _: {"synthetic": True})
    with core.readonly_snapshot() as scope:
        old = load_stored_opening(scope.connection, first["request_id"], NOW)
        new = load_stored_opening(scope.connection, second["request_id"], NOW)
    assert old["storage"]["version"] == 1 and new["storage"]["version"] == 2
    assert old["document"]["candidate"]["cash_usd"] + 20 == new["document"]["candidate"]["cash_usd"]
    with database.db_session(write=True) as con:
        trigger = con.execute("SELECT sql FROM sqlite_master WHERE name='platform_command_audit_no_update'").fetchone()[0]
        con.execute("DROP TRIGGER platform_command_audit_no_update")  # Disposable corruption fixture only.
        raw = con.execute("SELECT after_json FROM platform_command_audit WHERE request_id=?", (first["request_id"],)).fetchone()[0]
        corrupted = json.loads(raw)
        corrupted["candidate"]["cash_usd"] += 5
        con.execute("UPDATE platform_command_audit SET after_json=? WHERE request_id=?", (core.canonical(corrupted), first["request_id"]))
        con.execute(trigger)
    with core.readonly_snapshot() as scope:
        with pytest.raises((ResearchError, core.APIError)):
            load_stored_opening(scope.connection, first["request_id"], NOW)


def test_future_receipt_is_not_accepted_as_past_evidence(stored):
    with core.readonly_snapshot() as scope:
        with pytest.raises(ResearchError):
            load_stored_opening(scope.connection, stored[0]["request_id"], "2026-11-02T23:59:59+00:00")
