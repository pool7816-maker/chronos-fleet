"""Real widget tests with a stub tax reader; no operational writes/API calls."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest


def _app():
    from ui.tax_review_panel import render_tax_review_panel
    render_tax_review_panel()


@pytest.fixture
def reader(monkeypatch):
    calls = []

    def read(year):
        calls.append(year)
        return {"tax_status": "PARTIAL_INTERNAL_ESTIMATE", "known_gain_krw": 1234,
                "affected_tickers": ["TEST"]}

    monkeypatch.setattr("analyzers.regime._calc_realized_gains", read)
    for name in ("get_anthropic_key", "get_gemini_key", "get_openai_key"):
        monkeypatch.setattr("database." + name, lambda: pytest.fail("tax UI must not read API keys"))
    return calls


def test_load_and_year_change_do_not_read_tax(reader):
    app = AppTest.from_function(_app).run()
    assert not app.exception and reader == []
    app.number_input(key="tax_review_year").set_value(2025).run()
    assert not app.exception and reader == []


def test_explicit_button_uses_selected_year_and_preserves_limits(reader):
    app = AppTest.from_function(_app).run()
    app.number_input(key="tax_review_year").set_value(2025).run()
    app.button(key="btn_tax").click().run()
    assert not app.exception and reader == [2025]
    text = "\n".join(m.value for m in app.markdown)
    assert "2025년" in text and "1,234원" in text
    assert "PARTIAL_INTERNAL_ESTIMATE" in text and "TEST" in text
    assert "TLH 후보·절세액 산출 보류" in text and "확정 손익·세액이 아닙니다" in text
    app.run()
    assert reader == [2025]


def test_read_error_is_not_zero_tax(monkeypatch):
    def fail(_year):
        raise RuntimeError("private database details")
    monkeypatch.setattr("analyzers.regime._calc_realized_gains", fail)
    app = AppTest.from_function(_app).run()
    app.button(key="btn_tax").click().run()
    assert not app.exception
    assert "0원이라는 뜻이 아닙니다" in app.error[0].value
    assert "private" not in str(app.error)
    assert not app.markdown


def test_unavailable_estimate_does_not_claim_known_zero(monkeypatch):
    monkeypatch.setattr("analyzers.regime._calc_realized_gains",
                        lambda _: {"tax_status": "UNAVAILABLE", "known_gain_krw": 0})
    app = AppTest.from_function(_app).run()
    app.button(key="btn_tax").click().run()
    text = "\n".join(m.value for m in app.markdown)
    assert "확인 불가" in text and "0원 (계산 가능한 거래만)" not in text


def test_tax_entry_is_not_behind_ai_key_gate():
    root = Path(__file__).resolve().parents[1]
    trades = (root / "pages/04_trades.py").read_text(encoding="utf-8")
    analysis = (root / "pages/07_ai_analysis.py").read_text(encoding="utf-8")
    assert "render_tax_review_panel()" in trades
    assert "get_openai_key" not in trades
    assert analysis.index('render_page_link("pages/04_trades.py"') < analysis.index("ANTHROPIC_API_KEY =")
    assert 'key="btn_tax"' not in analysis
