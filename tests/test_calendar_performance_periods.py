from datetime import date
from pathlib import Path
import ast
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from analyzers.performance_periods import (
    common_curve_window, performance_years, resolve_period, slice_date_range,
)
from analyzers.performance import calculate_trade_twr, required_price_tickers


@pytest.mark.parametrize("code,anchor,start", [
    ("RECENT_1Y", date(2024, 2, 29), date(2023, 2, 28)),
    ("RECENT_6M", date(2026, 8, 31), date(2026, 2, 28)),
    ("RECENT_1M", date(2026, 3, 31), date(2026, 2, 28)),
])
def test_calendar_windows_handle_leap_year_and_month_end_without_coverage_clamp(code, anchor, start):
    assert resolve_period(code, anchor=anchor, coverage_start=anchor) == (start, anchor)


def test_calendar_years_roll_forward_and_current_year_ends_at_anchor():
    assert performance_years(date(2024, 5, 1), date(2026, 10, 13)) == [2026, 2025, 2024]
    assert performance_years(date(2024, 5, 1), date(2027, 1, 2))[0] == 2027
    args = dict(anchor=date(2026, 10, 13), coverage_start=date(2024, 5, 1))
    assert resolve_period("YEAR", year=2025, **args) == (date(2025, 1, 1), date(2025, 12, 31))
    assert resolve_period("YEAR", year=2026, **args) == (date(2026, 1, 1), args["anchor"])
    with pytest.raises(ValueError, match="미래 연도"):
        resolve_period("YEAR", year=2027, **args)


def test_custom_range_rejects_reversed_future_and_missing_dates():
    args = dict(anchor=date(2026, 10, 13), coverage_start=date(2024, 1, 1))
    for start, end in [(date(2026, 4, 1), date(2026, 3, 1)),
                       (date(2026, 4, 1), date(2027, 3, 1)), (None, None)]:
        with pytest.raises(ValueError):
            resolve_period("CUSTOM", custom_start=start, custom_end=end, **args)


def test_comparison_has_exact_common_baseline_and_never_drops_missing_target():
    a = pd.Series([100, 110, 120], index=pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-03"]))
    b = pd.Series([200, 210], index=pd.to_datetime(["2026-01-02", "2026-01-03"]))
    common = common_curve_window({"fleet": a, "QQQ": b})
    assert list(common.index) == list(b.index)
    assert common.iloc[0].tolist() == [110, 200]
    assert common_curve_window({"fleet": a, "QQQ": pd.Series(dtype=float)}).empty


def test_period_end_excludes_later_prices_and_unrelated_future_trade_tickers():
    trades = pd.DataFrame([
        {"date": "2025-12-01", "ticker": "AAA", "action": "BUY", "quantity": 1},
        {"date": "2026-02-01", "ticker": "FUTURE", "action": "BUY", "quantity": 10},
    ])
    end = date(2026, 1, 31)
    bounded_trades = trades.loc[pd.to_datetime(trades["date"]).dt.date <= end]
    prices = pd.DataFrame({"AAA": [100, 110, 999]}, index=pd.to_datetime(["2026-01-02", "2026-01-30", "2026-02-02"]))
    start = date(2026, 1, 1)
    assert required_price_tickers(bounded_trades, start) == ["AAA"]
    result = calculate_trade_twr(bounded_trades, slice_date_range(prices, start, end), start)
    assert result["available"]
    assert result["curve"].iloc[-1] == pytest.approx(110)
    assert result["curve"].index.max().date() == date(2026, 1, 30)


def test_real_period_picker_defaults_to_year_and_supports_custom_and_calendar_year():
    app = AppTest.from_string('''
from datetime import date
import streamlit as st
from ui.performance_period_panel import render_performance_period
result = render_performance_period(key="test", coverage_start=date(2026, 5, 8), anchor=date(2026, 10, 13))
st.write(str(result))
''').run()
    assert not app.exception
    assert app.get("button_group")[0].value == "RECENT_1Y"
    assert "2025-10-13" in app.caption[0].value
    assert "2026-05-08" in app.info[0].value
    app.get("button_group")[0].set_value("CUSTOM").run()
    app.date_input[0].set_value(date(2026, 8, 1)).run()
    app.date_input[1].set_value(date(2026, 9, 1)).run()
    assert "2026-08-01 ~ 2026-09-01" in app.caption[0].value
    app.date_input[1].set_value(date(2026, 7, 1)).run()
    assert app.error[0].value == "시작일은 종료일보다 늦을 수 없습니다."
    app.get("button_group")[0].set_value("YEAR").run()
    assert app.selectbox[0].options == ["2026년"]
    assert not app.exception


def test_performance_page_empty_custom_period_does_not_show_zero_return(monkeypatch):
    import analyzers.performance as performance
    import analyzers.shadow_portfolio as shadow
    import analyzers.execution_ledger as execution
    import analyzers.portfolio_risk_budget as budget

    returns = pd.Series([.01, -.02], index=pd.to_datetime(["2026-05-08", "2026-05-11"]), name="fleet")
    monkeypatch.setattr(performance, "load_trade_ledger", lambda: pd.DataFrame())
    monkeypatch.setattr(performance, "load_fleet_returns", lambda **kwargs: returns)
    monkeypatch.setattr(performance, "load_benchmark_returns", lambda ticker: returns.rename(ticker))
    monkeypatch.setattr(shadow, "load_shadow_curves", lambda: pd.DataFrame())
    monkeypatch.setattr(shadow, "compute_rule_pnl_summary", lambda: {"available": False})
    monkeypatch.setattr(execution, "execution_rate_summary", lambda: [])
    monkeypatch.setattr(budget, "rule_review_readiness", lambda *args, **kwargs: {"rules": []})
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "pages/05_performance.py").run()
    assert not app.exception
    assert any("이번 근거 점검을 완료하지 못했습니다" in item.value for item in app.warning)
    app.get("button_group")[1].set_value("CUSTOM").run()
    app.date_input[0].set_value(date(2025, 1, 1)).run()
    app.date_input[1].set_value(date(2025, 12, 31)).run()
    assert not app.exception
    assert any("선택 기간에 가용 성과 자료가 없습니다" in item.value for item in app.info)
    assert all(item.label != "전체 자산" for item in app.metric)


def test_explicit_price_request_uses_selected_end_as_exclusive_provider_end(monkeypatch):
    import yfinance

    path = Path(__file__).resolve().parents[1] / "pages/05_performance.py"
    function = next(node for node in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "_download_prices")
    function.decorator_list = []
    module = ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[]))
    captured = {}
    def fake_download(tickers, **kwargs):
        captured.update(kwargs)
        return pd.DataFrame({"Close": [100]}, index=pd.to_datetime(["2026-06-30"]))
    monkeypatch.setattr(yfinance, "download", fake_download)
    namespace = dict(date=date, datetime=datetime, timedelta=timedelta, timezone=timezone, pd=pd)
    exec(compile(module, str(path), "exec"), namespace)
    prices = namespace["_download_prices"]("2026-04-01", "2026-06-30", ("QQQ",))
    assert captured["start"] == "2026-04-01"
    assert captured["end"] == "2026-07-01"
    assert prices.attrs["requested_end"] == "2026-06-30"
