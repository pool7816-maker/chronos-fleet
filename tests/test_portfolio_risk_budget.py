from analyzers.portfolio_risk_budget import (
    build_risk_budget_snapshot,
    evaluate_policy,
    rule_review_readiness,
)


def test_unset_personal_policy_is_not_guessed():
    out = evaluate_policy(
        {"equity_beta": 1.0, "gross": 1.6},
        {"observation_only": True, "max_equity_beta": None,
         "max_gross_exposure": None, "max_portfolio_mdd_pct": None,
         "max_nasdaq_equivalent_pct": None,
         "min_krw_emergency_months": None, "annual_net_contribution_krw": None,
         "annual_withdrawal_krw": None},
    )
    assert out["state"] == "NEEDS_COMMANDER_INPUT"
    assert all(row["state"] == "UNSET" for row in out["checks"])


def test_defined_policy_reports_breach_but_stays_observation_only():
    out = evaluate_policy(
        {"equity_beta": 1.1, "gross": 1.7, "nasdaq_equivalent_pct": 70},
        {"observation_only": True, "max_equity_beta": 1.0,
         "max_gross_exposure": 1.8, "max_portfolio_mdd_pct": -30,
         "max_nasdaq_equivalent_pct": 65,
         "min_krw_emergency_months": 12, "annual_net_contribution_krw": 1,
         "annual_withdrawal_krw": 0},
    )
    states = {row["policy"]: row["state"] for row in out["checks"]}
    assert states["max_equity_beta"] == "BREACH"
    assert states["max_gross_exposure"] == "WITHIN"
    assert states["max_nasdaq_equivalent_pct"] == "BREACH"
    assert out["observation_only"] is True


def test_risk_budget_exposes_factor_overlap_and_cash_floor():
    out = build_risk_budget_snapshot(
        weights={"QLD": 25.0, "RSSB": 15.0, "KMLM": 10.0},
        cash_pct=0.3,
        asof="2026-07-29",
    )
    assert out["trade_linked"] is False
    assert out["exposure"]["gross"] > 0
    assert out["exposure"]["nasdaq_equivalent_pct"] == 50.0
    assert out["ammo_observation"]["below_floor"] is True
    assert any(row["ticker"] == "QLD" for row in out["contributions"])


def test_strategic_target_uses_current_v2_green_policy_including_cash():
    out = build_risk_budget_snapshot(weights={"QLD": 20.0}, cash_pct=5.0)
    target = out["strategic_target_exposure"]
    assert target["cash_pct"] == 10.0
    assert target["nasdaq_equivalent_pct"] == 69.0  # 2×QLD 29 + QQQM 11
    assert "QQQM" not in target["unknown_tickers"]
    assert out["comparisons"]["cash_pct"] == {
        "current": 5.0,
        "strategic_target": 10.0,
        "difference": -5.0,
    }


def test_nasdaq_equivalent_includes_only_classified_satellite_policy_proxy():
    complete = build_risk_budget_snapshot(
        weights={"QLD": 20.0, "QQQM": 5.0, "NVDA": 2.0},
        satellite_tickers=["NVDA"],
        satellite_nasdaq_beta={"NVDA": 1.0},
    )
    assert complete["exposure"]["nasdaq_equivalent_pct"] == 47.0
    evidence = complete["exposure"]["nasdaq_equivalent_evidence"]
    assert evidence["status"] == "AVAILABLE"
    assert evidence["coefficient_authority"] == "POLICY_PROXY_NOT_EMPIRICAL_BETA"

    incomplete = build_risk_budget_snapshot(
        weights={"QLD": 20.0, "QQQM": 5.0, "NVDA": 2.0},
        satellite_tickers=["NVDA"],
    )
    assert incomplete["exposure"]["nasdaq_equivalent_pct"] == 45.0
    assert incomplete["exposure"]["nasdaq_equivalent_evidence"]["status"] == (
        "INCOMPLETE")
    assert incomplete["exposure"]["nasdaq_equivalent_evidence"][
        "missing_satellite_beta_tickers"] == ["NVDA"]


def test_rule_review_requires_both_time_and_measured_episodes():
    summary = {"available": True, "rules": [
        {"rule_id": "R", "label": "룰", "measured": 5},
    ]}
    early = rule_review_readiness(summary, shadow_observations=89)
    ready = rule_review_readiness(summary, shadow_observations=90)
    assert early["rules"][0]["state"] == "NOT_READY"
    assert ready["rules"][0]["state"] == "REVIEW_READY"
    assert ready["rules"][0]["decision"] is None
