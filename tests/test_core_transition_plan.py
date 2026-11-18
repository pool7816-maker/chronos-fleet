from copy import deepcopy

import pytest
from streamlit.testing.v1 import AppTest

from analyzers.core_transition_plan import build_core_transition_stage
from config import ADAPTIVE_GROWTH_POLICY, CORE_TRANSITION_POLICY


def test_preview_conserves_core_and_leaves_production_and_review_cursor_intact():
    original = deepcopy(ADAPTIVE_GROWTH_POLICY)
    initial = build_core_transition_stage()
    assert initial["progress_pct"] == initial["reviewed_progress_pct"] == 0
    assert initial["next_review_pct"] == 25
    for percent in initial["stage_percentages"]:
        stage = build_core_transition_stage(percent)
        assert stage["authority"] == "PLANNING_ONLY"
        assert stage["orders_enabled"] is False
        assert stage["reviewed_progress_pct"] == 0 and stage["next_review_pct"] == 25
        assert sum(row["target"] for row in stage["bands"].values()) == pytest.approx(0.50)
        assert all(0 <= row["hard_floor"] <= row["soft_min"] <= row["target"]
                   <= row["soft_max"] <= row["hard_cap"] <= 1 for row in stage["bands"].values())
    assert build_core_transition_stage() == initial
    assert ADAPTIVE_GROWTH_POLICY == original


def test_role_retirement_freezes_new_buys_only_after_first_slice():
    baseline, first, last = [build_core_transition_stage(pct) for pct in (0, 25, 100)]
    core = ADAPTIVE_GROWTH_POLICY["permanent_core"]
    for ticker, row in core.items():
        assert baseline["bands"][ticker]["target"] == row["target"]
    assert "SCHD" not in baseline["new_buy_tickers"]
    assert {"GDE", "CTA"} <= set(baseline["new_buy_tickers"])
    assert first["bands"]["GDE"]["target"] == pytest.approx(0.06)
    assert first["bands"]["SCHD"]["target"] == pytest.approx(0.025)
    assert first["bands"]["KMLM"]["target"] == pytest.approx(0.0675)
    assert first["bands"]["CTA"]["target"] == pytest.approx(0.0375)
    assert not {"GDE", "CTA"}.intersection(first["new_buy_tickers"])
    assert {"GDE", "CTA"} == set(last["residual_tickers"])
    assert last["roles"]["GDE"] == "RETIRED_RESIDUAL"
    assert last["bands"]["GDE"]["hard_floor"] == last["bands"]["CTA"]["target"] == 0
    assert sum(b["hard_floor"] for b in last["bands"].values()) == pytest.approx(0.34)


def test_preview_uses_an_alternative_candidate_without_changing_review_record():
    changed = deepcopy(CORE_TRANSITION_POLICY)
    changed["target_core"]["SCHD"]["target"] = 0.095
    changed["target_core"]["KMLM"]["target"] = 0.095
    half = build_core_transition_stage(50, profile=changed)
    assert half["bands"]["SCHD"]["target"] == pytest.approx(0.0475)
    assert half["bands"]["KMLM"]["target"] == pytest.approx(0.0775)
    assert build_core_transition_stage(100)["bands"]["SCHD"]["target"] == 0.10


def test_unknown_stage_wrong_base_and_malformed_band_are_blocked():
    with pytest.raises(ValueError):
        build_core_transition_stage(90)
    for key in ("base_policy_version", "base_policy_revision"):
        changed = deepcopy(CORE_TRANSITION_POLICY)
        changed[key] = "unrelated"
        with pytest.raises(ValueError):
            build_core_transition_stage(profile=changed)
    changed = deepcopy(CORE_TRANSITION_POLICY)
    changed["target_core"]["SCHD"]["hard_floor"] = 0.9
    with pytest.raises(ValueError):
        build_core_transition_stage(profile=changed)


