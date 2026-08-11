from datetime import date, timedelta

import pytest

from analyzers.user_constraints import (
    constraint_readiness,
    default_user_constraints,
    normalize_user_constraints,
)
from database import (
    load_latest_user_investment_constraints,
    save_user_investment_constraints,
)


def _complete_risk() -> dict:
    return {
        "max_equity_beta": 1.25,
        "max_gross_exposure": 1.9,
        "max_portfolio_mdd_pct": -30.0,
        "max_nasdaq_equivalent_pct": 65.0,
        "min_krw_emergency_months": 12.0,
        "annual_net_contribution_krw": 12_000_000.0,
        "annual_withdrawal_krw": 0.0,
    }


def _costs() -> dict:
    return {
        "costs_configured": True,
        "commission_bps": 7.0,
        "minimum_commission_usd": 0.1,
        "fx_spread_bps": 15.0,
    }


def _semantic_modes() -> dict:
    return {
        "max_equity_beta": "OBSERVATION_ONLY",
        "max_gross_exposure": "OBSERVATION_ONLY",
        "max_portfolio_mdd_pct": "TACTICAL_LADDER",
        "max_nasdaq_equivalent_pct": "OBSERVATION_ONLY",
        "min_krw_emergency_months": "EXTERNAL_RESERVE",
        "annual_net_contribution_krw": "FLEXIBLE",
        "annual_withdrawal_krw": "NONE_PLANNED",
    }


def test_defaults_are_explicitly_unconfirmed_and_incomplete():
    out = constraint_readiness(default_user_constraints())
    assert out["costs_configured"] is False
    assert out["risk_policy_defined"] is False
    assert out["ready_for_m1_review"] is False
    assert out["automatic_phase_advance"] is False


def test_constraint_validation_rejects_impossible_mdd():
    with pytest.raises(ValueError, match="max_portfolio_mdd_pct"):
        normalize_user_constraints({
            "execution_costs": _costs(),
            "risk_policy": {**_complete_risk(), "max_portfolio_mdd_pct": 30},
        })


def test_constraints_save_and_load_as_one_nullable_bundle(temp_db):
    as_of = date.today().isoformat()
    risk = _complete_risk()
    risk["annual_withdrawal_krw"] = None
    saved = save_user_investment_constraints(
        as_of, execution_costs=_costs(), risk_policy=risk, memo="브로커·개인 한도 확인")
    loaded = load_latest_user_investment_constraints()

    assert saved["row_count"] == 18
    assert loaded["found"] is True
    assert loaded["as_of_date"] == as_of
    assert loaded["execution_costs"]["commission_bps"] == 7.0
    assert loaded["risk_policy"]["annual_withdrawal_krw"] is None
    assert loaded["memo"] == "브로커·개인 한도 확인"


def test_semantic_modes_can_complete_policy_without_invented_numbers(temp_db):
    as_of = date.today().isoformat()
    modes = _semantic_modes()
    risk = {key: None for key in _complete_risk()}
    risk["min_krw_emergency_months"] = 0.0
    risk["annual_withdrawal_krw"] = 0.0
    saved = save_user_investment_constraints(
        as_of, execution_costs=_costs(), risk_policy=risk,
        risk_modes=modes, memo="계좌 외 비상자금·유동 적립·MDD 사다리")
    loaded = load_latest_user_investment_constraints()
    ready = constraint_readiness(loaded)

    assert saved["risk_modes"]["max_portfolio_mdd_pct"] == "TACTICAL_LADDER"
    assert loaded["risk_modes"] == modes
    assert ready["risk_policy_defined"] is True
    assert ready["ready_for_m1_review"] is True


def test_future_constraint_bundle_is_rejected_without_rows(temp_db):
    future = (date.today() + timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="future"):
        save_user_investment_constraints(
            future, execution_costs=_costs(), risk_policy=_complete_risk())
    assert temp_db.count("manual_indicators") == 0
