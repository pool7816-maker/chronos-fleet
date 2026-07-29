from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from backtest_asset_roles import _write_snapshot
from analyzers.asset_role_audit import (
    adjusted_returns,
    align_prices,
    avuv_role_audit,
    chronological_split,
    counterfactual_delta,
    gde_role_audit,
    monthly_rebalanced_returns,
    multiple_exposure,
    normalize_price_series,
    performance_metrics,
    qld_role_audit,
    rssb_role_audit,
    rssy_role_audit,
    rolling_annualized_volatility,
    rolling_correlation_summary,
    rolling_max_drawdown_summary,
    series_manifest,
    sgov_role_audit,
    spy_drawdown_episodes,
    trailing_cagr_excess,
    trend_crisis_participation,
    trend_sleeve_audit,
)


def _price_from_returns(returns, start="2000-01-03", name=None):
    dates = pd.bdate_range(start, periods=len(returns) + 1)
    values = 100 * np.cumprod([1.0, *[1.0 + float(x) for x in returns]])
    return pd.Series(values, index=dates, name=name)


def _qld_pair(n=1200, qld_mode="pass"):
    rng = np.random.default_rng(34)
    qqq_returns = rng.normal(0.00045, 0.012, n)
    if qld_mode == "pass":
        qld_returns = 2.0 * qqq_returns - 0.00002
    elif qld_mode == "high_tracking_drag":
        qld_returns = 2.0 * qqq_returns - 0.00010
    elif qld_mode == "fail":
        qld_returns = qqq_returns
    elif qld_mode == "oos_fail":
        cut = int(np.ceil(n * 0.70))
        qld_returns = 2.0 * qqq_returns - 0.00002
        qld_returns[cut:] = qqq_returns[cut:]
    else:
        raise ValueError(qld_mode)
    return (
        _price_from_returns(qld_returns, name="QLD"),
        _price_from_returns(qqq_returns, name="QQQ"),
    )


def test_normalize_deduplicates_and_filters_non_finite_prices():
    dates = ["2026-01-02", "2026-01-02", "bad", "2026-01-05"]
    raw = pd.Series([100.0, 101.0, np.inf, -1.0], index=dates)
    result = normalize_price_series(raw, "X")
    assert list(result.index) == [pd.Timestamp("2026-01-02")]
    assert result.iloc[0] == 101.0


def test_align_prices_uses_inner_join_without_forward_fill():
    a = pd.Series([100, 101, 102], index=pd.bdate_range("2026-01-01", periods=3))
    b = pd.Series([200, 202], index=[a.index[0], a.index[2]])
    frame = align_prices({"A": a, "B": b})
    assert list(frame.index) == [a.index[0], a.index[2]]
    returns = adjusted_returns(frame)
    assert len(returns) == 1
    assert returns.iloc[0]["A"] == pytest.approx(0.02)


def test_manifest_is_deterministic_and_value_sensitive():
    series = pd.Series([100.0, 101.0], index=pd.bdate_range("2026-01-01", periods=2))
    first = series_manifest(series, "X")
    second = series_manifest(series.copy(), "X")
    changed = series.copy()
    changed.iloc[-1] = 102.0
    third = series_manifest(changed, "X")
    assert first == second
    assert first["sha256"] != third["sha256"]


def test_chronological_split_uses_70_30_and_remainder_goes_to_dev():
    frame = pd.DataFrame({"x": range(11)}, index=pd.bdate_range("2026-01-01", periods=11))
    dev, oos = chronological_split(frame)
    assert len(dev) == 8
    assert len(oos) == 3
    assert dev.index.max() < oos.index.min()


def test_performance_and_counterfactual_delta_have_consistent_signs():
    idx = pd.bdate_range("2025-01-01", periods=252)
    base = pd.Series(0.001, index=idx)
    alternative = pd.Series(0.0005, index=idx)
    base.iloc[100] = -0.05
    alternative.iloc[100] = -0.10
    metrics = performance_metrics(base)
    assert metrics["cagr"] > 0
    assert metrics["mdd"] == pytest.approx(-0.05)
    delta = counterfactual_delta(base, alternative)
    assert delta["delta_cagr"] > 0
    assert delta["delta_mdd"] > 0
    assert delta["delta_cvar5"] > 0


