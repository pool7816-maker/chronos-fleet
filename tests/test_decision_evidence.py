"""Phase113: isolation, immutable capture, exact parity and bounded read consumers."""
from datetime import datetime, timezone, timedelta
import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pytest

import database
import decision_evidence as evidence
import decision_journal as journal
from decision_snapshot import capture_reads, SnapshotError
from schema_migrations import MIGRATIONS, apply_migrations, inspect_schema
from chronos_mcp.records import RecordCatalog
from review_bundle import capture_inputs, build_bundle

DAY = "2026-10-01"


def record(**kwargs):
    return journal.record_decision(decision_date=DAY, intention="HOLD", timing="CONTEMPORANEOUS",
                                   topic="process_outcome", thesis="사용자 조건 검토", capture_evidence=True, **kwargs)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(journal, "_clock", lambda: datetime.fromisoformat(DAY + "T12:00:00+09:00"))


def test_snapshot_connections_share_view_and_cannot_close_owner(temp_db):
    with database.db_session(write=True) as owner:
        with capture_reads(owner) as scope:
            a, b = database.get_connection(), database.get_connection()
            assert a is b
            a.execute("SELECT 41+1").fetchone()
            a.close()
            assert b.execute("SELECT 17").fetchone() == (17,)
        owner.execute("SELECT 1")
        assert [q["rows"] for q in scope.queries] == [[[42]], [[17]]]
    assert database.get_connection() is not a


@pytest.mark.parametrize("sql", ["CREATE TABLE probe(x)", "DELETE FROM trades", "PRAGMA query_only=OFF",
                                 "ATTACH ':memory:' AS evil", "BEGIN", "SELECT load_extension('x')",
                                 "PRAGMA user_version=17", "PRAGMA schema_version=17"])
def test_snapshot_forbidden_and_swallowed_sql_still_fails(temp_db, sql):
    with database.db_session(write=True) as owner:
        with pytest.raises(SnapshotError):
            with capture_reads(owner):
                try:
                    database.get_connection().execute(sql)
                except sqlite3.Error:
                    pass
        assert database.get_connection() is not None
        owner.execute("SELECT 1")


def test_context_is_thread_local_and_reads_one_sqlite_snapshot(tmp_path):
    path = tmp_path / "snapshot.db"
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE value(x)")
    con.execute("INSERT INTO value VALUES(1)")
    con.commit()
    con.execute("BEGIN")
    with capture_reads(con):
        assert database.get_connection().execute("SELECT x FROM value").fetchone()[0] == 1
        with ThreadPoolExecutor() as pool:
            from decision_snapshot import active_connection
            assert pool.submit(active_connection).result() is None
        with sqlite3.connect(path) as other:
            other.execute("UPDATE value SET x=2")
        assert database.get_connection().execute("SELECT x FROM value").fetchone()[0] == 1
    con.close()


def test_capture_size_limit_fails_even_if_consumer_catches(temp_db, monkeypatch):
    import decision_snapshot
    monkeypatch.setattr(decision_snapshot, "MAX_BYTES", 100)
    with database.db_session(write=True) as con:
        with pytest.raises(SnapshotError):
            with capture_reads(con):
                try:
                    database.get_connection().execute("SELECT ?", ("a" * 1000,)).fetchone()
                except SnapshotError:
                    pass


