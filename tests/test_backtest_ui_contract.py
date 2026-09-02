"""백테스트 화면에 검증되지 않은 딥바이 계산이 재노출되지 않게 한다."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]
BACKTEST_PAGE = ROOT / "pages" / "06_backtest.py"


def test_broken_deep_buy_simulator_source_is_removed():
    from config import APP_NAVIGATION

    source = BACKTEST_PAGE.read_text(encoding="utf-8")
    active_files = {
        page["file"]
        for group in APP_NAVIGATION
        for page in group["pages"]
    }

    assert "pages/06_backtest.py" not in active_files
    for forbidden in (
        '"🎯 딥바이 룰 시뮬"',
        'key="bt2_run"',
        "cash_reserve = cash * 0.3",
        "portfolio_values",
        "시뮬레이션 실행",
    ):
        assert forbidden not in source


def test_backtest_page_does_not_render_deep_buy_simulator(
    temp_db,
    monkeypatch,
):
    import yfinance

    monkeypatch.setattr(
        yfinance,
        "download",
        lambda *_args, **_kwargs: pytest.fail("page load must not use network"),
    )

    app = AppTest.from_file(
        str(BACKTEST_PAGE),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    assert [tab.label for tab in app.tabs] == [
        "📊 전략 백테스트",
        "📋 백테스트 결론",
    ]
    assert all(button.label != "▶️ 시뮬레이션 실행" for button in app.button)