def test_monthly_rebalance_matches_target_at_each_new_month():
    dates = pd.bdate_range("2026-01-29", periods=5)
    a = pd.Series([100, 110, 121, 121, 121], index=dates)
    b = pd.Series([100, 100, 100, 110, 121], index=dates)
    result = monthly_rebalanced_returns({"A": a, "B": b}, {"A": 0.5, "B": 0.5})
    assert len(result) == 4
    assert result.iloc[0] == pytest.approx(0.05)
    # 2월 첫 거래일에는 50:50으로 복원된 뒤 A +10%, B 0%.
    feb_first = result.index[result.index.month == 2][0]
    assert result.loc[feb_first] == pytest.approx(0.05)


def test_qld_role_ok_requires_development_and_oos_to_pass():
    qld, qqq = _qld_pair(qld_mode="pass")
    result = qld_role_audit(qld, qqq)
    assert result["evidence_quality"] == "SUFFICIENT"
    assert result["role_fidelity"] == "PASS"
    assert result["final_state"] == "ROLE_OK"
    assert result["strategy_version"] == "daily_2x_nasdaq100_v2"
    assert result["metrics"]["development"]["passed"] is True
    assert result["metrics"]["oos"]["passed"] is True
    assert result["metrics"]["full"]["tracking_residual_is_diagnostic"] is True


def test_qld_role_fail_when_both_development_and_oos_fail():
    qld, qqq = _qld_pair(qld_mode="fail")
    result = qld_role_audit(qld, qqq)
    assert result["role_fidelity"] == "FAIL"
    assert result["final_state"] == "ROLE_FAIL"


def test_unobserved_tracking_drag_is_diagnostic_not_a_failure_gate():
    qld, qqq = _qld_pair(qld_mode="high_tracking_drag")
    result = qld_role_audit(qld, qqq)
    assert result["metrics"]["development"]["tracking_residual_annual"] < -0.02
    assert result["metrics"]["oos"]["tracking_residual_annual"] < -0.02
    assert result["final_state"] == "ROLE_OK"


def test_qld_watch_when_only_oos_fails():
    qld, qqq = _qld_pair(qld_mode="oos_fail")
    result = qld_role_audit(qld, qqq)
    assert result["role_fidelity"] == "WATCH"
    assert result["final_state"] == "WATCH"
    assert any("oos failed" in reason for reason in result["reasons"])


def test_qld_insufficient_never_gets_confident_state():
    qld, qqq = _qld_pair(n=300, qld_mode="pass")
    result = qld_role_audit(qld, qqq)
    assert result["evidence_quality"] == "INSUFFICIENT"
    assert result["final_state"] == "INSUFFICIENT"
    assert result["research_only"] is True


def test_qld_fleet_counterfactual_is_preliminary_for_short_common_history():
    qld, qqq = _qld_pair(n=600, qld_mode="pass")
    sgov = _price_from_returns(np.full(600, 0.0001), name="SGOV")
    fleet = {"QLD": qld, "QQQ": qqq, "SGOV": sgov}
    result = qld_role_audit(
        qld,
        qqq,
        fleet_prices=fleet,
        target_weights={"QLD": 0.2, "SGOV": 0.8},
    )
    assert result["marginal_utility"]["evidence_quality"] == "PRELIMINARY"
    assert result["marginal_utility"]["base_vs_qqq"]["n"] == 600
    assert result["marginal_utility"]["interpretation"] in {
        "RETURN_UP_RISK_WORSE",
        "NO_SINGLE_DIRECTION",
    }


def test_constant_qqq_returns_cannot_pass_fidelity():
    qqq = _price_from_returns(np.zeros(800), name="QQQ")
    qld = _price_from_returns(np.zeros(800), name="QLD")
    result = qld_role_audit(qld, qqq)
    assert result["final_state"] != "ROLE_OK"


