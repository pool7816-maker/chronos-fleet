from analyzers.panel_activation import (
    active_overlay_ids,
    default_open_panels,
    state_signature,
)


def test_active_overlays_can_overlap():
    regime = {
        "gear_state": "scout",
        "vix_weather": "counterattack",
        "cutloss": {"status": "cutloss_1"},
        "bubble_layer1": {"tier": "위험"},
        "hourglass": {"active": True},
        "vix_move_joint": {"active": True},
        "inflation_special": {"stage": "active"},
        "crisis_alpha": {"stage": "prepare"},
        "tlh": {"active": True},
    }
    assert active_overlay_ids(regime) == [
        "deep_buy", "counterattack", "cutloss", "bubble", "hourglass",
        "vix_move", "inflation", "crisis_alpha", "tax",
    ]


def test_default_panels_include_state_all_overlays_and_gates():
    panels = default_open_panels(
        market_state="Orange",
        overlays=["deep_buy", "bubble"],
        execution_state="BLOCKED_DATA",
        migration_phase="M0_DESIGN_SHADOW",
        transition_state="REVIEW_ONLY",
        funding_state="NEEDS_FUNDING_SOURCE",
    )
    assert panels == [
        "state:Orange", "overlay:deep_buy", "overlay:bubble",
        "gate:execution", "transition:adaptive",
    ]


def test_signature_is_order_independent_for_overlays():
    common = dict(
        as_of_date="2026-08-01",
        market_state="Amber",
        execution_state="REVIEW_ONLY",
        production_policy_version="legacy_v5",
        migration_phase="M0_DESIGN_SHADOW",
        funding_state="NEEDS_FUNDING_SOURCE",
    )
    assert state_signature(overlays=["bubble", "deep_buy"], **common) == state_signature(
        overlays=["deep_buy", "bubble"], **common
    )


def test_registry_adds_previously_hidden_tactics_without_duplicates():
    regime = {
        "whipsaw": {"active": True},
        "move_band": {"active": True},
        "golden_signal": {"triggered": 1},
        "factor_rotation": {"switch_needed": True},
        "skew_brake": {"active": True},
    }
    assert active_overlay_ids(regime) == [
        "whipsaw", "move_band", "golden_signal", "factor_rotation", "skew"
    ]
