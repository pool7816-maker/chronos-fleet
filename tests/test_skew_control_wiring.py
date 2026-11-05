"""Synthetic production consumers must receive the already adopted SKEW gate."""
from copy import deepcopy

from config import ADAPTIVE_GROWTH_POLICY
from analyzers.strategy_controls import build_strategy_controls
from analyzers.adaptive_engine import plan_contribution_shadow
from tests.test_adaptive_engine import _values


def regime(**more):
    return {"priority": 4, "qqq_mdd": -.10, "skew_brake": {"active": True},
            "skew_divergence": {"active": False}, "action_items": [], **more}


def test_brake_alone_carries_declared_qld_gate_to_monthly_allocator():
    raw = regime()
    original = deepcopy(raw)
    controls = build_strategy_controls(raw)
    assert raw == original
    assert controls["blocked_buy_tickers"] == ["QLD"]
    assert controls["block_all_risk_buys"] is False
    result = plan_contribution_shadow(
        market_state="Green", market_values_usd=_values(QLD=10_000),
        cash_equiv_value_usd=10_000, contribution_usd=1_000,
        blocked_buy_tickers=controls["blocked_buy_tickers"],
        contribution_park_fraction=controls["contribution_park_pct"])
    assert all(row["ticker"] != "QLD" for row in result["allocations"])
    assert result["strategy_controls"]["forced_cash_usd"] == 500.
    assert not result["orders_enabled"]


def test_brake_gate_tracks_canonical_policy_without_weakening_other_restrictions(monkeypatch):
    policy = ADAPTIVE_GROWTH_POLICY["tactical_overrides"]["skew"]
    monkeypatch.setitem(policy, "block_qld_buys", False)
    assert build_strategy_controls(regime())["blocked_buy_tickers"] == []
    protected = build_strategy_controls(regime(
        cutloss={"status": "cutloss_1"}, whipsaw={"active": True}))
    assert protected["blocked_buy_tickers"] == ["QLD"]
    assert protected["block_all_risk_buys"] and protected["contribution_park_pct"] == 1.
    monkeypatch.setitem(policy, "block_qld_buys", True)
    assert build_strategy_controls(regime())["blocked_buy_tickers"] == ["QLD"]


def test_released_or_not_active_brake_does_not_invent_buy_restriction():
    for brake in ({}, {"active": False}, {"active": False, "override": True}):
        controls = build_strategy_controls(regime(skew_brake=brake))
        assert controls["blocked_buy_tickers"] == [] and controls["contribution_park_pct"] == 0.