def test_multiple_exposure_recovers_known_factor_betas():
    rng = np.random.default_rng(3403)
    idx = pd.bdate_range("2020-01-01", periods=800)
    first = pd.Series(rng.normal(0, 0.01, len(idx)), index=idx)
    second = pd.Series(rng.normal(0, 0.006, len(idx)), index=idx)
    target = 0.8 * first + 1.2 * second + 0.0001
    result = multiple_exposure(target, {"FIRST": first, "SECOND": second})
    assert result["betas"]["FIRST"] == pytest.approx(0.8)
    assert result["betas"]["SECOND"] == pytest.approx(1.2)
    assert result["r_squared"] == pytest.approx(1.0)
    assert result["alpha_annual"] == pytest.approx(0.0252)


def _avuv_inputs(n=1800, mode="pass"):
    rng = np.random.default_rng(3404)
    spy_returns = rng.normal(0.0003, 0.010, n)
    spread = rng.normal(0.00005, 0.006, n)
    iwn_returns = spy_returns + spread
    if mode == "pass":
        avuv_returns = spy_returns + 1.25 * spread + 0.00002
    elif mode == "fail":
        avuv_returns = spy_returns - 0.50 * spread
    elif mode == "oos_watch":
        cut = int(np.ceil(n * 0.70))
        avuv_returns = spy_returns + 1.25 * spread
        avuv_returns[cut:] = spy_returns[cut:] - 0.50 * spread[cut:]
    else:
        raise ValueError(mode)
    return (
        _price_from_returns(avuv_returns, name="AVUV"),
        _price_from_returns(iwn_returns, name="IWN"),
        _price_from_returns(spy_returns, name="SPY"),
    )


def test_avuv_role_ok_requires_positive_incremental_exposure_in_both_segments():
    avuv, iwn, spy = _avuv_inputs(mode="pass")
    result = avuv_role_audit(avuv, iwn, spy)
    assert result["evidence_quality"] == "SUFFICIENT"
    assert result["final_state"] == "ROLE_OK"
    assert result["metrics"]["development"]["small_value_incremental_beta"] > 0
    assert result["metrics"]["oos"]["small_value_incremental_beta"] > 0
    assert result["guardrails"]["crisis_hedge_role_not_tested"] is True


def test_avuv_role_fail_when_incremental_exposure_is_nonpositive_twice():
    avuv, iwn, spy = _avuv_inputs(mode="fail")
    result = avuv_role_audit(avuv, iwn, spy)
    assert result["final_state"] == "ROLE_FAIL"
    assert any("non-positive" in reason for reason in result["reasons"])


def test_avuv_role_watch_when_oos_exposure_sign_changes():
    avuv, iwn, spy = _avuv_inputs(mode="oos_watch")
    result = avuv_role_audit(avuv, iwn, spy)
    assert result["final_state"] == "WATCH"


def test_avuv_short_history_is_insufficient():
    avuv, iwn, spy = _avuv_inputs(n=700)
    result = avuv_role_audit(avuv, iwn, spy)
    assert result["final_state"] == "INSUFFICIENT"


def _stacked_inputs(n=900):
    rng = np.random.default_rng(3405)
    spy = rng.normal(0.0003, 0.010, n)
    vt = 0.85 * spy + rng.normal(0.00005, 0.003, n)
    ief = rng.normal(0.00008, 0.004, n)
    tlt = rng.normal(0.00010, 0.008, n)
    agg = rng.normal(0.00008, 0.004, n)
    gld = rng.normal(0.00015, 0.009, n)
    kmlm = rng.normal(0.00020, 0.006, n)
    cta = rng.normal(0.00020, 0.006, n)
    treasury = 0.5 * ief + 0.5 * tlt
    return {
        "RSSB": _price_from_returns(vt + treasury, name="RSSB"),
        "RSSY": _price_from_returns(spy + 0.4 * kmlm, name="RSSY"),
        "GDE": _price_from_returns(0.9 * spy + 0.9 * gld, name="GDE"),
        "VT": _price_from_returns(vt, name="VT"),
        "IEF": _price_from_returns(ief, name="IEF"),
        "TLT": _price_from_returns(tlt, name="TLT"),
        "SPY": _price_from_returns(spy, name="SPY"),
        "AGG": _price_from_returns(agg, name="AGG"),
        "GLD": _price_from_returns(gld, name="GLD"),
        "KMLM": _price_from_returns(kmlm, name="KMLM"),
        "CTA": _price_from_returns(cta, name="CTA"),
    }


