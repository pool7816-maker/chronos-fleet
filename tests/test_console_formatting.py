from ui.console_components import band_rail_model, format_percent, format_percent_label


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
