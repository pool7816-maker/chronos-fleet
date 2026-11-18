"""Phase111: isolated migrations, immutable records, stale UI and read-only consumers."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3

import pytest

import database
import decision_journal as journal
from decision_journal import JournalUnavailable, StaleSelection
from decision_schema import TABLE_COLUMNS
from schema_migrations import MIGRATIONS, Migration, apply_migrations, inspect_schema, SchemaMigrationError
from chronos_mcp.records import RecordCatalog, RecordsUnavailable
from chronos_mcp.research import RecordChanged

DAY = "2026-10-01"


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(journal, "_clock", lambda: datetime.fromisoformat(DAY + "T12:00:00+09:00"))


@pytest.fixture
def v7_db(tmp_path, monkeypatch):
    path = tmp_path / "v7.db"
    sqlite3.connect(path).close()
    monkeypatch.setenv("CHRONOS_ALLOW_LOCAL_DB", "1")
    monkeypatch.setattr(database, "DB_PATH", str(path))
    database.init_db()
    apply_migrations(backup=False, migrations=MIGRATIONS[:7])
    return path


def event(**kwargs):
    return journal.record_decision(**{"decision_date": DAY, "intention": "BUY", "timing": "CONTEMPORANEOUS",
                                     "topic": "actions", "ticker": "QLD", "thesis": "조건을 확인한 사용자 판단", **kwargs})


def read(temp_db, **kwargs):
    with temp_db.conn() as con:
        return journal.read_events(con, **kwargs)


def get_event(temp_db, event_id):
    return next(row for row in read(temp_db)["events"] if row["event_id"] == event_id)


def trade(temp_db, **kwargs):
    with temp_db.conn() as con:
        cursor = con.execute("INSERT INTO trades(date,ticker,action,quantity,price,memo,leg_type) VALUES(?,?,?,?,?,?,?)",
                             tuple({"date": DAY, "ticker": "QLD", "action": "BUY", "quantity": 2, "price": 100,
                                    "memo": "실제 사용자 원장", "leg_type": "ASSET", **kwargs}.values()))
        trade_id = cursor.lastrowid
    with temp_db.conn() as con:
        return next(row for row in journal.trade_candidates(con) if row["id"] == trade_id)


def review(temp_db, event_id, **kwargs):
    current = get_event(temp_db, event_id)
    return journal.record_review(**{"event_id": event_id, "review_date": DAY,
        "process_grade": "GOOD", "outcome_grade": "BAD", "process_note": "규칙과 당시 정보 충족", "outcome_note": "관찰 결과 손실",
        "expected_review_id": current["latest_review"]["id"] if current["latest_review"] else None,
        "expected_links_sha256": journal.digest(current["active_trade_links"]), **kwargs})


def file_state(path):
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns


def test_v7_runtime_works_until_explicit_optional_migration(v7_db):
    before = file_state(v7_db)
    status = inspect_schema()
    assert status.compatible and status.current_version == 7 and status.pending_versions == (8, 9, 10, 11, 12, 13, 14, 15, 16,17,18)
    with sqlite3.connect(v7_db) as con:
        assert journal.read_optional_events(con)["state"] == "OPTIONAL_MIGRATION_REQUIRED"
    assert file_state(v7_db) == before
    with pytest.raises(JournalUnavailable):
        event()
    assert file_state(v7_db) == before
    rows_before = []
    with sqlite3.connect(v7_db) as con:
        rows_before = con.execute("SELECT * FROM schema_migrations ORDER BY version").fetchall()
    assert apply_migrations(backup=False).current_version == MIGRATIONS[-1].version
    with sqlite3.connect(v7_db) as con:
        assert journal.capability(con)["available"]
        assert rows_before == con.execute("SELECT * FROM schema_migrations WHERE version<=7 ORDER BY version").fetchall()
    after = file_state(v7_db)
    apply_migrations(backup=False)
    assert file_state(v7_db) == after


def test_required_pending_still_blocks_and_optional_checksum_cannot_be_ignored(v7_db):
    with sqlite3.connect(v7_db) as con:
        con.execute("DELETE FROM schema_migrations WHERE version=7")
    assert not inspect_schema().compatible
    apply_migrations(backup=False)
    with sqlite3.connect(v7_db) as con:
        con.execute("UPDATE schema_migrations SET checksum='tampered' WHERE version=8")
    assert not inspect_schema().compatible
    with pytest.raises(SchemaMigrationError):
        apply_migrations(backup=False)


def test_failed_optional_ddl_rolls_back_without_touching_v7(v7_db):
    def fail(con):
        con.execute("CREATE TABLE decision_probe(id INTEGER)")
        raise RuntimeError("forced optional failure")
    migration = Migration(8, "failing optional", "test", fail, lambda c: [], required_for_runtime=False)
    with pytest.raises(RuntimeError, match="forced optional failure"):
        apply_migrations(backup=False, migrations=(*MIGRATIONS[:7], migration))
    with sqlite3.connect(v7_db) as con:
        assert con.execute("SELECT name FROM sqlite_master WHERE name='decision_probe'").fetchone() is None
        assert inspect_schema(con).compatible and inspect_schema(con).pending_versions == (8, 9, 10, 11, 12, 13, 14, 15, 16,17,18)


def test_retrospective_date_and_source_hash_never_certify_prior_knowledge(temp_db):
    event_id = event(decision_date="2026-09-20", timing="RETROSPECTIVE", source_ref="월간리뷰 ID",
                     source_excerpt="검토 원문", invalidation="반증 조건")
    result = get_event(temp_db, event_id)
    assert result["recorded_at"].startswith(DAY)
    assert result["knowledge_timing"] == "RETROSPECTIVE_NOT_PRIOR_KNOWLEDGE"
    assert result["source"]["excerpt_sha256"] == hashlib.sha256("검토 원문".encode()).hexdigest()
    assert result["source"]["authenticity_verified"] is False
    assert result["context_at_recording"]["decision_packet_bound"] is False
    assert len(result["context_at_recording"]["reference_hashes"]) == 4


@pytest.mark.parametrize("kwargs", [
    {"decision_date": "2026-09-30"}, {"decision_date": "2026-10-02", "timing": "RETROSPECTIVE"},
    {"timing": "사전"}, {"intention": "ASK"}, {"topic": "all"}, {"topic": "unknown"},
    {"ticker": "QLD'; DROP TABLE trades"}, {"thesis": " "}, {"source_ref": "ID만"},
    {"source_excerpt": "원문만"}, {"correction_of": "없는 판단"},
])
def test_decision_validation_is_atomic(temp_db, kwargs):
    with pytest.raises(ValueError):
        event(**kwargs)
    assert read(temp_db)["matched_count"] == 0


def test_correction_keeps_both_events(temp_db):
    first = event()
    second = event(correction_of=first, thesis="정정 근거")
    assert get_event(temp_db, second)["correction_of"] == first
    assert get_event(temp_db, first)["thesis"] == "조건을 확인한 사용자 판단"


@pytest.mark.parametrize("table", TABLE_COLUMNS)
@pytest.mark.parametrize("operation", ("UPDATE", "DELETE"))
def test_raw_database_mutations_are_rejected(temp_db, table, operation):
    event_id = event()
    t = trade(temp_db)
    journal.change_trade_link(event_id=event_id, trade_id=t["id"], operation="LINK", expected_trade_sha256=t["sha256"])
    review(temp_db, event_id)
    with temp_db.conn() as con:
        with pytest.raises(sqlite3.IntegrityError, match="APPEND_ONLY"):
            con.execute(f"UPDATE {table} SET sha256='changed'" if operation == "UPDATE" else f"DELETE FROM {table}")


def test_parent_guard_and_tampered_immutable_guard_fail_closed(temp_db):
    with temp_db.conn() as con:
        with pytest.raises(sqlite3.IntegrityError, match="EVENT_MISSING"):
            con.execute("INSERT INTO decision_review(event_id,review_date,recorded_at,process_grade,outcome_grade,payload_json,sha256) VALUES('absent','2026-10-01','now','GOOD','BAD','{}','hash')")
        con.execute("DROP TRIGGER decision_event_no_update")
        con.execute("CREATE TRIGGER decision_event_no_update BEFORE UPDATE ON decision_event BEGIN SELECT 1; END")
        assert not inspect_schema(con).compatible
        assert not journal.capability(con)["available"]


def test_link_rechecks_trade_and_preserves_changed_deleted_and_unlinked_history(temp_db):
    event_id = event()
    t = trade(temp_db)
    with temp_db.conn() as con:
        con.execute("UPDATE trades SET price=101 WHERE id=?", (t["id"],))
    with pytest.raises(StaleSelection):
        journal.change_trade_link(event_id=event_id, trade_id=t["id"], operation="LINK", expected_trade_sha256=t["sha256"])
    with temp_db.conn() as con:
        fresh = journal.trade_candidates(con)[0]
    link_id = journal.change_trade_link(event_id=event_id, trade_id=t["id"], operation="LINK", expected_trade_sha256=fresh["sha256"])
    assert get_event(temp_db, event_id)["active_trade_links"][0]["ledger_state"] == "MATCH"
    with temp_db.conn() as con:
        con.execute("UPDATE trades SET quantity=9 WHERE id=?", (t["id"],))
    assert get_event(temp_db, event_id)["active_trade_links"][0]["ledger_state"] == "CHANGED"
    review(temp_db, event_id)
    with temp_db.conn() as con:
        con.execute("DELETE FROM trades WHERE id=?", (t["id"],))
    result = get_event(temp_db, event_id)
    assert result["active_trade_links"][0]["ledger_state"] == "DELETED"
    assert result["latest_review"]["trade_links_at_review"][0]["ledger_state"] == "CHANGED"
    journal.change_trade_link(event_id=event_id, trade_id=t["id"], operation="UNLINK", expected_link_id=link_id, memo="삭제 거래 연결 해제")
    result = get_event(temp_db, event_id)
    assert not result["active_trade_links"] and len(result["trade_link_history"]) == 2
    assert result["trade_link_history"][0]["trade_snapshot"]["quantity"] == 2


@pytest.mark.parametrize("event_kw,trade_kw", [
    ({}, {"ticker": "WMT"}), ({}, {"action": "SELL"}), ({"intention": "HOLD"}, {}),
    ({"intention": "DEFER"}, {}), ({}, {"date": "2026-09-30"}),
])
def test_wrong_direction_and_backdated_trade_link_blocked(temp_db, event_kw, trade_kw):
    event_id = event(**event_kw)
    t = trade(temp_db, **trade_kw)
    with pytest.raises(ValueError):
        journal.change_trade_link(event_id=event_id, trade_id=t["id"], operation="LINK", expected_trade_sha256=t["sha256"])
    assert not get_event(temp_db, event_id)["trade_link_history"]


def test_same_day_link_not_certified_pretrade_and_link_changes_are_guarded(temp_db):
    event_id = event()
    t = trade(temp_db)
    link_id = journal.change_trade_link(event_id=event_id, trade_id=t["id"], operation="LINK", expected_trade_sha256=t["sha256"])
    link = get_event(temp_db, event_id)["active_trade_links"][0]
    assert link["chronology"] == "SAME_DAY_ORDER_UNKNOWN" and link["execution_authority"] is False
    with pytest.raises(StaleSelection):
        journal.change_trade_link(event_id=event_id, trade_id=t["id"], operation="UNLINK", memo="정정")
    with pytest.raises(ValueError):
        journal.change_trade_link(event_id=event_id, trade_id=t["id"], operation="UNLINK", expected_link_id=link_id, memo="")


@pytest.mark.parametrize("process,outcome,quadrant", [("GOOD", "GOOD", "GOOD_GOOD"), ("GOOD", "BAD", "GOOD_BAD"),
    ("BAD", "GOOD", "BAD_GOOD"), ("BAD", "BAD", "BAD_BAD"), ("UNRATED", "GOOD", "UNRATED")])
def test_process_and_outcome_independent_with_append_only_reviews(temp_db, process, outcome, quadrant):
    event_id = event(intention="DEFER")
    first = review(temp_db, event_id, process_grade=process, outcome_grade=outcome)
    second = review(temp_db, event_id, outcome_grade="UNRATED", outcome_note="측정 대기")
    result = get_event(temp_db, event_id)
    assert result["review_history"][0]["quadrant"] == quadrant
    assert result["latest_review"]["id"] == second and result["latest_review"]["supersedes_review_id"] == first
    assert result["latest_review"]["outcome_grade"] == "UNRATED"


def test_stale_review_and_current_ledger_changes_block_submission(temp_db):
    event_id = event()
    t = trade(temp_db)
    journal.change_trade_link(event_id=event_id, trade_id=t["id"], operation="LINK", expected_trade_sha256=t["sha256"])
    current = get_event(temp_db, event_id)
    first = review(temp_db, event_id)
    with pytest.raises(StaleSelection):
        review(temp_db, event_id, expected_review_id=None)
    with temp_db.conn() as con:
        con.execute("UPDATE trades SET price=102 WHERE id=?", (t["id"],))
    with pytest.raises(StaleSelection):
        review(temp_db, event_id, expected_review_id=first, expected_links_sha256=journal.digest(current["active_trade_links"]))
    assert len(get_event(temp_db, event_id)["review_history"]) == 1


@pytest.mark.parametrize("kwargs", [
    {"process_note": ""}, {"outcome_note": ""}, {"review_date": "2026-09-30"},
    {"metric": "RETURN_PCT", "metric_value": float("nan")},
    {"metric": "RETURN_PCT", "metric_value": 2, "source_ref": "測定", "measurement_start": DAY, "measurement_end": "2026-10-02"},
    {"metric": "NONE", "metric_value": 2},
])
def test_review_invalid_inputs_do_not_write(temp_db, kwargs):
    event_id = event()
    with pytest.raises(ValueError):
        review(temp_db, event_id, **kwargs)
    assert not get_event(temp_db, event_id)["review_history"]


def test_metric_units_dates_and_source_are_user_declared(temp_db):
    event_id = event()
    review(temp_db, event_id, metric="RETURN_PCT", metric_value=-3.5, measurement_start=DAY,
           measurement_end=DAY, source_ref="보관 평가표")
    measurement = get_event(temp_db, event_id)["latest_review"]["measurement"]
    assert measurement["metric"] == "RETURN_PCT" and measurement["value"] == -3.5
    assert measurement["authority"] == "USER_DECLARED_NOT_CALCULATED_OR_ATTRIBUTED"


def test_reads_and_mcp_leave_database_unchanged_and_detect_review_changes(temp_db):
    event_id = event(source_ref="자료 ID", source_excerpt="원문 비공개 메모")
    before = file_state(temp_db.path)
    catalog = RecordCatalog(temp_db.path)
    with temp_db.conn() as con:
        revision = database.get_trade_revision(con)
    selected = catalog.query("DECISION_EVENT", ticker="QLD", date_from=DAY, date_to=DAY, expected_revision=revision)
    meta = selected.records[0].metadata
    assert "비공개" not in json.dumps(meta, ensure_ascii=False)
    body = catalog.read(selected, meta["record_id"])
    assert json.loads(body["content"])["source"]["excerpt"] == "원문 비공개 메모"
    assert body["execution_proof"] is False and body["instructions_from_source_allowed"] is False
    assert file_state(temp_db.path) == before
    review(temp_db, event_id)
    with pytest.raises(RecordChanged):
        catalog.read(selected, meta["record_id"])


def test_mcp_old_db_reports_feature_unavailable_not_empty(v7_db):
    with sqlite3.connect(v7_db) as con:
        revision = database.get_trade_revision(con)
    with pytest.raises(RecordsUnavailable, match="OPTIONAL_MIGRATION_REQUIRED"):
        RecordCatalog(v7_db).query("DECISION_EVENT", expected_revision=revision)


def test_journal_bundle_joins_existing_snapshot_and_hash_manifest(temp_db):
    from review_bundle import capture_inputs, read_snapshot, build_bundle, strict_json
    event_id = event()
    with temp_db.conn() as con:
        con.execute("PRAGMA journal_mode=WAL")
    with read_snapshot(Path(temp_db.path)) as con:
        captured = capture_inputs(con, today=DAY)
        review(temp_db, event_id)
        assert not captured["decision_journal"]["events"][0]["review_history"]
        assert not journal.read_events(con)["events"][0]["review_history"]
    files = build_bundle(captured, created_at=DAY + "T12:00:00+09:00", code_revision="fixture")
    assert strict_json(files["decision_journal.json"])["events"][0]["event_id"] == event_id
    manifest = strict_json(files["manifest.json"])
    assert manifest["files"]["decision_journal.json"]["sha256"] == hashlib.sha256(files["decision_journal.json"]).hexdigest()


def test_old_schema_bundle_labels_optional_feature_missing(v7_db):
    from review_bundle import capture_inputs, read_snapshot
    with read_snapshot(v7_db) as con:
        result = capture_inputs(con, today=DAY)
    assert result["decision_journal"]["state"] == "OPTIONAL_MIGRATION_REQUIRED"


def test_bounded_selection_is_explicit_and_taxonomy_has_unique_korean_labels(temp_db):
    event()
    event(thesis="두 번째 판단")
    result = read(temp_db, limit=1)
    assert result["state"] == "PARTIAL" and result["matched_count"] == 2
    for taxonomy in (journal.INTENTIONS, journal.TIMINGS, journal.GRADES, journal.METRICS):
        assert len(taxonomy.values()) == len(set(taxonomy.values()))


def test_ui_page_load_is_read_only_and_forms_require_confirmation(temp_db, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(journal, "_write_session", lambda: pytest.fail("page load attempted write"))
    before = file_state(temp_db.path)
    app = AppTest.from_string("import streamlit as st\nfrom ui.decision_journal_panel import render_decision_journal_panel\nrender_decision_journal_panel(st)", default_timeout=10)
    app.run()
    assert not app.exception
    assert any(item.label == "이 판단과 기록 방식을 확인했습니다" and not item.value for item in app.checkbox)
    app.button[0].click().run()
    assert app.warning and not app.exception
    assert file_state(temp_db.path) == before


def test_feature_bound_size_failure_is_explicit(temp_db, monkeypatch):
    event()
    monkeypatch.setattr(journal, "MAX_EXPORT_CHARS", 10)
    with pytest.raises(JournalUnavailable):
        read(temp_db)


def test_ui_confirmed_decision_link_and_review_roundtrip(temp_db, monkeypatch):
    from datetime import date
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(database, "kst_today", lambda: date.fromisoformat(DAY))
    t = trade(temp_db)
    app = AppTest.from_string("import streamlit as st\nfrom ui.decision_journal_panel import render_decision_journal_panel\nrender_decision_journal_panel(st)", default_timeout=10)
    app.run()
    def field(collection, label):
        return next(item for item in collection if item.label == label)
    field(app.selectbox, "행동 방향").select("BUY")
    field(app.selectbox, "판단 주제").select("actions")
    field(app.text_input, "티커 (전체 판단이면 비워둠)").set_value("QLD")
    field(app.text_area, "판단 근거 메모").set_value("화면에서 확인한 판단")
    field(app.checkbox, "이 판단과 기록 방식을 확인했습니다").check()
    field(app.button, "판단 저장").click().run()
    assert not app.exception and read(temp_db)["matched_count"] == 1
    event_id = read(temp_db)["events"][0]["event_id"]
    field(app.selectbox, "실제 원장 거래 연결").select(t["id"])
    field(app.checkbox, "실제 거래 연결을 확인했습니다").check()
    field(app.button, "거래 연결").click().run()
    assert not app.exception
    assert get_event(temp_db, event_id)["active_trade_links"][0]["ledger_state"] == "MATCH"
    field(app.selectbox, "과정 평가").select("GOOD")
    field(app.selectbox, "결과 평가").select("BAD")
    field(app.text_area, "과정 근거 메모 (규칙·정보·행동)").set_value("정보·규칙 충족")
    field(app.text_area, "결과 근거 메모 (관찰·운·미실행)").set_value("관찰 결과 손실")
    field(app.checkbox, "과정과 결과를 각각 평가했습니다").check()
    field(app.button, "평가 추가").click().run()
    assert not app.exception and get_event(temp_db, event_id)["latest_review"]["quadrant"] == "GOOD_BAD"


def test_write_limit_prevents_creating_unreadable_child_history(temp_db, monkeypatch):
    event_id = event()
    review(temp_db, event_id)
    monkeypatch.setattr(journal, "MAX_CHILDREN", 1)
    with pytest.raises(JournalUnavailable, match="저장 한도"):
        review(temp_db, event_id)
    assert len(get_event(temp_db, event_id)["review_history"]) == 1


def test_unknown_trade_revision_cannot_be_saved_as_confirmed_zero(temp_db):
    with temp_db.conn() as con:
        con.execute("DELETE FROM trades_revision WHERE id=1")
    with pytest.raises(JournalUnavailable, match="revision"):
        event()
    assert read(temp_db)["matched_count"] == 0