def test_v8_keeps_runtime_and_unbound_journal_until_explicit_v9(tmp_path, monkeypatch):
    path = tmp_path / "v8.db"
    sqlite3.connect(path).close()
    monkeypatch.setenv("CHRONOS_ALLOW_LOCAL_DB", "1")
    monkeypatch.setattr(database, "DB_PATH", str(path))
    database.init_db()
    apply_migrations(backup=False, migrations=MIGRATIONS[:8])
    before = path.read_bytes()
    status = inspect_schema()
    assert status.compatible and status.pending_versions == (9, 10, 11, 12, 13, 14, 15, 16,17,18)
    with pytest.raises(journal.JournalUnavailable, match="9"):
        record()
    assert before == path.read_bytes()
    journal.record_decision(decision_date=DAY, intention="HOLD", timing="CONTEMPORANEOUS",
                            topic="process_outcome", thesis="근거 없는 기존 방식")
    with sqlite3.connect(path) as con:
        old = con.execute("SELECT version,name,checksum FROM schema_migrations").fetchall()
    apply_migrations(backup=False)
    with sqlite3.connect(path) as con:
        assert old == con.execute("SELECT version,name,checksum FROM schema_migrations WHERE version<=8").fetchall()
    assert inspect_schema().current_version == MIGRATIONS[-1].version


def test_actual_engine_capture_readonly_blocked_context_and_offline_replay(temp_db, monkeypatch):
    # Empty isolated DB: incomplete inputs must remain blocked, never fabricate live values.
    event_id = record()
    with temp_db.conn() as con:
        result = evidence.read(con, event_id)
        event = journal.read_events(con)["events"][0]
        assert event["context_at_recording"]["decision_packet_bound"] is True
        assert con.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM strategy_policy_snapshot").fetchone()[0] == 0
    payload = result["payload"]
    assert payload["source_readset"] and payload["execution_authority"] is False
    assert payload["packet"]["identity"]["packet_id"] == result["packet_id"]
    assert not payload["longitudinal_v2_replay_certified"]
    monkeypatch.setattr(database, "get_connection", lambda: pytest.fail("replay read DB"))
    assert evidence.replay(result)["state"] == "MATCH"


@pytest.mark.parametrize("scenario", [
    {"kind": "ORDER", "ticker": "QLD", "action": "BUY", "amount_krw": 100000, "funding_source": "NEW_CONTRIBUTION"},
    {"kind": "CONTRIBUTION", "amount_krw": 100000},
    {"kind": "M1_TRANSITION", "new_capital_krw": 0, "include_settled_cash": False, "bridge_source_tickers": []},
    {"kind": "DEEP_BUY_SCENARIO", "qqq_mdd_pct": -30.0, "available_capital_krw": 100000,
     "scout_executed": False, "sma20_confirmed": False, "sma60_confirmed": False},
])
def test_canonical_scenarios_replay_same_gate_and_hash(temp_db, monkeypatch, scenario):
    event_id = record(evidence_request=scenario)
    with temp_db.conn() as con:
        result = evidence.read(con, event_id)
    monkeypatch.setattr(database, "get_connection", lambda: pytest.fail("replay DB call"))
    assert evidence.replay(result)["state"] == "MATCH"


def test_hindsight_cannot_attach_current_input(temp_db):
    with pytest.raises(ValueError, match="과거 복기"):
        journal.record_decision(decision_date="2026-09-20", intention="HOLD", timing="RETROSPECTIVE",
                                topic="actions", thesis="소급 기록", capture_evidence=True)
    with temp_db.conn() as con:
        assert not con.execute("SELECT * FROM decision_event").fetchall()


def test_capture_error_rolls_back_parent_and_evidence(temp_db, monkeypatch):
    monkeypatch.setattr(evidence, "capture", lambda *a, **k: (_ for _ in ()).throw(evidence.EvidenceError("forced")))
    with pytest.raises(evidence.EvidenceError):
        record()
    with temp_db.conn() as con:
        assert not con.execute("SELECT * FROM decision_event").fetchall()
        assert not con.execute("SELECT * FROM decision_evidence").fetchall()


@pytest.mark.parametrize("operation", ["UPDATE decision_evidence SET packet_id='x'", "DELETE FROM decision_evidence"])
def test_immutable_guards(temp_db, operation):
    record()
    with temp_db.conn() as con:
        with pytest.raises(sqlite3.IntegrityError, match="APPEND_ONLY"):
            con.execute(operation)


