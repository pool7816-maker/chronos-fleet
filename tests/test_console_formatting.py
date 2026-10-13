from ui.console_components import (
    action_label,
    band_rail_model,
    execution_label,
    format_percent,
    format_percent_label,
    phase_label,
    policy_label,
    structure_check_label,
)


def test_percent_format_is_capped_at_two_decimals_without_float_artifacts():
    assert format_percent(7.000000000000001) == "7"
    assert format_percent(14.000000000000002) == "14"
    assert format_percent(15.1819292) == "15.18"
    assert format_percent(0.375) == "0.38"


def test_percent_label_does_not_append_symbol_to_missing_value():
    assert format_percent_label(None) == "—"
    assert format_percent_label(7.5) == "7.5%"


def test_band_rail_uses_actual_asset_boundaries_instead_of_fixed_gradient():
    model = band_rail_model({
        "current_pct": 8.48,
        "target_pct": 7.5,
        "hard_floor_pct": 5.0,
        "soft_min_pct": 5.5,
        "soft_max_pct": 9.5,
        "hard_cap_pct": 10.5,
        "effective_hard_cap_pct": None,
    })
    assert model["bounded"] is True
    assert abs(model["positions"]["hard_floor_pct"] - (5.0 / 11.55 * 100)) < 1e-9
    assert "43.29%" in model["gradient"]
    assert "90.91%" in model["gradient"]


def test_cash_target_rail_is_unbounded_and_neutral():
    model = band_rail_model({"current_pct": 0.37, "target_pct": 0.0})
    assert model["bounded"] is False
    assert model["gradient"] is None


def test_zero_floor_means_no_hard_floor_for_cta_visuals():
    model = band_rail_model({
        "current_pct": 7.98,
        "target_pct": 5.0,
        "hard_floor_pct": 0.0,
        "soft_min_pct": 3.0,
        "soft_max_pct": 7.0,
        "hard_cap_pct": 8.0,
    })
    assert model["has_hard_floor"] is False
    assert model["has_hard_cap"] is True
    assert model["gradient"].startswith("linear-gradient(90deg,#f6df9e")


def test_cash_soft_band_has_no_false_red_hard_cap_segment():
    model = band_rail_model({
        "current_pct": 0.35,
        "target_pct": 10.0,
        "soft_min_pct": 8.0,
        "soft_max_pct": 12.0,
        "hard_floor_pct": None,
        "hard_cap_pct": None,
    })
    assert model["bounded"] is True
    assert model["has_hard_floor"] is False
    assert model["has_hard_cap"] is False
    assert model["gradient"].endswith("#f6df9e 100%)")


def test_user_facing_authority_labels_do_not_expose_raw_codes():
    assert policy_label("legacy_v5") == "기존 전략 v5"
    assert policy_label("adaptive_growth_v2") == "크로노스 적응형 성장 전략"
    assert phase_label("M0_DESIGN_SHADOW") == "M0 · 그림자 검증"
    assert execution_label("NEEDS_FUNDING_SOURCE") == "자금 출처 필요"
    assert action_label("WATCH") == "관찰"
    assert structure_check_label(
        "growth_bucket_at_or_above_state_transition_floor"
    ) == "QQQM+위성 전환선 확보"
