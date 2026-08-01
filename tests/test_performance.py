# ══════════════════════════════════════════════════════════════════════
# tests/test_performance.py — Phase 15-⑤
# 함대 수익률 합성 정확성 + 티커교체/scope/비거래일 처리 (외부 API 무관).
# ══════════════════════════════════════════════════════════════════════

import pandas as pd
from analyzers import performance as perf


def test_weighted_synthesis_basic(temp_db):
    """Σ(weight×ret) 정규화 합성: 60%·+2% + 40%·-1% = +0.8%."""
    temp_db.add_daily_state("2026-05-08", [
        {"ticker": "QLD",  "weight_pct": 60, "daily_ret_pct": 2.0},
        {"ticker": "EDV",  "weight_pct": 40, "daily_ret_pct": -1.0},
    ])
    # 비거래일 제거 회피용으로 둘째 날도 비-0 추가
    temp_db.add_daily_state("2026-05-12", [
        {"ticker": "QLD",  "weight_pct": 60, "daily_ret_pct": 1.0},
        {"ticker": "EDV",  "weight_pct": 40, "daily_ret_pct": 1.0},
    ])
    s = perf.load_fleet_returns(scope="all", normalize=True)
    assert abs(s.loc["2026-05-08"] - 0.008) < 1e-9, s.to_dict()
    assert abs(s.loc["2026-05-12"] - 0.010) < 1e-9


def test_ticker_change_does_not_break(temp_db):
    """1일차 QLD/EDV → 2일차 SPXL/AGG 로 종목 전면 교체돼도 합성 정상."""
    temp_db.add_daily_state("2026-05-08", [
        {"ticker": "QLD", "weight_pct": 50, "daily_ret_pct": 2.0},
        {"ticker": "EDV", "weight_pct": 50, "daily_ret_pct": 0.0},
    ])
    temp_db.add_daily_state("2026-05-12", [
        {"ticker": "SPXL", "weight_pct": 50, "daily_ret_pct": 4.0},
        {"ticker": "AGG",  "weight_pct": 50, "daily_ret_pct": 2.0},
    ])
    s = perf.load_fleet_returns(scope="all")
    # 1일차: (50*2 + 50*0)/100 = 1.0% / 2일차: (50*4+50*2)/100 = 3.0%
    assert abs(s.loc["2026-05-08"] - 0.01) < 1e-9
    assert abs(s.loc["2026-05-12"] - 0.03) < 1e-9
    assert len(s) == 2


def test_scope_core_vs_satellite(temp_db):
    """core/satellite 플래그 분리."""
    temp_db.add_daily_state("2026-05-08", [
        {"ticker": "QLD",  "weight_pct": 80, "daily_ret_pct": 1.0, "is_satellite": 0},
        {"ticker": "NVDA", "weight_pct": 20, "daily_ret_pct": 10.0, "is_satellite": 1},
    ])
    core = perf.load_fleet_returns(scope="core")
    sat = perf.load_fleet_returns(scope="satellite")
    # core: 80*1/80 = 1.0% (정규화) / sat: 20*10/20 = 10.0%
    assert abs(core.loc["2026-05-08"] - 0.01) < 1e-9
    assert abs(sat.loc["2026-05-08"] - 0.10) < 1e-9


def test_non_trading_day_removed(temp_db):
    """전 자산 ret=0 (주말) → 시계열에서 제거."""
    temp_db.add_daily_state("2026-05-08", [
        {"ticker": "QLD", "weight_pct": 100, "daily_ret_pct": 1.5},
    ])
    temp_db.add_daily_state("2026-05-10", [   # 주말: 0
        {"ticker": "QLD", "weight_pct": 100, "daily_ret_pct": 0.0},
    ])
    s = perf.load_fleet_returns(scope="all")
    assert "2026-05-08" in s.index.strftime("%Y-%m-%d")
    assert "2026-05-10" not in s.index.strftime("%Y-%m-%d")
    assert len(s) == 1


def test_normalize_handles_cash_drag(temp_db):
    """Σweight=70 (현금 30 미배치) → 정규화 시 배치분만으로 수익률."""
    temp_db.add_daily_state("2026-05-08", [
        {"ticker": "QLD", "weight_pct": 70, "daily_ret_pct": 2.0},
        # SGOV 30%는 daily_ret 없음(미적재) → weight 합 70
    ])
    norm = perf.load_fleet_returns(scope="all", normalize=True)
    raw = perf.load_fleet_returns(scope="all", normalize=False)
    assert abs(norm.loc["2026-05-08"] - 0.02) < 1e-9     # 70*2/70 = 2%
    assert abs(raw.loc["2026-05-08"] - 0.014) < 1e-9     # 70*2/100 = 1.4%


def test_empty_db_returns_empty(temp_db):
    assert perf.load_fleet_returns(scope="all").empty


def test_benchmark_returns(temp_db):
    """portfolio_etf 종가 → 일별 수익률."""
    temp_db.add_etf_prices("SPY", [100.0, 110.0, 99.0])  # +10%, -10%
    b = perf.load_benchmark_returns("SPY")
    assert len(b) == 2
    assert abs(b.iloc[0] - 0.10) < 1e-9
    assert abs(b.iloc[1] - (-0.10)) < 1e-9