def test_review_cursor_can_advance_only_along_configured_schedule():
    changed = deepcopy(CORE_TRANSITION_POLICY)
    before = build_core_transition_stage(25, profile=changed)
    changed["reviewed_stages"] = (0, 25)
    reviewed = build_core_transition_stage(profile=changed)
    assert (reviewed["progress_pct"], reviewed["next_review_pct"]) == (25, 50)
    assert reviewed["stage_id"] == before["stage_id"]
    changed["reviewed_stages"] = (0, 50)
    with pytest.raises(ValueError):
        build_core_transition_stage(profile=changed)


def test_bond_research_targets_conserve_core_at_every_review():
    from ui.core_transition_tactics import bond_research_rows

    for pct in CORE_TRANSITION_POLICY["stage_percentages"]:
        stage = build_core_transition_stage(pct)
        regimes = bond_research_rows(stage)
        for row in regimes.values():
            assert sum(row.values()) == pytest.approx(0.50)
            assert all(stage["bands"][name]["hard_floor"] <= value <= stage["bands"][name]["hard_cap"]
                       for name, value in row.items())
    assert regimes["DEFENSE_IMPAIRED"]["KMLM"] == .13
    assert regimes["DEFENSE_AVAILABLE"]["GDE"] == 0


def test_scenario_start_counts_sgov_once_and_keeps_residual_positions():
    from ui.core_transition_panel import _starting_values

    base = build_core_transition_stage(0)
    sample = _starting_values(base)
    assert sum(sample.values()) == pytest.approx(10_000)
    actual = _starting_values(base, {
        "market_values_usd": {"SGOV": 250, "GDE": 330, "DEMO": 10},
        "cash_equiv_value_usd": 300,
    })
    assert sum(actual.values()) == 640 and "SGOV" not in actual
    assert actual["CASH_EQUIV"] == 300 and actual["GDE"] == 330 and actual["DEMO"] == 10


def _preview_app():
    import streamlit as st
    from ui.core_transition_panel import render_core_transition_panel
    render_core_transition_panel(st)


def test_strategy_panel_renders_six_months_without_accounts_or_orders():
    app = AppTest.from_function(_preview_app).run()
    assert not app.exception
    assert len(app.radio(key="core_transition_source").options) == 1
    app.selectbox(key="core_transition_stage").set_value(100).run()
    assert not app.exception
    tables = [table.value for table in app.dataframe]
    stage = next(table for table in tables if "신규자금 후보" in table)
    assert stage.set_index("자산").loc["GDE", "신규자금 후보"] == "제외"
    summaries = next(table for table in tables if "총자산 ($)" in table)
    assert list(summaries["월차"]) == [1, 2, 3, 4, 5, 6]
    assert summaries.iloc[-1]["총자산 ($)"] == pytest.approx(10_600)
    routes = next(table for table in tables if "교체 경로" in table)
    assert len(routes) == 3
    assert build_core_transition_stage()["progress_pct"] == 0


def _observed_preview_app():
    import streamlit as st
    from ui.core_transition_panel import render_core_transition_panel

    render_core_transition_panel(
        st,
        allocation={"market_values_usd": {"QLD": 2_000}, "weights_pct": {"QLD": 20},
                    "cash_equiv_value_usd": 8_000},
        observed_at="test snapshot",
        policy_snapshot={"market_state": "Green", "qld_effective_cap": {"cap": .15}},
    )


def test_broker_example_seeds_first_month_from_saved_policy_effective_cap():
    app = AppTest.from_function(_observed_preview_app).run()
    app.radio(key="core_transition_source").set_value("BROKER").run()
    assert not app.exception
    tables = [table.value for table in app.dataframe]
    quotes = next(table for table in tables if "조회 비중 (%)" in table)
    assert len(quotes) == 8
    routes = next(table for table in tables if "교체 경로" in table)
    assert routes.iloc[1]["QLD 상한 초과 ($)"] == 500