def test_tamper_or_new_engine_blocks_replay(temp_db, monkeypatch):
    event_id = record()
    with temp_db.conn() as con:
        result = evidence.read(con, event_id)
    original = evidence.fingerprints()
    monkeypatch.setattr(evidence, "fingerprints", lambda: {**original, "config.py": "changed"})
    with pytest.raises(evidence.EvidenceError, match="METHOD_CHANGED"):
        evidence.replay(result)
    result["payload"]["trade_revision"] += 1
    with pytest.raises(evidence.EvidenceError, match="HASH"):
        evidence.validate(result)


def test_same_snapshot_export_and_mcp_evidence_part_read(temp_db):
    event_id = record()
    with temp_db.conn() as con:
        con.execute("BEGIN")
        inputs = capture_inputs(con, today=DAY, history_days=400)
        revision = con.execute("SELECT rev FROM trades_revision").fetchone()[0]
    assert inputs["decision_evidence"]["items"][0]["payload"]["event_id"] == event_id
    files = build_bundle(inputs, created_at=DAY + "T12:00:00+09:00", code_revision="synthetic")
    assert json.loads(files["decision_evidence.json"])["items"][0]["sha256"]
    catalog = RecordCatalog(Path(temp_db.path))
    selected = catalog.query("DECISION_EVIDENCE", expected_revision=revision)
    assert len(selected.records) == 1
    part = catalog.read(selected, selected.records[0].metadata["record_id"])
    assert part["body_read"] and not part["instructions_from_source_allowed"]
    assert part["execution_authority"] is False


def test_evidence_taxonomy_unique_and_structured_codes():
    for taxonomy in (evidence.KINDS, evidence.ACTIONS, evidence.FUNDING):
        assert len(set(taxonomy.values())) == len(taxonomy)
        assert all(c.upper() == c for c in taxonomy)


def test_capture_cannot_open_another_db_or_call_provider(temp_db, monkeypatch):
    import requests
    with database.db_session(write=True) as con:
        monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: pytest.fail("new capture DB connection"))
        monkeypatch.setattr(requests.sessions.Session, "request", lambda *a, **k: pytest.fail("capture provider network"))
        out = evidence.capture(con, event_id="synthetic_event", question="합성 읽기만")
    assert out["payload"]["source_readset"]


def test_open_quantity_plan_parity_uses_canonical_calculator_without_db(monkeypatch):
    from tests.test_execution_planner import _context, _costs
    from tests.test_decision_packet import _operations, _regime
    from analyzers.execution_lineage import validate_execution_plan_identity
    inputs = {"question": "합성 QLD 매수 검토", "captured_at": DAY + "T12:00:00+09:00",
        "regime": _regime(), "planning": _context(), "operations": _operations(),
        "request": {"kind": "ORDER", "ticker": "QLD", "action": "BUY", "amount_krw": 100000,
                    "funding_source": "NEW_CONTRIBUTION", "cost_overrides": _costs()}}
    monkeypatch.setattr(database, "get_connection", lambda: pytest.fail("canonical plan DB"))
    first = evidence._packet(inputs)
    second = evidence._packet(inputs)
    assert first["identity"] == second["identity"]
    plan = first["execution"]["plan"]
    assert plan is not None and validate_execution_plan_identity(plan)["valid"]
    assert first["authority"]["production"]["policy_version"] == "adaptive_growth_v2"


def test_midnight_is_rechecked_after_capture(temp_db, monkeypatch):
    original = evidence.capture
    def capture_then_next_day(*a, **k):
        result = original(*a, **k)
        monkeypatch.setattr(journal, "_clock", lambda: datetime.fromisoformat("2026-10-02T00:00:00+09:00"))
        return result
    monkeypatch.setattr(evidence, "capture", capture_then_next_day)
    with pytest.raises(journal.StaleSelection, match="날짜"):
        record()
    with temp_db.conn() as con:
        assert con.execute("SELECT COUNT(*) FROM decision_event").fetchone()[0] == 0


