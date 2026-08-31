import pytest

from advisor.context_builder import assemble_decision_packet, build_live_decision_packet
from analyzers.execution_lineage import finalize_execution_plan
from analyzers.tactic_registry import TACTIC_REGISTRY


def _regime():
    return {
        "date": "2026-08-09",
        "priority": 1,
        "fx_rate": 1400.0,
        "actions_usable": True,
        "data_quality": {"level": "ok", "label": "정상"},
        "gear_state": "standby",
        "vix_weather": "cruise",
        "annex_d_4tier": {"tier": "Green"},
        "layer0": {"active": False},
        "layer1": {"label": "평시"},
        "golden_signal": {"triggered": True},
    }


def _operations(*, adaptive_live=False):
    production = "adaptive_growth_v2"
    return {
        "source_as_of": {
            "market": "2026-08-09",
            "portfolio": "2026-08-09",
            "policy": "2026-08-09",
        },
        "authority": {
            "production_policy_version": production,
            "candidate_policy_version": "adaptive_growth_v2",
            "phase": "FULLY_LIVE" if adaptive_live else "M1_POLICY_TRANSITION_LIVE",
            "adaptive_production": True,
            "policy_authority": (
                "PRODUCTION_FULLY_LIVE" if adaptive_live else "PRODUCTION_TRANSITION"),
            "execution_mode": (
                "automatic_live" if adaptive_live else "manual_gated_transition"),
            "adaptive_live": adaptive_live,
            "orders_enabled": adaptive_live,
            "authority_checks": {"phase_fully_live": adaptive_live},
            "failed_activation_checks": [],
            "failed_fully_live_checks": [] if adaptive_live else ["phase_fully_live"],
        },
        "migration_state": {
            "phase": "FULLY_LIVE" if adaptive_live else "M1_POLICY_TRANSITION_LIVE"
        },
        "market_context": {
            "market_state": "Green",
            "economic_quadrant": "Q1 — 인플레 호황",
            "vix": 15.99,
        },
        "execution": {"state": "READY", "actions_usable": True},
        "strategy_horizons": {
            "actual": {"policy_version": production, "actions": []},
            "destination": {
                "policy_version": "adaptive_growth_v2",
                "authority": "PRODUCTION",
                "bands": [],
            },
            "conflict_count": 1,
        },
        "portfolio": {
            "accounting": {"weights_pct": {"QLD": 26.0}},
            "structure_blocks": [],
            "transition": {
                "state": "REVIEW_ONLY",
                "orders_enabled": False,
                "funding": {"state": "NEEDS_FUNDING_SOURCE"},
                "user_inputs": {
                    "as_of_date": "2026-08-09",
                    "costs_configured": True,
                    "execution_costs": {"commission_bps": 7.0},
                },
            },
            "risk_budget": {
                "available": True,
                "user_constraints_as_of": "2026-08-09",
                "policy": {"state": "POLICY_DEFINED", "observation_only": True},
            },
        },
        "health": {"level": "ok", "findings": []},
    }


def _planning():
    return {
        "built_at": "2026-08-10T12:00:00+09:00",
        "portfolio_asof": "2026-08-09",
        "portfolio_revision": "rev-1",
        "actions_usable": True,
        "data_quality": {"level": "ok"},
        "priority": 1,
        "cash_usd": 224.17,
        "cash_accounting_usd": 224.17,
        "cash_reconciliation": {"status": "OK", "accounting_ready": True},
        "total_value_usd": 10000.0,
        "market_values": {"QLD": 2600.0, "RSSB": 1500.0},
        "prices": {"QLD": 130.0, "RSSB": 25.0},
        "price_asof": {"QLD": "2026-08-09", "RSSB": "2026-08-09"},
        "bands": {"QLD": {"min_pct": 15.0, "target_pct": 25.0, "max_pct": 35.0}},
        "strategy_controls": {"block_all_risk_buys": False},
    }


