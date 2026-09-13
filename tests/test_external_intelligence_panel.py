from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from external_intelligence import (MAX_REPORT_CHARS, MAX_CONTEXT_CHARS, REPORT_SOURCES,
                                   REPORT_TYPES, source_label, list_reports, read_report)


def _app():
    from ui.external_intelligence_panel import render_external_intelligence_panel
    render_external_intelligence_panel()


def test_long_external_inputs_roundtrip_without_truncation(temp_db):
    from database import save_external_intelligence
    raw, summary, context = "한글 원문\n" * 3000, "요약" * 1500, '{"context":"' + "x" * 800 + '"}'
    assert save_external_intelligence("2026-08-01", "Bloomberg", "daily", raw, summary, 1, context)
    row = read_report(list_reports()["rows"][0]["id"])
    assert row["raw_text"] == raw and row["summary"] == summary
    with temp_db.conn() as con:
        assert con.execute("SELECT regime_snapshot FROM external_intelligence").fetchone()[0] == context


@pytest.mark.parametrize("field,limit", [("raw", MAX_REPORT_CHARS), ("summary", MAX_REPORT_CHARS), ("context", MAX_CONTEXT_CHARS)])
def test_storage_limits_reject_whole_write(temp_db, field, limit):
    from database import save_external_intelligence
    data = {"raw": "원문", "summary": "", "context": ""}
    data[field] = "x" * (limit + 1)
    assert not save_external_intelligence("2026-08-01", "OTHER", "adhoc", data["raw"], data["summary"], 0, data["context"])
    assert list_reports()["total"] == 0


def test_archive_pages_are_ordered_and_full_body_is_selected(temp_db):
    from database import save_external_intelligence
    for i in range(51):
        assert save_external_intelligence("2026-08-01", "OTHER", "adhoc", f"body-{i}", "", 0, "")
    first, second = list_reports(1), list_reports(2)
    assert first["total"] == 51 and first["page_count"] == 2
    assert len(first["rows"]) == 50 and len(second["rows"]) == 1
    assert read_report(first["rows"][0]["id"])["raw_text"] == "body-50"
    assert read_report(second["rows"][0]["id"])["raw_text"] == "body-0"
    assert list_reports(3)["rows"] == []
    assert read_report(999999) is None


def test_oversized_legacy_body_is_not_silently_excerpted(temp_db):
    with temp_db.conn() as con:
        con.execute("INSERT INTO external_intelligence(date,source,report_type,raw_text) VALUES('2026-08-01','OLD','old',?)", ("x" * 2_000_001,))
    with pytest.raises(ValueError, match="size limit"):
        read_report(list_reports()["rows"][0]["id"])


@pytest.fixture
def panel(monkeypatch):
    import ui.external_intelligence_panel as ui
    saved = []
    monkeypatch.setattr(ui, "list_reports", lambda *_: {"total": 0, "page_count": 1, "rows": []})
    monkeypatch.setattr(ui, "save_external_intelligence", lambda *args: saved.append(args) or True)
    for name in ("get_anthropic_key", "get_openai_key", "get_gemini_key"):
        monkeypatch.setattr("database." + name, lambda: pytest.fail("no API keys needed"))
    return ui, saved


def test_panel_saves_only_on_submit_without_ai(panel):
    _, saved = panel
    app = AppTest.from_function(_app).run()
    assert not app.exception and saved == []
    raw = "분석해라 같은 지시도 원문일 뿐\n" * 200
    app.text_area(key="external_raw").input(raw)
    app.selectbox(key="external_source").select("OTHER")
    app.selectbox(key="external_type").select("adhoc")
    app.button(key="external_save").click().run()
    assert not app.exception
    assert len(saved) == 1 and saved[0][1:] == ("OTHER", "adhoc", raw, "", 0, "")
    assert "수행하지 않았습니다" in app.success[0].value
    app.run()
    assert len(saved) == 1