def test_align_intersection(temp_db):
    fleet = pd.Series([0.01, 0.02], index=pd.to_datetime(["2026-05-08", "2026-05-09"]), name="fleet")
    bench = pd.Series([0.005], index=pd.to_datetime(["2026-05-08"]), name="SPY")
    df = perf.align(fleet, bench)
    assert list(df.columns) == ["fleet", "SPY"]
    assert len(df) == 1   # 교집합 = 05-08만


def test_cumulative_and_enough():
    r = pd.Series([0.1, -0.1], index=pd.to_datetime(["2026-05-08", "2026-05-09"]))
    cum = perf.cumulative(r, base=100)
    assert abs(cum.iloc[0] - 110.0) < 1e-9
    assert abs(cum.iloc[1] - 99.0) < 1e-9
    ok, _ = perf.enough(130, 126)
    assert ok
    no, msg = perf.enough(25, 126)
    assert not no and "부족" in msg


def test_period_options_only_enable_materially_distinct_windows():
    assert perf.available_periods(59) == ["전체"]
    assert perf.available_periods(64) == ["전체", "3개월"]
    assert perf.available_periods(127) == ["전체", "6개월", "3개월"]
    assert perf.available_periods(253) == ["전체", "1년", "6개월", "3개월"]


def test_slice_period_uses_trading_day_window():
    df = pd.DataFrame(
        {"fleet": range(300)},
        index=pd.bdate_range("2025-01-01", periods=300),
    )
    assert len(perf.slice_period(df, "전체")) == 300
    assert len(perf.slice_period(df, "1년")) == 252
    assert len(perf.slice_period(df, "6개월")) == 126
    assert len(perf.slice_period(df, "3개월")) == 63


def _trade_frame(rows):
    return pd.DataFrame(rows, columns=[
        "trade_id", "date", "ticker", "action", "quantity",
    ])


def test_trade_twr_maps_holiday_trade_to_next_market_day_without_lookahead_fill():
    trades = _trade_frame([
        (1, "2025-11-01", "AAA", "BUY", 1.0),  # 토요일 → 11/03
        (2, "2025-11-04", "BBB", "BUY", 1.0),
    ])
    prices = pd.DataFrame(
        {"AAA": [100.0, 110.0, 110.0], "BBB": [200.0, 200.0, 220.0]},
        index=pd.to_datetime(["2025-11-03", "2025-11-04", "2025-11-05"]),
    )
    result = perf.calculate_trade_twr(trades, prices, "2025-11-01")
    assert result["available"] is True
    assert result["mapped_trade_count"] == 2
    assert result["usable_return_days"] == 2
    assert result["incomplete_price_days"] == 0
    assert result["curve"].loc["2025-11-03"] == 100.0
    assert abs(result["curve"].loc["2025-11-04"] - 110.0) < 1e-9
    assert abs(result["curve"].loc["2025-11-05"] - (110.0 * 330.0 / 310.0)) < 1e-9


def test_trade_twr_fails_closed_when_required_ticker_price_is_missing():
    trades = _trade_frame([(1, "2025-11-01", "MISSING", "BUY", 1.0)])
    prices = pd.DataFrame(
        {"SPY": [100.0, 101.0]},
        index=pd.to_datetime(["2025-11-03", "2025-11-04"]),
    )
    result = perf.calculate_trade_twr(trades, prices, "2025-11-01")
    assert result["available"] is False
    assert result["reason"] == "missing_prices"
    assert result["missing_tickers"] == ["MISSING"]


def test_trade_twr_reports_active_days_skipped_for_incomplete_prices():
    trades = _trade_frame([(1, "2025-11-01", "AAA", "BUY", 1.0)])
    prices = pd.DataFrame(
        {"AAA": [float("nan"), 100.0, 110.0]},
        index=pd.to_datetime(["2025-11-03", "2025-11-04", "2025-11-05"]),
    )
    result = perf.calculate_trade_twr(trades, prices, "2025-11-01")
    assert result["available"] is True
    assert result["usable_return_days"] == 1
    assert result["incomplete_price_days"] == 1


def test_initial_holdings_and_required_tickers_respect_selected_start():
    trades = _trade_frame([
        (1, "2025-10-01", "AAA", "BUY", 10.0),
        (2, "2025-10-15", "AAA", "SELL", 4.0),
        (3, "2025-11-10", "BBB", "BUY", 2.0),
    ])
    assert perf.initial_holdings(trades, "2025-11-01") == {"AAA": 6.0}
    assert perf.required_price_tickers(trades, "2025-11-01") == ["AAA", "BBB"]


def test_weighted_benchmark_curve_combines_declared_weights():
    prices = pd.DataFrame(
        {"AAA": [100.0, 110.0], "BBB": [100.0, 90.0]},
        index=pd.to_datetime(["2025-11-03", "2025-11-04"]),
    )
    curve = perf.weighted_benchmark_curve(
        prices,
        {"name": "MIX", "tickers": {"AAA": 0.75, "BBB": 0.25}},
        "2025-11-01",
    )
    assert curve.iloc[0] == 100.0
    assert abs(curve.iloc[1] - 105.0) < 1e-9
