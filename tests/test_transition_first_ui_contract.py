"""새 전략 전환 화면의 정보 우선순위와 밴드 묶음 계약."""

from pathlib import Path

from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]


def test_strategy_page_shows_current_transition_without_archived_actions():
    source = (ROOT / "pages" / "01_strategy_tactics.py").read_text(encoding="utf-8")

    assert 'st.subheader(f"{production_policy_display_name()} 전환 운용")' in source
    assert "legacy_reference" not in source
    assert "보관된 기존 전략 v5 비교 결과" not in source
    assert 'st.subheader(f"오늘의 실제 운용' not in source
    assert "canonical 계산기와 사용자 승인이 필요합니다" in source


def test_candidate_band_rows_are_rendered_as_separate_cards():
    components = (ROOT / "ui" / "console_components.py").read_text(encoding="utf-8")
    strategy = (ROOT / "pages" / "01_strategy_tactics.py").read_text(encoding="utf-8")
    portfolio = (ROOT / "pages" / "01_portfolio.py").read_text(encoding="utf-8")

    assert "def render_band_card" in components
    assert "with st.container(border=True):" in components
    assert strategy.count("render_band_card(row)") == 2
    assert portfolio.count("render_band_card(row)") == 2


def test_unavailable_current_strategy_stays_selected_until_research_is_opened(monkeypatch):
    import streamlit as st

    def unavailable():
        raise RuntimeError("unavailable strategy snapshot")

    monkeypatch.setattr("analyzers.operations_console.build_operations_snapshot", unavailable)
    monkeypatch.setattr("ui.broker_refresh_panel.watch_broker_publication", lambda *args, **kwargs: None)
    monkeypatch.setattr("ui.broker_current_portfolio_panel.load_current_view", lambda: {"settled_cash_certified": True})
    monkeypatch.setattr("broker_current_portfolio.observed_usd_allocation", lambda view: None)
    monkeypatch.setattr("ui.strategy_calculator_panel.render_strategy_calculator_panel", lambda: st.caption("계산기"))
    monkeypatch.setattr("ui.console_components.render_page_link", lambda page, **kwargs: st.caption(page))
    monkeypatch.setattr(
        "ui.options_market_research_panel.render_options_market_research",
        lambda streamlit: streamlit.caption("옵션시장 관측"),
    )

    app = AppTest.from_file(str(ROOT / "pages" / "01_strategy_tactics.py")).run()
    assert not app.exception
    assert app.radio(key="strategy_view").value == "CURRENT"
    assert "현행 운용 자료를 읽지 못했습니다" in app.error[0].value
    assert "계산기" in [caption.value for caption in app.caption]
    assert "옵션시장 관측" not in [caption.value for caption in app.caption]
    assert not app.selectbox

    app.radio(key="strategy_view").set_value("RESEARCH").run()
    assert not app.exception and not app.error
    assert app.radio(key="strategy_view").value == "RESEARCH"
    assert app.selectbox(key="core_transition_stage").value == 0
    assert any("채권 방어 레짐" in item.label for item in app.expander)
    captions = [caption.value for caption in app.caption]
    assert "pages/03_history.py" in captions
    assert "옵션시장 관측" in captions
    assert "계산기" not in captions


def test_options_research_separates_legacy_put_call_date_and_stale_vix(temp_db, monkeypatch):
    from datetime import datetime

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2026, 11, 20, 11, tzinfo=tz)

    monkeypatch.setattr("ui.options_market_research_panel.datetime", FixedClock)
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO market_indicators(date, keyword, value) VALUES (?, ?, ?)",
            [("2026-11-20", "PC_EQUITY", 0.72), ("2026-11-20", "VIX", 28.44)],
        )
        con.executemany(
            "INSERT INTO indicator_meta(date, keyword, source, source_series, observation_date, "
            "retrieved_at, fetch_status, run_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("2026-11-20", "PC_EQUITY", "cboe", "PC_EQUITY", "2026-11-20",
                 "2026-11-20T10:49:06+09:00", "ok", "synthetic"),
                ("2026-11-20", "VIX", "yahoo", "^VIX", "2026-11-16",
                 "2026-11-20T10:49:06+09:00", "ok", "synthetic"),
            ],
        )

    def view():
        import streamlit as st
        from ui.options_market_research_panel import render_options_market_research

        render_options_market_research(st)

    app = AppTest.from_function(view).run()
    assert not app.exception
    assert [metric.value for metric in app.metric] == ["0.72 배", "28.44 pt"]
    captions = [caption.value for caption in app.caption]
    assert any("관측일: 미확인" in caption and "DB 반영일: 2026-11-20" in caption for caption in captions)
    assert any("관측일: 2026-11-16" in caption and "DB 반영일: 2026-11-20" in caption for caption in captions)
    assert any("원천 관측이 지연되었습니다" in warning.value for warning in app.warning)