def test_young_stacked_funds_are_pinned_to_preliminary():
    data = _stacked_inputs()
    rssb = rssb_role_audit(data["RSSB"], data["VT"], data["IEF"], data["TLT"])
    rssy = rssy_role_audit(
        data["RSSY"], data["SPY"], data["AGG"], data["KMLM"], data["CTA"]
    )
    gde = gde_role_audit(data["GDE"], data["SPY"], data["GLD"])
    assert {rssb["final_state"], rssy["final_state"], gde["final_state"]} == {
        "PRELIMINARY"
    }
    assert rssb["metrics"]["full"]["equity_beta"] == pytest.approx(1.0)
    assert rssb["metrics"]["full"]["treasury_beta"] == pytest.approx(1.0)
    assert gde["metrics"]["full"]["equity_beta"] == pytest.approx(0.9)
    assert gde["metrics"]["full"]["gold_beta"] == pytest.approx(0.9)
    assert all(
        result["guardrails"]["final_verdict_prohibited"]
        for result in (rssb, rssy, gde)
    )


def _trend_inputs(n=1200, mode="redundant"):
    rng = np.random.default_rng(3402)
    spy_returns = rng.normal(0.00035, 0.011, n)
    agg_returns = rng.normal(0.00012, 0.004, n)
    tlt_returns = rng.normal(0.00010, 0.008, n)
    trend_returns = rng.normal(0.00035, 0.006, n)
    if mode == "redundant":
        cta_returns = trend_returns.copy()
    elif mode == "complementary":
        cta_returns = -trend_returns + 0.0006
    elif mode == "oos_complementary":
        cut = int(np.ceil(n * 0.70))
        cta_returns = trend_returns.copy()
        cta_returns[cut:] = -trend_returns[cut:] + 0.0006
    else:
        raise ValueError(mode)
    return {
        "KMLM": _price_from_returns(trend_returns, name="KMLM"),
        "CTA": _price_from_returns(cta_returns, name="CTA"),
        "SPY": _price_from_returns(spy_returns, name="SPY"),
        "AGG": _price_from_returns(agg_returns, name="AGG"),
        "TLT": _price_from_returns(tlt_returns, name="TLT"),
        "BIL": _price_from_returns(np.full(n, 0.00005), name="BIL"),
        "SGOV": _price_from_returns(np.full(n, 0.00005), name="SGOV"),
    }


def test_rolling_correlation_requires_full_window():
    idx = pd.bdate_range("2026-01-01", periods=300)
    left = pd.Series(np.arange(300, dtype=float), index=idx)
    right = left * 2.0
    enough = rolling_correlation_summary(left, right)
    short = rolling_correlation_summary(left.iloc[:200], right.iloc[:200])
    assert enough["windows"] == 49
    assert enough["median"] == pytest.approx(1.0)
    assert short["median"] is None


def test_trailing_cagr_excess_never_extrapolates_short_history():
    idx = pd.bdate_range("2020-01-01", periods=800)
    asset = pd.Series(0.0004, index=idx)
    cash = pd.Series(0.0001, index=idx)
    enough = trailing_cagr_excess(asset, cash)
    short = trailing_cagr_excess(asset.iloc[:500], cash.iloc[:500])
    assert enough["n"] == 800
    assert enough["excess_cagr"] > 0
    assert short["evidence_quality"] == "INSUFFICIENT"
    assert short["excess_cagr"] is None