def test_packet_contains_two_strategy_horizons_all_tactics_and_cash():
    packet = assemble_decision_packet(
        "QLD 100만원 매수 어때?",
        regime=_regime(),
        operations_snapshot=_operations(),
        planning_context=_planning(),
        intent={
            "kind": "ORDER",
            "ticker": "QLD",
            "amount_krw": 1_000_000,
            "confidence": "high",
        },
        execution_plan={
            "state": "NEEDS_FUNDING_SOURCE",
            "cash_available_usd": 224.17,
            "cash_shortfall_usd": 500.0,
        },
        built_at="2026-08-10T12:00:00+09:00",
    )
    assert packet["authority"]["production"]["policy_version"] == "adaptive_growth_v2"
    assert packet["authority"]["adaptive_production"] is True
    assert packet["authority"]["policy_authority"] == "PRODUCTION_TRANSITION"
    assert packet["authority"]["destination"]["policy_version"] == "adaptive_growth_v2"
    assert packet["authority"]["candidate_orders_enabled"] is False
    assert packet["authority"]["destination"]["question_plan"]["orders_enabled"] is False
    assert packet["authority"]["destination"]["question_plan"]["review_only"] is False
    assert packet["authority"]["destination"]["question_plan"][
        "policy_authority"] == "PRODUCTION_DIRECTION"
    assert packet["portfolio"]["cash"]["settled_available_usd"] == 224.17
    assert packet["portfolio"]["risk_budget"]["policy"]["state"] == "POLICY_DEFINED"
    assert packet["portfolio"]["user_constraints"]["execution_costs"]["commission_bps"] == 7.0
    assert packet["execution"]["state"] == "NEEDS_FUNDING_SOURCE"
    assert packet["execution"]["provider_may_override"] is False
    assert len(packet["tactics"]["catalog"]) == len(TACTIC_REGISTRY) == 17
    assert packet["tactics"]["active_ids"] == ["golden_signal"]
    assert all(item["sha256"] for item in packet["methodology"]["documents"])
    assert any(
        item["ref"] == "docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md"
        for item in packet["methodology"]["documents"]
    )


def test_packet_adds_automatic_authority_only_after_fully_live():
    packet = assemble_decision_packet(
        "현재 전략은?",
        regime=_regime(),
        operations_snapshot=_operations(adaptive_live=True),
        planning_context=_planning(),
        built_at="2026-08-10T12:00:00+09:00",
    )
    assert packet["authority"]["production"]["policy_version"] == "adaptive_growth_v2"
    assert packet["authority"]["adaptive_live"] is True
    assert packet["authority"]["candidate_orders_enabled"] is True


def test_broken_production_overlay_overrides_prebuilt_plan_state():
    operations = _operations()
    operations["execution"] = {
        "state": "BLOCKED_POLICY_ACCOUNTING",
        "actions_usable": False,
        "policy_accounting_overlay": {
            "status": "failed",
            "error": "RuntimeError: cash link down",
        },
    }
    packet = assemble_decision_packet(
        "QQQM 8주 매수해도 돼?",
        regime=_regime(),
        operations_snapshot=operations,
        planning_context=_planning(),
        execution_plan={
            "state": "READY",
            "plan_id": "old-plan",
            "plan_hash": "old-hash",
            "orders": [{"ticker": "QQQM", "quantity": 8}],
        },
        built_at="2026-08-10T12:00:00+09:00",
    )

    assert packet["execution"]["state"] == "BLOCKED_POLICY_ACCOUNTING"
    assert packet["execution"]["plan"] is None
    assert packet["execution"]["quantity_authority"] is None
    assert packet["data_quality"]["actions_usable"] is False
    assert packet["execution"]["production_gate"][
        "policy_accounting_overlay"]["status"] == "failed"


@pytest.mark.parametrize(
    "state",
    ["BLOCKED_COMPARISON_INCONSISTENT", "NEEDS_AMMO_SNAPSHOT"],
)
def test_quantity_blocking_plan_never_receives_packet_quantity_authority(state):
    packet = assemble_decision_packet(
        "차단 계획을 설명해줘",
        regime=_regime(),
        operations_snapshot=_operations(),
        planning_context=_planning(),
        execution_plan={
            "kind": "TEST_PLAN",
            "state": state,
            "reason": "수량 권위 차단 회귀",
            "orders": [],
        },
        built_at="2026-08-10T12:00:00+09:00",
    )

    assert packet["execution"]["state"] == state
    assert packet["execution"]["plan"] is None
    assert packet["execution"]["plan_diagnostic"]["state"] == state
    assert packet["execution"]["quantity_authority"] is None


