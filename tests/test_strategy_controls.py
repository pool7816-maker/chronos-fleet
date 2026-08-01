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
        "cutloss": {"status": "ok"},
        "macro_light": "yellow",
        "sma20_days": 0,
        "gear_state": "standby",
        "hourglass": {},
        "whipsaw": {},
        "annex_tier": "Green",
    }
    args.update(overrides)
    return apply_declared_action_overrides(**args)


def test_type3_removes_buys_until_level3_release():
    items = _apply(crisis_scenario={"type": "Type3_Mixed"})
    assert not any(item["action"] == "BUY" for item in items)
    assert any(item.get("rule_id") == "CRISIS_TYPE3_HOLD" for item in items)

    released = _apply(
        qqq_mdd=-0.31, crisis_scenario={"type": "Type3_Mixed"})
    assert any(item["action"] == "BUY" for item in released)


def test_type2_uses_held_preferred_asset_and_respects_cutloss():
    items = _apply(crisis_scenario={"type": "Type2_TechSolo"})
    sell = next(item for item in items if item["action"] == "SELL")
    assert sell["ticker"] == "EDV"

    accelerated = _apply(
        crisis_scenario={"type": "Type2_TechSolo"},
        macro_light="green", sma20_days=1, gear_state="scout_qqq",
    )
    assert any(item.get("rule_id") == "GEAR_MAIN1" for item in accelerated)

    cut = _apply(
        crisis_scenario={"type": "Type2_TechSolo"},
        macro_light="green", sma20_days=1, gear_state="scout_qqq",
        cutloss={"status": "cutloss_1"},
    )
    assert not any(item.get("rule_id") == "GEAR_MAIN1" for item in cut)


def test_skew_blocks_qld_without_inventing_sma20_cutloss():
    items = _apply(skew_divergence={"active": 1})
    assert not any(
        item["action"] == "BUY" and item["ticker"] == "QLD" for item in items)
    assert any(item.get("rule_id") == "SKEW_DIVERGENCE" for item in items)
    assert not any("20일선" in item.get("reason", "") for item in items)


def test_joint_reduces_qld_once_and_yields_to_mdd():
    active = _apply(
        priority=4, crisis_scenario={},
        vix_move_joint={"active": 1, "just_triggered": True, "qld_reduce": 0.5},
    )
    sell = next(item for item in active if item.get("rule_id") == "VIX_MOVE_JOINT")
    assert sell["target_pct"] == 15.0

    persisted = _apply(
        priority=4, crisis_scenario={},
        vix_move_joint={"active": 1, "just_triggered": False, "qld_reduce": 0.5},
    )
    assert not any(item.get("rule_id") == "VIX_MOVE_JOINT" for item in persisted)

    mdd_priority = _apply(
        priority=1,
        vix_move_joint={"active": 1, "just_triggered": True, "qld_reduce": 0.5},
    )
    assert not any(item.get("rule_id") == "VIX_MOVE_JOINT" for item in mdd_priority)


def test_golden_keeps_scout_and_replaces_ordinary_qld_buy():
    items = _apply(
        action_items=[
            {"action": "BUY", "ticker": "QQQ", "reason": "scout"},
            {"action": "BUY", "ticker": "QLD", "reason": "ordinary main"},
        ],
        crisis_scenario={"type": "Type1_Systemic"},
        golden_signal={"triggered": 1, "qld_inject": 0.5},
    )
    buys = [item for item in items if item["action"] == "BUY"]
    assert {item["ticker"] for item in buys} == {"QQQ", "QLD"}
    golden = next(item for item in buys if item["ticker"] == "QLD")
    assert golden["rule_id"] == "CRISIS_GOLDEN"
    assert golden["funding_fraction"] == 0.5


def test_controls_cover_type3_skew_brake_whipsaw_and_release_boundary():
    base = {
        "priority": 1, "qqq_mdd": -0.20,
        "crisis_scenario": {"type": "Type3_Mixed"}, "action_items": [],
    }
    blocked = build_strategy_controls(base)
    assert blocked["block_all_risk_buys"] is True
    assert blocked["contribution_park_pct"] == 1.0
    released = build_strategy_controls({**base, "qqq_mdd": -0.30})
    assert released["type3_hold"] is False

    skew = build_strategy_controls({
        "priority": 4, "skew_brake": {"active": True}, "action_items": []})
    assert skew["contribution_park_pct"] == 0.5
    whipsaw = build_strategy_controls({
        "priority": 4, "whipsaw": {"active": True}, "action_items": []})
    assert whipsaw["contribution_park_pct"] == 1.0
    assert whipsaw["block_all_risk_buys"] is True

    hourglass = build_strategy_controls({
        "priority": 1, "hourglass": {"active": True}, "action_items": []})
    assert hourglass["block_all_risk_buys"] is True
    assert hourglass["contribution_park_pct"] == 1.0

    cutloss = build_strategy_controls({
        "priority": 4, "cutloss": {"status": "cutloss_1"},
        "action_items": []})
    assert cutloss["cutloss_active"] is True
    assert cutloss["blocked_buy_tickers"] == ["QLD"]


def test_protective_states_cannot_be_overwritten_by_golden_buy():
    common = {
        "crisis_scenario": {"type": "Type1_Systemic"},
        "golden_signal": {"triggered": 1, "qld_inject": 0.5},
    }
    skew = _apply(**common, skew_divergence={"active": 1})
    cutloss = _apply(**common, cutloss={"status": "cutloss_1"})
    orange = _apply(**common, annex_tier="Orange")
    whipsaw = _apply(**common, whipsaw={"active": True})
    joint = _apply(
        **common, priority=4,
        vix_move_joint={"active": 1, "just_triggered": False})

    for items in (skew, cutloss, orange, whipsaw, joint):
        assert not any(
            item.get("action") == "BUY" and item.get("ticker") == "QLD"
            for item in items)


def test_malformed_optional_numbers_fail_safe_without_crashing():
    controls = build_strategy_controls({
        "priority": None, "qqq_mdd": "not-a-number",
        "crisis_scenario": {"type": "Type3_Mixed"}, "action_items": [],
    })
    assert controls["block_all_risk_buys"] is True

    items = _apply(
        priority=None, qqq_mdd="bad", holdings={"QLD": "bad"},
        crisis_scenario={"type": "Type1_Systemic"},
        golden_signal={"triggered": 1, "qld_inject": "bad"},
    )
    golden = next(item for item in items if item.get("rule_id") == "CRISIS_GOLDEN")
    assert golden["funding_fraction"] == 0.5


def test_guarded_cutloss_emits_one_matching_target_and_funding_destination():
    from config import PORTFOLIO_TICKERS
    from analyzers.regime import _build_action_items

    holdings = {
        item["ticker"]: item["weight"] * 100
        for item in PORTFOLIO_TICKERS if item.get("weight", 0) > 0
    }
    holdings["QLD"] = 35.0
    cutloss = {
        "status": "cutloss_1", "current_pct": 35.0, "mode": "guarded",
        "tier1_target": 25.0, "tier2_target": 15.0,
        "label": "경계 컷로스 → 25%",
    }
    items = _build_action_items(
        1, -0.20, holdings, "yellow", "storm",
        {"active": []}, cutloss, {"active": False},
    )
    qld_sells = [
        item for item in items
        if item.get("action") == "SELL" and item.get("ticker") == "QLD"]
    assert len(qld_sells) == 1
    assert qld_sells[0]["target_pct"] == 25.0
    assert qld_sells[0]["weapon"] == "SGOV"