def test_drawdown_episodes_are_independent_peak_to_trough_cycles():
    idx = pd.bdate_range("2025-01-01", periods=9)
    spy = pd.Series(
        [100, 105, 90, 95, 106, 107, 95, 90, 108],
        index=idx,
    )
    episodes = spy_drawdown_episodes(spy)
    assert len(episodes) == 2
    assert episodes[0]["start"] == idx[1]
    assert episodes[0]["trough_date"] == idx[2]
    assert episodes[1]["start"] == idx[5]
    assert episodes[1]["trough_date"] == idx[7]

    late_asset = pd.Series([100, 110, 120, 130], index=idx[5:9])
    crisis = trend_crisis_participation(late_asset, episodes)
    assert crisis["episodes_measured"] == 1
    assert crisis["episodes_excluded"] == 1
    assert crisis["state"] == "INSUFFICIENT"


def test_trend_pair_is_redundant_only_when_both_oos_segments_pass():
    data = _trend_inputs(mode="redundant")
    result = trend_sleeve_audit(
        data["KMLM"], data["CTA"], data["SPY"], data["AGG"],
        data["TLT"], data["BIL"],
    )
    redundancy = result["redundancy"]
    assert redundancy["evidence_quality"] == "SUFFICIENT"
    assert redundancy["metrics"]["development"]["redundant"] is True
    assert redundancy["metrics"]["oos"]["redundant"] is True
    assert redundancy["redundant"] is True
    assert redundancy["state"] == "REDUNDANT"


def test_trend_pair_complementarity_blocks_redundancy():
    data = _trend_inputs(mode="complementary")
    result = trend_sleeve_audit(
        data["KMLM"], data["CTA"], data["SPY"], data["AGG"],
        data["TLT"], data["BIL"],
    )
    redundancy = result["redundancy"]
    assert redundancy["redundant"] is False
    assert redundancy["state"] == "NOT_REDUNDANT"
    assert (
        redundancy["metrics"]["full"]["checks"]["corr_median>=0.70"]
        is False
    )


def test_trend_pair_requires_oos_redundancy_not_only_development():
    data = _trend_inputs(mode="oos_complementary")
    result = trend_sleeve_audit(
        data["KMLM"], data["CTA"], data["SPY"], data["AGG"],
        data["TLT"], data["BIL"],
    )
    redundancy = result["redundancy"]
    assert redundancy["metrics"]["development"]["redundant"] is True
    assert redundancy["metrics"]["oos"]["redundant"] is False
    assert redundancy["redundant"] is False


def test_trend_pair_short_common_history_defers_redundancy():
    data = _trend_inputs(n=500)
    result = trend_sleeve_audit(
        data["KMLM"], data["CTA"], data["SPY"], data["AGG"],
        data["TLT"], data["BIL"],
    )
    assert result["redundancy"]["evidence_quality"] == "INSUFFICIENT"
    assert result["redundancy"]["redundant"] is None


def test_trend_fleet_counterfactual_keeps_short_history_preliminary():
    data = _trend_inputs(n=600, mode="complementary")
    result = trend_sleeve_audit(
        data["KMLM"], data["CTA"], data["SPY"], data["AGG"],
        data["TLT"], data["BIL"],
        fleet_prices={
            "KMLM": data["KMLM"],
            "CTA": data["CTA"],
            "SGOV": data["SGOV"],
        },
        target_weights={"KMLM": 0.10, "CTA": 0.10, "SGOV": 0.80},
    )
    counterfactual = result["fleet_counterfactual"]
    assert counterfactual["evidence_quality"] == "PRELIMINARY"
    assert set(counterfactual["comparisons"]) == {
        "KMLM_20", "CTA_20", "SGOV_20",
    }


