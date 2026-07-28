from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from analyzers.duration_hedge_health import calculate_duration_hedge_health
from backtest_duration_hedge_health import (
    assess_gates,
    build_stress_episodes,
    evaluate_episodes,
)


def _prices(spy_returns, edv_returns, start="2020-01-01"):
    dates = pd.bdate_range(start, periods=len(spy_returns) + 1)
    spy = pd.Series(100 * np.cumprod([1.0, *[1 + x for x in spy_returns]]), index=dates)
    edv = pd.Series(100 * np.cumprod([1.0, *[1 + x for x in edv_returns]]), index=dates)
    return spy, edv


def test_missing_and_insufficient_series_never_get_confident_state():
    assert calculate_duration_hedge_health(None, None)["reason"] == "missing_series"
    spy, edv = _prices([-0.01, 0.01] * 30, [0.01, -0.01] * 30)
    result = calculate_duration_hedge_health(spy, edv)
    assert result["available"] is False
    assert result["state"] == "UNKNOWN"
    assert result["reason"] == "insufficient_pairs"


def test_inner_join_does_not_forward_fill_missing_dates():
    spy_r = [-0.02 if i % 4 == 0 else 0.01 for i in range(140)]
    edv_r = [0.02 if i % 4 == 0 else -0.005 for i in range(140)]
    spy, edv = _prices(spy_r, edv_r)
    edv = edv.drop(edv.index[10:31])
    result = calculate_duration_hedge_health(spy, edv)
    assert result["available"] is True
    assert result["paired_days"] == len(spy.index.intersection(edv.index)) - 1


def test_healthy_requires_all_three_conditions():
    spy_r = [-0.02 if i % 4 == 0 else 0.01 for i in range(140)]
    edv_r = [0.02 if i % 4 == 0 else -0.005 for i in range(140)]
    spy, edv = _prices(spy_r, edv_r)
    result = calculate_duration_hedge_health(spy, edv)
    assert result["state"] == "HEALTHY"
    assert result["corr_63"] <= -0.10
    assert result["downside_beta"] <= -0.10
    assert result["downside_hit_rate"] >= 0.55
    assert result["research_only"] is True


def test_impaired_requires_all_three_conditions():
    spy_r = [-0.02 if i % 4 == 0 else 0.01 for i in range(140)]
    edv_r = [-0.01 if i % 4 == 0 else 0.005 for i in range(140)]
    spy, edv = _prices(spy_r, edv_r)
    result = calculate_duration_hedge_health(spy, edv)
    assert result["state"] == "IMPAIRED"
    assert result["corr_63"] >= 0.10
    assert result["downside_beta"] >= 0
    assert result["downside_hit_rate"] <= 0.45


def test_disagreement_is_mixed_not_majority_vote():
    spy_r = [-0.02 if i % 4 == 0 else 0.01 for i in range(140)]
    # 하방일 절반보다 조금 많이 양수지만 크기가 뒤섞여 beta/corr가 동의하지 않게 함.
    edv_r = [
        (0.001 if (i // 4) % 2 == 0 else -0.03) if i % 4 == 0 else 0.002
        for i in range(140)
    ]
    spy, edv = _prices(spy_r, edv_r)
    result = calculate_duration_hedge_health(spy, edv)
    assert result["available"] is True
    assert result["state"] == "MIXED"


def test_non_finite_and_duplicate_prices_are_safely_normalised():
    spy_r = [-0.02 if i % 4 == 0 else 0.01 for i in range(140)]
    edv_r = [0.02 if i % 4 == 0 else -0.005 for i in range(140)]
    spy, edv = _prices(spy_r, edv_r)
    spy.iloc[5] = np.inf
    edv.iloc[6] = np.nan
    duplicate = pd.Series([spy.iloc[-1]], index=[spy.index[-1]])
    spy = pd.concat([spy, duplicate])
    result = calculate_duration_hedge_health(spy, edv)
    assert result["available"] is True
    assert np.isfinite(result["corr_63"])
    assert np.isfinite(result["downside_beta"])


def test_constant_spy_returns_are_unknown():
    spy, edv = _prices([0.001] * 140, [-0.001, 0.001] * 70)
    result = calculate_duration_hedge_health(spy, edv)
    assert result["available"] is False
    assert result["state"] == "UNKNOWN"
    assert result["reason"] in {"insufficient_downside", "zero_variance"}


def test_episode_uses_only_pre_onset_history_and_requires_rearm():
    rng = np.random.default_rng(7)
    spy_r = rng.normal(0.0005, 0.004, 700)
    edv_r = -0.6 * spy_r + rng.normal(0, 0.002, 700)
    # 두 번의 명확한 급락 사이에 충분한 회복 구간을 둔다.
    spy_r[300:306] = -0.025
    spy_r[306:430] = 0.002
    spy_r[500:506] = -0.025
    spy, edv = _prices(spy_r, edv_r, start="2017-01-01")
    rows = build_stress_episodes(spy, edv)
    assert len(rows) == 2
    assert rows[0]["date"] < rows[1]["date"]
    assert all("state" in row and "edv_fwd_21" in row for row in rows)


def test_spy_peak_before_edv_start_is_retained_for_drawdown_onset():
    dates = pd.bdate_range("2007-01-01", periods=500)
    spy_returns = np.full(499, 0.0002)
    spy_returns[350:356] = -0.025
    spy = pd.Series(
        100 * np.cumprod([1.0, *[1 + x for x in spy_returns]]),
        index=dates,
    )
    # EDV가 늦게 시작해도 SPY 고점 계산은 잘리지 않아야 한다.
    edv_dates = dates[180:]
    edv = pd.Series(np.linspace(100, 110, len(edv_dates)), index=edv_dates)
    rows = build_stress_episodes(spy, edv)
    drawdown = spy / spy.rolling(252).max() - 1
    crossed = (drawdown.shift(1) > -0.10) & (drawdown <= -0.10)
    expected_date = drawdown.index[crossed][0].strftime("%Y-%m-%d")
    assert len(rows) == 1
    assert rows[0]["date"] == expected_date


def test_evaluation_counts_abstention_as_lower_coverage():
    rows = [
        {"state": "HEALTHY", "baseline_state": "HEALTHY",
         "hedge_success": True, "edv_fwd_21": 0.10, "date": "2019-01-01"},
        {"state": "IMPAIRED", "baseline_state": "HEALTHY",
         "hedge_success": False, "edv_fwd_21": -0.05, "date": "2019-02-01"},
        {"state": "MIXED", "baseline_state": "MIXED",
         "hedge_success": False, "edv_fwd_21": 0.00, "date": "2019-03-01"},
    ]
    result = evaluate_episodes(rows)
    assert result["coverage"] == 2 / 3
    assert result["balanced_accuracy"] == 1.0
    assert result["edv_mean_spread"] == pytest.approx(0.15)


def test_gate_assessment_cannot_pass_with_too_few_oos_episodes():
    rows = [
        {"state": "HEALTHY", "baseline_state": "IMPAIRED",
         "hedge_success": True, "edv_fwd_21": 0.10, "date": "2019-01-01"},
        {"state": "IMPAIRED", "baseline_state": "HEALTHY",
         "hedge_success": False, "edv_fwd_21": -0.05, "date": "2020-03-01"},
    ]
    result = assess_gates(rows)
    assert result["gates"]["total_episodes>=8"] is False
    assert result["gates"]["oos_episodes>=3"] is False
    assert result["verdict"] == "INSUFFICIENT"
