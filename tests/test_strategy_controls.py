from analyzers.strategy_controls import (
    apply_declared_action_overrides,
    build_strategy_controls,
)


def _apply(**overrides):
    args = {
        "action_items": [
            {"action": "BUY", "ticker": "QLD", "reason": "ordinary"},
            {"action": "SELL", "ticker": "수익권자산", "reason": "fund gear"},
        ],
        "priority": 1,
        "qqq_mdd": -0.20,
        "holdings": {"QLD": 30.0, "EDV": 10.0},
        "crisis_scenario": {},
        "golden_signal": {},
        "skew_divergence": {},
        "vix_move_joint": {},
        "macro_light": "yellow",
        "sma20_days": 0,
        "gear_state": "standby",
    }
    args.update(overrides)
    return apply_declared_action_overrides(**args)


def test_type3_removes_buys_until_level3_release():
    items = _apply(crisis_scenario={"type": "Type3_Mixed"})
    assert not any(i["action"] == "BUY" for i in items)
    assert any(i.get("rule_id") == "CRISIS_TYPE3_HOLD" for i in items)

    released = _apply(
        qqq_mdd=-0.31, crisis_scenario={"type": "Type3_Mixed"})
    assert any(i["action"] == "BUY" for i in released)


def test_type2_uses_actually_held_preferred_asset():
    items = _apply(crisis_scenario={"type": "Type2_TechSolo"})
    sell = next(i for i in items if i["action"] == "SELL")
    assert sell["ticker"] == "EDV"
    assert "Type 2" in sell["reason"]


def test_type2_accelerates_main1_only_after_scout_and_sma20_recovery():
    items = _apply(
        crisis_scenario={"type": "Type2_TechSolo"},
        macro_light="green", sma20_days=1, gear_state="scout_qqq",
    )
    main = next(i for i in items if i.get("rule_id") == "GEAR_MAIN1")
    assert main["ticker"] == "QLD"
    assert main["funding_fraction"] == 0.6

    waiting = _apply(
        crisis_scenario={"type": "Type2_TechSolo"},
        macro_light="green", sma20_days=1, gear_state="standby",
    )
    assert not any(i.get("reason", "").startswith("Type 2 TechSolo 가속")
                   for i in waiting)


def test_skew_removes_qld_buy():
    items = _apply(skew_divergence={"active": 1})
    assert not any(i["action"] == "BUY" and i["ticker"] == "QLD" for i in items)
    assert any(i.get("rule_id") == "SKEW_DIVERGENCE" for i in items)


def test_joint_reduces_qld_once_and_yields_to_mdd():
    active = _apply(
        priority=4, crisis_scenario={},
        vix_move_joint={"active": 1, "just_triggered": True, "qld_reduce": 0.5},
    )
    sell = next(i for i in active if i.get("rule_id") == "VIX_MOVE_JOINT")
    assert sell["target_pct"] == 15.0

    persisted = _apply(
        priority=4, crisis_scenario={},
        vix_move_joint={"active": 1, "just_triggered": False, "qld_reduce": 0.5},
    )
    assert not any(i.get("rule_id") == "VIX_MOVE_JOINT" for i in persisted)

    mdd_priority = _apply(
        priority=1,
        vix_move_joint={"active": 1, "just_triggered": True, "qld_reduce": 0.5},
    )
    assert not any(i.get("rule_id") == "VIX_MOVE_JOINT" for i in mdd_priority)


def test_golden_replaces_ordinary_buy_with_half_pool_instruction():
    items = _apply(
        action_items=[
            {"action": "BUY", "ticker": "QQQ", "reason": "scout"},
            {"action": "BUY", "ticker": "QLD", "reason": "ordinary main"},
        ],
        crisis_scenario={"type": "Type1_Systemic"},
        golden_signal={"triggered": 1, "qld_inject": 0.5},
    )
    buys = [i for i in items if i["action"] == "BUY"]
    assert {i["ticker"] for i in buys} == {"QQQ", "QLD"}
    golden = next(i for i in buys if i["ticker"] == "QLD")
    assert golden["rule_id"] == "CRISIS_GOLDEN"
    assert golden["funding_fraction"] == 0.5
    assert golden["funding_pool"] == "SGOV"


def test_controls_type3_and_release_boundary():
    base = {
        "priority": 1,
        "qqq_mdd": -0.20,
        "crisis_scenario": {"type": "Type3_Mixed"},
        "action_items": [],
    }
    blocked = build_strategy_controls(base)
    assert blocked["block_all_risk_buys"] is True
    assert blocked["contribution_park_pct"] == 1.0

    released = build_strategy_controls({**base, "qqq_mdd": -0.30})
    assert released["type3_hold"] is False