def _sgov_pair(n=1200, mode="pass"):
    bil_returns = np.full(n, 0.00010)
    if mode == "pass":
        sgov_returns = bil_returns + np.resize([0.00001, -0.00001], n)
    elif mode == "fail":
        sgov_returns = np.full(n, -0.001)
    elif mode == "oos_fail":
        cut = int(np.ceil(n * 0.70))
        sgov_returns = bil_returns.copy()
        sgov_returns[cut:] = -0.001
    else:
        raise ValueError(mode)
    return (
        _price_from_returns(sgov_returns, name="SGOV"),
        _price_from_returns(bil_returns, name="BIL"),
    )


def test_rolling_cash_stability_metrics_require_complete_windows():
    idx = pd.bdate_range("2026-01-01", periods=70)
    returns = pd.Series(np.full(70, 0.0001), index=idx)
    volatility = rolling_annualized_volatility(returns)
    drawdown = rolling_max_drawdown_summary(returns)
    assert volatility["windows"] == 50
    assert volatility["p95"] == pytest.approx(0.0)
    assert drawdown["windows"] == 8
    assert drawdown["worst"] == pytest.approx(0.0)
    assert rolling_max_drawdown_summary(returns.iloc[:50])["worst"] is None


def test_rolling_max_drawdown_uses_each_window_internal_peak():
    idx = pd.bdate_range("2026-01-01", periods=4)
    returns = pd.Series([0.01, -0.02, 0.01, 0.01], index=idx)
    result = rolling_max_drawdown_summary(returns, window=3)
    assert result["windows"] == 2
    assert result["worst"] == pytest.approx(-0.02)


def test_drawdown_includes_loss_on_first_day_of_measurement_window():
    idx = pd.bdate_range("2026-01-01", periods=3)
    returns = pd.Series([-0.02, 0.01, 0.01], index=idx)
    rolling = rolling_max_drawdown_summary(returns, window=3)
    performance = performance_metrics(returns)
    assert rolling["worst"] == pytest.approx(-0.02)
    assert performance["mdd"] == pytest.approx(-0.02)


def test_sgov_role_ok_requires_development_and_oos_to_pass():
    sgov, bil = _sgov_pair(mode="pass")
    result = sgov_role_audit(sgov, bil)
    assert result["evidence_quality"] == "SUFFICIENT"
    assert result["role_fidelity"] == "PASS"
    assert result["final_state"] == "ROLE_OK"
    assert result["metrics"]["development"]["passed"] is True
    assert result["metrics"]["oos"]["passed"] is True


def test_sgov_role_fail_when_both_segments_fail():
    sgov, bil = _sgov_pair(mode="fail")
    result = sgov_role_audit(sgov, bil)
    assert result["role_fidelity"] == "FAIL"
    assert result["final_state"] == "ROLE_FAIL"


def test_sgov_watch_when_only_oos_fails():
    sgov, bil = _sgov_pair(mode="oos_fail")
    result = sgov_role_audit(sgov, bil)
    assert result["metrics"]["development"]["passed"] is True
    assert result["metrics"]["oos"]["passed"] is False
    assert result["final_state"] == "WATCH"
    assert any("oos failed" in reason for reason in result["reasons"])


def test_sgov_short_history_never_gets_confident_state():
    sgov, bil = _sgov_pair(n=300, mode="pass")
    result = sgov_role_audit(sgov, bil)
    assert result["evidence_quality"] == "INSUFFICIENT"
    assert result["final_state"] == "INSUFFICIENT"


def test_research_snapshot_preserves_inputs_and_result(tmp_path):
    idx = pd.bdate_range("2026-01-01", periods=3)
    prices = {
        "SGOV": pd.Series([100.0, 100.1, 100.2], index=idx),
        "BIL": pd.Series([90.0, 90.1, 90.2], index=idx),
    }
    paths = _write_snapshot(
        tmp_path,
        "SGOV",
        prices,
        {"asof": "2026-01-05", "final_state": "ROLE_OK"},
    )
    assert paths["prices"].exists()
    assert paths["result"].exists()
    package = json.loads(paths["result"].read_text(encoding="utf-8"))
    assert package["auto_adjust"] is True
    assert package["manifests"]["SGOV"]["rows"] == 3
    assert package["result"]["final_state"] == "ROLE_OK"