def test_unusable_ready_production_gate_is_normalized_to_blocked_and_drops_plan():
    operations = _operations()
    operations["execution"] = {"state": "READY", "actions_usable": False}
    packet = assemble_decision_packet(
        "QQQM 8주 매수해도 돼?",
        regime=_regime(),
        operations_snapshot=operations,
        planning_context=_planning(),
        execution_plan={
            "kind": "ORDER",
            "state": "READY",
            "orders": [{"ticker": "QQQM", "quantity": 8}],
        },
        built_at="2026-08-10T12:00:00+09:00",
    )

    assert packet["execution"]["state"] == "BLOCKED_PRODUCTION_GATE"
    assert packet["execution"]["plan"] is None
    assert packet["execution"]["quantity_authority"] is None


def test_finalized_plan_cannot_be_rebound_to_a_new_portfolio_revision():
    old_planning = _planning()
    old_planning["as_of_matrix"] = {
        "portfolio_snapshot_date": "2026-08-09",
        "portfolio_revision": 1,
    }
    old_plan = finalize_execution_plan(
        {
            "kind": "ORDER",
            "state": "READY",
            "orders": [{"ticker": "QQQM", "quantity": 8}],
        },
        old_planning,
    )
    new_planning = {
        **old_planning,
        "portfolio_revision": 2,
        "as_of_matrix": {
            **old_planning["as_of_matrix"],
            "portfolio_revision": 2,
        },
    }

    with pytest.raises(ValueError, match="execution plan context mismatch"):
        assemble_decision_packet(
            "QQQM 8주 매수해도 돼?",
            regime=_regime(),
            operations_snapshot=_operations(),
            planning_context=new_planning,
            execution_plan=old_plan,
            built_at="2026-08-10T12:00:00+09:00",
        )


def test_tampered_finalized_plan_is_rejected_before_rehash():
    planning = _planning()
    planning["as_of_matrix"] = {"portfolio_revision": 1}
    plan = finalize_execution_plan(
        {"kind": "ORDER", "state": "READY", "quantity": 8}, planning)
    plan["quantity"] = 80

    with pytest.raises(ValueError, match="execution plan identity mismatch"):
        assemble_decision_packet(
            "수량 검증",
            regime=_regime(),
            operations_snapshot=_operations(),
            planning_context=planning,
            execution_plan=plan,
            built_at="2026-08-10T12:00:00+09:00",
        )


def test_actionable_intent_without_plan_is_fail_closed():
    packet = assemble_decision_packet(
        "QQQM 100만원 매수해줘",
        regime=_regime(),
        operations_snapshot=_operations(),
        planning_context=_planning(),
        intent={
            "kind": "ORDER",
            "confidence": "high",
            "ticker": "QQQM",
            "amount_krw": 1_000_000,
        },
        execution_plan=None,
        built_at="2026-08-10T12:00:00+09:00",
    )

    assert packet["execution"]["state"] == "BLOCKED_PLAN_UNAVAILABLE"
    assert packet["execution"]["quantity_authority"] is None


def test_live_builder_passes_current_quadrant_to_operations(monkeypatch):
    captured = {}

    def fake_operations(**kwargs):
        captured.update(kwargs)
        return _operations()

    monkeypatch.setattr(
        "analyzers.operations_console.build_operations_snapshot", fake_operations)
    packet = build_live_decision_packet(
        "현재 4분면은?",
        regime=_regime(),
        planning_context=_planning(),
        quadrant_snapshot={"quadrant_label": "Q1 — 인플레 호황"},
        built_at="2026-08-10T12:00:00+09:00",
    )
    assert captured["quadrant_snapshot"]["quadrant_label"].startswith("Q1")
    assert packet["market"]["economic_quadrant"] == "Q1 — 인플레 호황"
