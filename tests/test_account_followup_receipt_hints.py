"""Real disposable receipts/audits and pure incomplete hints; no real accounts."""
from copy import deepcopy
from datetime import datetime, timezone
import sqlite3
import socket

import pytest

import account_followup_receipt_hints as hints
from account_followup_events import blank_inputs, review as review_events
from account_followup_preparation import capture as capture_source
import database
import platform_api_core as core
import platform_commands as commands
from research_observations import ResearchError, digest
from tests.test_declared_account_report import opening, NOW
from tests.test_platform_api import OWNER
from tests.test_platform_commands import request


@pytest.fixture
def stored(temp_db, monkeypatch):
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromisoformat(NOW).astimezone(tz or timezone.utc)
    monkeypatch.setattr(commands, "datetime", FixedDatetime)
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, "synchronize_portfolio_dependents", lambda *a, **k: {"status": "partial"})
    with database.db_session(write=True) as con:
        con.execute("INSERT INTO portfolio_etf(date,ticker,price,price_asof) VALUES('2026-11-03','QQQ',101.,'2026-11-02')")
        con.execute("INSERT INTO portfolio_etf(date,ticker,price,price_asof) VALUES('2026-11-04','QQQ',102.,'2026-11-03')")
    def create(known=True):
        envelope = request("DIVIDEND_RECORD")
        envelope["body"].update(date="2026-11-02", source_ticker="QQQ", net_cash_usd=4., fx_rate=1.,
                                gross_usd=5. if known else None, withholding_usd=1. if known else None)
        saved = commands.execute(OWNER, envelope, writes_enabled=True, new_record_guard=lambda _: {"synthetic": True})
        with core.readonly_snapshot() as scope:
            prepared = capture_source(scope.connection, opening(), "2026-11-03", NOW)
        ref = next(item["reference"] for item in hints.choices(prepared)
                   if item["row"]["request_id"] == envelope["request_id"])
        with core.readonly_snapshot() as scope:
            hint = hints.capture(scope.connection, opening(), prepared, ref, NOW)
            assert scope.connection.execute("SELECT total_changes()").fetchone()[0] == 0
        return {"request": envelope, "receipt": saved["receipt"], "prepared": prepared, "reference": ref, "hint": hint}
    return create


def recapture(item):
    with core.readonly_snapshot() as scope:
        return hints.capture(scope.connection, opening(), item["prepared"], item["reference"], NOW)


def change_cell(table, column, value, request_id):
    """Corruption in a disposable fixture only; restore immutable trigger."""
    with database.db_session(write=True) as con:
        name = table + "_no_update"
        trigger = con.execute("SELECT sql FROM sqlite_master WHERE name=?", (name,)).fetchone()
        if trigger: con.execute(f"DROP TRIGGER {name}")
        con.execute(f"UPDATE {table} SET {column}=? WHERE request_id=?", (value, request_id))
        if trigger: con.execute(trigger[0])


def event_review(item):
    values = blank_inputs(item["prepared"])
    values.update(event_count=1, events=[{"id": "event-001", **deepcopy(item["hint"]["payload"]["candidate"])}])
    return review_events(opening(), item["prepared"], values, NOW)


def test_known_values_are_only_an_incomplete_hint_and_original_material_is_bound(stored):
    item = stored()
    body = item["hint"]["payload"]
    assert body["candidate"] == {"kind": "DIVIDEND", "date": None, "evidence": "receipt:" + item["request"]["request_id"],
        "facts": {"ticker": "QQQ", "gross_usd": 5., "withholding_usd": 1., "pay_date": "2026-11-02"}}
    assert all(value is False for value in body["confirmations"].values())
    assert body["receipt_read_sha256"] == digest(body["captured_material"])
    assert recapture(item) == item["hint"]
    assert not body["entitlement_date_verified"] and not body["account_events_complete"]
    assert not body["db_writes"] and not body["performance_tracking_started"]
    assert event_review(item)["payload"]["draft"] is None


def test_net_only_never_becomes_gross_or_zero_tax_and_cash_day_is_not_entitlement(stored):
    body = stored(known=False)["hint"]["payload"]
    assert body["stored_net_cash_usd"] == 4.
    assert body["candidate"]["facts"]["gross_usd"] is body["candidate"]["facts"]["withholding_usd"] is None
    assert body["candidate"]["date"] is None and body["candidate"]["facts"]["pay_date"] == "2026-11-02"


@pytest.mark.parametrize("problem", ["changed-response", "changed-recorded", "duplicate-json", "audit-corrupt",
    "trade-changed", "ambiguous-principal", "legacy-collision"])
