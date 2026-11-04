"""Declared candidates use existing immutable receipts, never a fabricated anchor."""
from copy import deepcopy
from datetime import datetime, timedelta
import json

import pytest
import database
import platform_api_core as core
import platform_commands as commands
import platform_portfolio_commands as manage
import platform_startpoint_commands as start
from account_startpoint import review
from tests.test_account_startpoint import candidate, AT
from tests.test_platform_api import OWNER
from tests.test_platform_portfolio_commands import request


@pytest.fixture(autouse=True)
def reviewed_clock(monkeypatch):
    monkeypatch.setattr(start, "now_utc", lambda: datetime.fromisoformat(AT))
    def deny(*a, **k): pytest.fail("a declaration must not refresh financial or policy state")
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, "synchronize_portfolio_dependents", deny)
    monkeypatch.setattr(sync, "synchronize_policy_dependents", deny)


def declaration(value=None):
    value = value or candidate()
    body = {"candidate":value, "reviewed_at":AT, "review_sha256":review(value, AT)["sha256"], "memo":"synthetic declared opening"}
    return request(start.COMMAND, start.TARGET, body)


def save(value, guard=lambda _: {"synthetic":True}):
    return commands.execute(OWNER, value, writes_enabled=True, new_record_guard=guard)


def business_state():
    with database.db_session() as con:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE 'platform_command_%'")]
        return {name:list(con.execute('SELECT * FROM "' + name + '"')) for name in tables}


def test_preview_versioned_atomic_storage_does_not_change_any_business_table(temp_db):
    value = declaration(); before = business_state()
    preview = manage.preview({k:v for k,v in value.items() if k not in {"request_id","contract_version","confirmed"}})
    assert preview["scope"] == "NONE" and preview["after"]["version"] == 1 and temp_db.count("platform_command_audit") == 0
    out = save(value)
    assert business_state() == before and out["refresh"]["status"] == "complete"
    assert out["receipt"]["derived_state_at_commit"] == "NOT_REQUIRED"
    assert not out["receipt"]["facts"]["financial_ledger_changed"] and not out["receipt"]["facts"]["performance_tracking_started"]
    assert save(value, lambda _: pytest.fail("no replay admission"))["replayed"]
    state = manage.read_target(start.TARGET)["value"]
    assert state["latest"]["version"] == 1 and state["latest"]["request_id"] == value["request_id"]
    newer = candidate(); newer["cash_usd"] += 20
    v2 = declaration(newer); save(v2)
    state = manage.read_target(start.TARGET)["value"]
    assert [v["version"] for v in state["recent_versions"]] == [2,1] and business_state() == before
    assert core.get_receipt(OWNER, value["request_id"]) == out["receipt"]
    with database.db_session() as con:
        raw = con.execute("SELECT after_json FROM platform_command_audit WHERE request_id=?", (v2["request_id"],)).fetchone()[0]
    stored = json.loads(raw)
    assert stored["previous_request_id"] == value["request_id"] and stored["candidate"] == newer
    assert stored["review"] == review(newer, AT) and not stored["document_content_archived"]


@pytest.mark.parametrize("failure", ["receipt", "audit", "second-gate"])
def test_any_failed_commit_leaves_no_partial_candidate_version(temp_db, failure):
    value = declaration(); before = business_state()
    if failure != "second-gate":
        with database.db_session(write=True) as con:
            con.execute("CREATE TRIGGER fixture_fail BEFORE INSERT ON platform_command_"+failure+" BEGIN SELECT RAISE(ABORT,'fixture'); END")
    calls=[]
    def guard(con):
        calls.append(1)
        if failure == "second-gate" and len(calls)==2:
            raise core.APIError("BACKUP_NOT_READY", "expired", 503)
        return {"synthetic":True}
    with pytest.raises(Exception): save(value, guard)
    assert temp_db.count("platform_command_audit") == temp_db.count("platform_command_receipt") == 0
    assert business_state() == before and manage.read_target(start.TARGET)["value"]["latest"] is None


@pytest.mark.parametrize("problem", ["unknown","changed-review","future-review","expired-review","wrong-target"])
def test_unconfirmed_changed_expired_or_wrong_scope_candidates_rejected(temp_db, problem, monkeypatch):
    value = declaration()
    if problem == "unknown":
        value["body"]["candidate"]["cash_usd"] = None
        value["body"]["review_sha256"] = review(value["body"]["candidate"], AT)["sha256"]
    elif problem == "changed-review": value["body"]["candidate"]["cash_usd"] += 1
    elif problem == "future-review": monkeypatch.setattr(start,"now_utc",lambda:datetime.fromisoformat(AT)-timedelta(seconds=1))
    elif problem == "expired-review": monkeypatch.setattr(start,"now_utc",lambda:datetime.fromisoformat(AT)+timedelta(seconds=3601))
    else:
        value["target"] = {"kind":"NEW"}; value["expected_target_sha256"] = None
    with pytest.raises(core.APIError): save(value)
    assert temp_db.count("platform_command_audit") == temp_db.count("platform_command_receipt") == 0


def test_concurrent_version_cas_and_corrupt_history_fail_closed(temp_db):
    first = declaration(); stale = declaration()
    save(first)
    with pytest.raises(core.APIError) as error: save(stale)
    assert error.value.code == "STALE_TARGET"
    with database.db_session(write=True) as con:
        trigger = con.execute("SELECT sql FROM sqlite_master WHERE name='platform_command_audit_no_update'").fetchone()[0]
        con.execute("DROP TRIGGER platform_command_audit_no_update")  # Deliberate disposable corruption fixture.
        con.execute("UPDATE platform_command_audit SET after_json='{}'")
        con.execute(trigger)
    with pytest.raises(core.APIError) as error: manage.read_target(start.TARGET)
    assert error.value.code in {"EVIDENCE_MISMATCH","RECEIPT_INTEGRITY"}
