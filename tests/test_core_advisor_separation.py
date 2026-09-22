"""Phase 106: the core UI records/calculates; only the separate client consults AI."""
import ast
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from config import PAGES


ROOT = Path(__file__).resolve().parents[1]
RETIRED = ("pages/07_ai_analysis.py", "pages/09_ask.py")


def test_retired_pages_are_absent_and_no_active_link_or_provider_remains():
    assert len(PAGES) == 9
    for relative in RETIRED:
        assert not (ROOT / relative).exists()
    sources = [ROOT / "app.py", *(ROOT / p["file"] for p in PAGES),
               *(ROOT / "ui").glob("*.py")]
    for path in sources:
        source = path.read_text(encoding="utf-8")
        assert not any(relative in source for relative in RETIRED), path
        tree = ast.parse(source)
        imports = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        imports += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        assert not any(m == "ai_models" or m.startswith("advisor.providers") for m in imports), path
        assert "requests.post(" not in source, path


@pytest.fixture
def no_ai_or_network(monkeypatch):
    calls = []
    def forbidden(*args, **kwargs):
        calls.append("forbidden")
        raise AssertionError("core UI must not access AI keys or network")
    for name in ("get_anthropic_key", "get_openai_key", "get_gemini_key"):
        monkeypatch.setattr("database." + name, forbidden)
    monkeypatch.setattr("requests.sessions.Session.request", forbidden)
    monkeypatch.setattr("socket.create_connection", forbidden)
    monkeypatch.setattr("subprocess.Popen", forbidden)
    monkeypatch.setattr("analyzers.market_review_reader.is_available", lambda: False)
    st.cache_data.clear()
    st.cache_resource.clear()
    yield calls
    st.cache_data.clear()
    st.cache_resource.clear()
    assert calls == []


@pytest.mark.parametrize("page", [p["file"] for p in PAGES])
def test_all_active_pages_load_readonly_without_ai(temp_db, monkeypatch, no_ai_or_network, page):
    monkeypatch.setenv("CHRONOS_FORCE_READ_ONLY", "1")
    app = AppTest.from_file(str(ROOT / page), default_timeout=30).run()
    assert not app.exception, [(e.message, e.stack_trace) for e in app.exception]
    app.run()
    assert not app.exception


@pytest.mark.parametrize("kind,key,label", [
    ("monthly", "2026-08", "월간"),
    ("quarterly", "2026-Q2", "분기"),
    ("yearly", "2025", "연간"),
])
def test_journal_preserves_saved_review_and_explicit_note_edit(
        temp_db, monkeypatch, no_ai_or_network, kind, key, label):
    import database as db
    assert db.save_period_document(kind, key, {
        "summary": "SAVED_SYSTEM_REVIEW", "commander_note": "SAVED_NOTE",
        "start_date": "2025-01-01", "end_date": "2026-08-31",
    }, touch_commander_note=True)
    for name in ("find_monthly_review", "find_quarterly_review"):
        monkeypatch.setattr("analyzers.market_review_reader." + name, lambda *_: None)
    generated = []
    def regenerate(*args):
        generated.append(args)
        return db.save_period_document(kind, key, {
            "summary": "REGENERATED_SYSTEM_REVIEW",
            "start_date": "2025-01-01", "end_date": "2026-08-31",
        })
    monkeypatch.setattr("analyzers.snapshot_engine.build_" + kind + "_document", regenerate)
    app = AppTest.from_file(str(ROOT / "pages/08_review_journal.py")).run()
    app.radio(key="rs_unit").set_value(label).run()
    assert not app.exception and generated == []
    assert any(m.value == "SAVED_SYSTEM_REVIEW" for m in app.markdown)
    assert app.text_area(key="rs_note_" + key).value == "SAVED_NOTE"
    assert not any("AI" in str(w.label) for w in [*app.button, *app.selectbox])
    app.text_area(key="rs_note_" + key).input("UPDATED_NOTE").run()
    assert db.load_period_document(kind, key)["commander_note"] == "SAVED_NOTE"
    app.button(key="rs_save_" + key).click().run()
    assert not app.exception
    assert db.load_period_document(kind, key)["commander_note"] == "UPDATED_NOTE"
    app.button(key="rs_regen_" + key).click().run()
    assert not app.exception and len(generated) == 1
    assert db.load_period_document(kind, key)["commander_note"] == "UPDATED_NOTE"


def test_core_health_requires_fred_not_ai_keys(temp_db, monkeypatch, no_ai_or_network, capsys):
    import health_check as health
    monkeypatch.setattr(health, "_counts", {"OK": 0, "WARN": 0, "FAIL": 0})
    monkeypatch.setattr("database.get_fred_key", lambda: "synthetic-not-a-key")
    health.check_secrets(str(temp_db.path))
    output = capsys.readouterr().out
    assert "FRED_API_KEY 존재" in output
    assert "AI API 키 점검은 본체 운영 대상 아님" in output
    assert health._counts["FAIL"] == 0
    monkeypatch.setattr("database.get_fred_key", lambda: "")
    health.check_secrets(str(temp_db.path))
    assert health._counts["FAIL"] == 1
