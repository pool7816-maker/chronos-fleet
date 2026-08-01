from ui.console_components import format_percent, format_percent_label


def test_percent_format_is_capped_at_two_decimals_without_float_artifacts():
    assert format_percent(7.000000000000001) == "7"
    assert format_percent(14.000000000000002) == "14"
    assert format_percent(15.1819292) == "15.18"
    assert format_percent(0.375) == "0.38"


def test_percent_label_does_not_append_symbol_to_missing_value():
    assert format_percent_label(None) == "—"
    assert format_percent_label(7.5) == "7.5%"