def test_changed_ambiguous_and_corrupted_sources_fail_closed(stored, problem):
    item = stored()
    request_id = item["request"]["request_id"]
    if problem == "changed-response": change_cell("platform_command_receipt", "response_sha256", "f" * 64, request_id)
    elif problem == "changed-recorded": change_cell("platform_command_receipt", "recorded_at", "2030-01-01T00:00:00+00:00", request_id)
    elif problem == "duplicate-json":
        raw = core.canonical(item["receipt"]).replace('"saved":true', '"saved":true,"saved":true')
        change_cell("platform_command_receipt", "response_json", raw, request_id)
    elif problem == "audit-corrupt": change_cell("platform_command_audit", "after_sha256", "f" * 64, request_id)
    elif problem == "trade-changed":
        with database.db_session(write=True) as con:
            con.execute("UPDATE trades SET quantity=99 WHERE id=?", (item["receipt"]["facts"]["trade_id"],))
    elif problem == "ambiguous-principal":
        with database.db_session(write=True) as con:
            con.execute("INSERT INTO platform_command_receipt SELECT 'other-owner',request_id,command,request_sha256,recorded_at,"
                "target_json,expected_state_token,response_json,response_sha256,admission_evidence_sha256 FROM platform_command_receipt")
    else:
        with database.db_session(write=True) as con:
            con.execute("INSERT INTO platform_record_receipt VALUES(?,?,'CASH',?,'now','{}',?)",
                        ("other-owner", request_id, "0" * 64, "0" * 64))
    with pytest.raises((ResearchError, core.APIError)):
        recapture(item)


def test_original_request_semantics_are_checked_even_when_all_relevant_hashes_are_recomputed(stored):
    item = stored()
    altered = deepcopy(item["receipt"])
    altered["request"]["body"]["source_ticker"] = "SPY"
    altered["request_sha256"] = core.digest(altered["request"])
    request_id = item["request"]["request_id"]
    change_cell("platform_command_receipt", "request_sha256", altered["request_sha256"], request_id)
    change_cell("platform_command_receipt", "response_json", core.canonical(altered), request_id)
    change_cell("platform_command_receipt", "response_sha256", core.digest(altered), request_id)
    with core.readonly_snapshot() as scope:
        item["prepared"] = capture_source(scope.connection, opening(), "2026-11-03", NOW)
    item["reference"] = hints.choices(item["prepared"])[0]["reference"]
    with pytest.raises(ResearchError, match="SAVED_FACTS_CHANGED"):
        recapture(item)


def test_passive_helpers_are_pure_and_duplicate_hint_application_preserves_original_hash(stored, monkeypatch):
    item = stored()
    def deny(*args, **kwargs): pytest.fail("passive hint touched IO")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    original = event_review(item)
    wrapped = hints.bundle(original, [{"event_id": "event-001", "hint": item["hint"]}])
    assert hints.unbundle(wrapped)[0] == original
    assert original["sha256"] == digest(original["payload"])
    with pytest.raises(ResearchError, match="DUPLICATE_USE"):
        hints.bundle(original, wrapped["payload"]["bindings"] * 2)


def test_explicit_owner_selection_size_and_future_read_are_required(stored, monkeypatch):
    item = stored()
    with core.readonly_snapshot() as scope:
        with pytest.raises(ResearchError, match="EXPLICIT_DIVIDEND_SELECTION"):
            hints.capture(scope.connection, opening(), item["prepared"], "not-selected", NOW)
        with pytest.raises(ResearchError):
            hints.capture(scope.connection, opening(), item["prepared"], item["reference"], "2026-11-03T01:00:00+00:00")
    con = sqlite3.connect(":memory:")
    try:
        with pytest.raises(ResearchError, match="OWNER_SNAPSHOT"):
            hints.capture(con, opening(), item["prepared"], item["reference"], NOW)
    finally: con.close()
    monkeypatch.setattr(hints, "MAX_RECORD_BYTES", 10)
    with pytest.raises(ResearchError, match="SOURCE_SIZE"): recapture(item)


def test_hint_calculation_rechecks_same_ro_source_original_request_and_audit(stored):
    from ui.account_followup_receipt_hints_panel import revalidate
    item = stored()
    wrapped = hints.bundle(event_review(item), [{"event_id": "event-001", "hint": item["hint"]}])
    assert revalidate(opening(), None, wrapped, NOW)["payload"]["source_sha256"] == item["prepared"]["payload"]["source_sha256"]
    # Semantically equal but changed raw audit bytes retain canonical DB hashes.
    # The hint pins the actual read material as well and must require reprepare.
    with database.db_session() as con:
        raw = con.execute("SELECT before_json FROM platform_command_audit").fetchone()[0]
    change_cell("platform_command_audit", "before_json", raw + " ", item["request"]["request_id"])
    with pytest.raises(ResearchError, match="CHANGED"):
        revalidate(opening(), None, wrapped, NOW)


@pytest.mark.parametrize("kind", ["edited-slot", "same-receipt", "duplicate-target"])
def test_apply_never_overwrites_user_edits_or_reuses_a_receipt(stored, kind):
    from ui.account_followup_receipt_hints_panel import apply_hint
    item = stored()
    state = {"p_count": 2, "p_0_kind": "UNREVIEWED", "p_1_kind": "UNREVIEWED"}
    if kind == "edited-slot":
        state.update(p_0_kind="DIVIDEND", p_0_DIVIDEND_gross_usd=99.)
    else:
        apply_hint(state, item["prepared"], "p", 0, item["hint"])
        if kind == "duplicate-target":
            # Reverting fields does not release the one-use binding.
            for key in list(state):
                if key.startswith("p_0_"): state.pop(key)
    before = deepcopy(state)
    target = 1 if kind == "same-receipt" else 0
    with pytest.raises(ResearchError, match="ALREADY_USED_OR_EDITED"):
        apply_hint(state, item["prepared"], "p", target, item["hint"])
    assert state == before