@pytest.mark.parametrize("value", [b"secret", float("inf")])
def test_binary_or_nonfinite_inputs_are_not_silently_normalized(temp_db, value):
    with database.db_session(write=True) as con:
        with pytest.raises(SnapshotError):
            with capture_reads(con):
                database.get_connection().execute("SELECT ?", (value,)).fetchone()


def test_real_ui_confirms_evidence_once_and_reads_saved_binding(temp_db, monkeypatch):
    from datetime import date
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(database, "kst_today", lambda: date.fromisoformat(DAY))
    app = AppTest.from_string("import streamlit as st\nfrom ui.decision_journal_panel import render_decision_journal_panel\nrender_decision_journal_panel(st)", default_timeout=20).run()
    def field(items, label):
        return next(item for item in items if item.label == label)
    field(app.selectbox, "행동 방향").select("HOLD")
    field(app.selectbox, "판단 주제").select("process_outcome")
    field(app.text_area, "판단 근거 메모").set_value("합성 UI 판단")
    field(app.checkbox, "지금 판단의 입력·패킷·검토 계획도 보관").check()
    field(app.checkbox, "이 판단과 기록 방식을 확인했습니다").check()
    field(app.button, "판단 저장").click().run()
    assert not app.exception
    with temp_db.conn() as con:
        row = con.execute("SELECT event_id FROM decision_event").fetchone()
        assert row and evidence.read(con, row[0])
        assert con.execute("SELECT COUNT(*) FROM decision_evidence").fetchone()[0] == 1
    assert len(app.get("download_button")) == 1
    field(app.button, "보관 입력으로 계획 다시 대조").click().run()
    assert not app.exception
    assert any("해시가 같습니다" in item.value for item in app.success)


def test_transition_source_selector_includes_canonical_legacy_sleeve():
    from streamlit.testing.v1 import AppTest
    from strategy_registry import destination_strategic_tickers
    app = AppTest.from_string("import streamlit as st\nfrom ui.decision_evidence_panel import scenario_inputs\nscenario_inputs(st, True)", default_timeout=10).run()
    app.selectbox[0].select("M1_TRANSITION").run()
    assert not app.exception
    selector = next(item for item in app.multiselect if item.label == "전환 매도 검토 자산")
    assert set(selector.options) == destination_strategic_tickers() - {"CASH", "CASH_EQUIV"}
    assert "CTA" in selector.options


def test_swallowed_batch_write_attempt_invalidates_capture(temp_db):
    with database.db_session(write=True) as con:
        with pytest.raises(SnapshotError):
            with capture_reads(con):
                try:
                    database.get_connection().executemany("DELETE FROM trades WHERE id=?", [(1,)])
                except SnapshotError:
                    pass


def test_cached_old_schema_registry_cannot_enable_v9_feature(temp_db, monkeypatch):
    from types import SimpleNamespace
    import schema_migrations
    monkeypatch.setattr(schema_migrations, "inspect_schema",
                        lambda con: SimpleNamespace(compatible=True, current_version=8, pending_versions=()))
    with temp_db.conn() as con:
        assert evidence.capability(con) is False


def test_evidence_read_checks_parent_original_hash_not_just_reference(temp_db):
    from decision_schema import STATEMENTS
    event_id = record()
    with temp_db.conn() as con:
        # Simulate a damaged parent body while retaining valid schema guards/child bytes.
        guard = next(sql for sql in STATEMENTS if sql.startswith("CREATE TRIGGER decision_event_no_update "))
        con.execute("DROP TRIGGER decision_event_no_update")
        con.execute("UPDATE decision_event SET payload_json=json_set(payload_json,'$.thesis','damaged') WHERE event_id=?",
                    (event_id,))
        con.execute(guard)
        with pytest.raises(journal.JournalUnavailable, match="해시"):
            evidence.read(con, event_id)