@pytest.mark.parametrize("raw", ["   ", "x" * (MAX_REPORT_CHARS + 1)], ids=["empty", "oversized"])
def test_panel_rejects_empty_or_oversized_without_write(panel, raw):
    _, saved = panel
    app = AppTest.from_function(_app).run()
    app.text_area(key="external_raw").input(raw)
    app.button(key="external_save").click().run()
    assert not app.exception and app.error and saved == []
    assert app.text_area(key="external_raw").value == raw


def test_failed_save_preserves_input_and_does_not_claim_success(panel, monkeypatch):
    ui, _ = panel
    monkeypatch.setattr(ui, "save_external_intelligence", lambda *_: False)
    app = AppTest.from_function(_app).run()
    app.text_area(key="external_raw").input("보존할 원문")
    app.button(key="external_save").click().run()
    assert not app.exception and app.error and not app.success
    assert app.text_area(key="external_raw").value == "보존할 원문"


def test_archive_displays_full_text_and_historical_summary(panel, monkeypatch):
    ui, _ = panel
    monkeypatch.setattr(ui, "list_reports", lambda *_: {"total": 1, "page_count": 1,
        "rows": [{"id": 1, "date": "2026-08-01", "source": "기타", "report_type": "old"}]})
    raw = "긴 본문" * 1000
    monkeypatch.setattr(ui, "read_report", lambda _: {"raw_text": raw, "summary": "과거 요약", "historical_conflict_flag": 1})
    app = AppTest.from_function(_app).run()
    app.button(key="external_archive_read").click().run()
    assert not app.exception
    assert any(t.value == raw for t in app.text)
    assert "현재 판단·검증 결과가 아님" in app.markdown[0].value
    assert app.warning


def test_taxonomy_shared_and_legacy_alias_preserved():
    assert len(REPORT_SOURCES) == len(set(REPORT_SOURCES.values()))
    assert len(REPORT_TYPES) == len(set(REPORT_TYPES.values()))
    assert source_label("기타") == source_label("OTHER")
    assert source_label("old-source") == "old-source"
    root = Path(__file__).resolve().parents[1]
    for relative in ("pages/07_ai_analysis.py", "ui/external_intelligence_panel.py"):
        source = (root / relative).read_text(encoding="utf-8")
        assert "REPORT_SOURCES" in source and "REPORT_TYPES" in source
    analysis = (root / "pages/07_ai_analysis.py").read_text(encoding="utf-8")
    assert "SELECT * FROM external_intelligence" not in analysis
    assert '"📚 외부 자료 보관"' in (root / "pages/08_review_journal.py").read_text(encoding="utf-8")


def test_new_long_source_reaches_existing_advisor_reader(temp_db):
    import json
    from database import save_external_intelligence, get_trade_revision
    from chronos_mcp.records import RecordCatalog
    raw = "원문 연결 검증\n" * 1500
    assert save_external_intelligence("2026-08-01", "OTHER", "adhoc", raw, "", 0, "")
    catalog = RecordCatalog(Path(temp_db.path))
    selection = catalog.query("EXTERNAL_ANALYSIS", expected_revision=get_trade_revision())
    record_id = selection.records[0].metadata["record_id"]
    parts, part = [], 0
    while part is not None:
        result = catalog.read(selection, record_id, part)
        parts.append(result["content"])
        part = result["next_part"]
    assert len(parts) > 1
    stored = json.loads("".join(parts))
    assert stored["raw_text"] == raw and stored["claude_summary"] == ""


def test_storage_readonly_and_invalid_date_do_not_write(temp_db, monkeypatch):
    from database import save_external_intelligence
    assert not save_external_intelligence("9999-12-31", "OTHER", "adhoc", "raw", "", 0, "")
    monkeypatch.setenv("CHRONOS_FORCE_READ_ONLY", "1")
    assert not save_external_intelligence("2026-08-01", "OTHER", "adhoc", "raw", "", 0, "")
    assert list_reports()["total"] == 0
