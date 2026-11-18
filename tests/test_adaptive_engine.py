from analyzers.adaptive_engine import (
    adaptive_mdd_directive,
    adaptive_runtime_contract,
    effective_bands,
    plan_contribution_shadow,
    plan_hard_cap_sales_shadow,
    plan_question_shadow,
    rank_momentum_shadow,
    satellite_envelope,
)


def _values(**overrides):
    values = {
        "RSSB": 10_000, "EDV": 7_000, "GDE": 8_000,
        "AVUV": 8_000, "KMLM": 6_000, "CTA": 5_000, "RSSY": 6_000,
        "QLD": 29_000, "QQQM": 11_000,
    }
    values.update(overrides)
    return values


def test_runtime_blocks_flag_only_adaptive_activation():
    contract = adaptive_runtime_contract({
        "production_policy_version": "adaptive_growth_v2",
        "adaptive_live": True,
        "orders_enabled": True,
    })
    assert contract["state"] == "BLOCKED_POLICY_ENGINE"
    assert contract["legacy_fallback_allowed"] is False


def test_policy_planner_never_silently_falls_back_to_legacy():
    from analyzers.execution_planner import (
        plan_contribution_for_policy,
        plan_order_for_policy,
    )

    context = {
        "strategy_authority": {"production_policy_version": "adaptive_growth_v2"},
        "policy_runtime": {"reason": "adaptive live engine locked"},
    }
    order = plan_order_for_policy(
        context, ticker="QLD", amount_krw=1_000_000)
    contribution = plan_contribution_for_policy(
        context, amount_krw=1_000_000)
    assert order["state"] == "BLOCKED_POLICY_ENGINE"
    assert contribution["state"] == "BLOCKED_POLICY_ENGINE"
    assert order["orders"] == contribution["orders"] == []


def test_policy_authority_read_failure_blocks_even_if_default_label_is_legacy():
    from analyzers.execution_planner import plan_order_for_policy

    result = plan_order_for_policy({
        "strategy_authority": {"production_policy_version": "legacy_v5"},
        "policy_runtime": {
            "state": "BLOCKED_POLICY_AUTHORITY",
            "reason": "authority unavailable",
        },
    }, ticker="QLD", amount_krw=1_000_000)
    assert result["state"] == "BLOCKED_POLICY_AUTHORITY"
    assert result["orders"] == []


def test_quadrant_caps_are_allowances_but_never_force_target_expansion():
    bands = effective_bands("Green", economic_quadrant="Q1 Reflation")
    assert bands["KMLM"]["hard_cap"] == 0.09
    assert bands["GDE"]["hard_cap"] == 0.12
    assert bands["EDV"]["hard_cap"] == 0.10


def test_hard_floor_breach_disables_momentum_and_restores_first():
    result = plan_contribution_shadow(
        market_state="Green",
        market_values_usd=_values(RSSB=5_000),
        cash_equiv_value_usd=0,
        contribution_usd=1_000,
        momentum_candidates=["GDE", "AVUV"],
        momentum_ready=True,
    )
    assert result["state"] == "SHADOW_READY"
    assert result["hard_floor_breached"] is True
    assert result["momentum_applied"] is False
    assert all(not row["stage"].startswith("MOMENTUM") for row in result["allocations"])
    assert any(row["ticker"] == "RSSB" for row in result["allocations"])


def test_green_normal_split_is_70_restore_21_9_momentum():
    result = plan_contribution_shadow(
        market_state="Green",
        market_values_usd=_values(),
        cash_equiv_value_usd=10_000,
        contribution_usd=1_000,
        momentum_candidates=["GDE", "AVUV"],
        momentum_ready=True,
    )
    stages = {row["stage"]: row["amount_usd"] for row in result["allocations"]}
    assert result["hard_floor_breached"] is False
    assert result["momentum_applied"] is True
    assert stages["MOMENTUM_1"] == 210.0
    assert stages["MOMENTUM_2"] == 90.0
    assert round(sum(
        row["amount_usd"] for row in result["allocations"]
        if not row["stage"].startswith("MOMENTUM")
    ), 2) == 700.0


def test_contribution_shadow_preserves_satellite_theme_evidence():
    result = plan_contribution_shadow(
        market_state="Green",
        market_values_usd=_values(CRWD=2_000, NVDA=1_000),
        cash_equiv_value_usd=10_000,
        contribution_usd=1_000,
        satellite_theme_by_ticker={
            "CRWD": "CLOUD_CYBERSECURITY",
            "NVDA": "AI_PLATFORM_INFRA",
        },
    )
    assert result["satellite"]["theme_evidence"] == "AVAILABLE"
    assert result["satellite"]["unclassified_tickers"] == []


def test_orange_and_red_preserve_cash_override():
    orange = plan_contribution_shadow(
        market_state="Orange", market_values_usd=_values(),
        cash_equiv_value_usd=15_000, contribution_usd=1_000)
    red = plan_contribution_shadow(
        market_state="Red", market_values_usd=_values(),
        cash_equiv_value_usd=20_000, contribution_usd=1_000)
    orange_cash = sum(
        row["amount_usd"] for row in orange["allocations"]
        if row["ticker"] == "CASH_EQUIV")
    red_cash = sum(
        row["amount_usd"] for row in red["allocations"]
        if row["ticker"] == "CASH_EQUIV")
    assert orange_cash >= 700.0
    assert red_cash == 1_000.0


def test_skew_control_parks_half_and_never_restores_blocked_qld():
    result = plan_contribution_shadow(
        market_state="Green", market_values_usd=_values(QLD=10_000),
        cash_equiv_value_usd=10_000, contribution_usd=1_000,
        blocked_buy_tickers=["QLD"], contribution_park_fraction=0.50,
    )
    assert result["strategy_controls"]["forced_cash_usd"] == 500.0
    assert all(row["ticker"] != "QLD" for row in result["allocations"])
    assert sum(row["amount_usd"] for row in result["allocations"]
               if row["ticker"] == "CASH_EQUIV") >= 500.0


def test_hard_cap_requires_persistence_or_two_point_excess():
    watch = plan_hard_cap_sales_shadow(
        market_state="Green",
        market_values_usd=_values(RSSB=15_000),
        cash_equiv_value_usd=10_000,
        month_end_streaks={"RSSB": 1},
    )
    trim = plan_hard_cap_sales_shadow(
        market_state="Green",
        market_values_usd=_values(RSSB=15_000),
        cash_equiv_value_usd=10_000,
        month_end_streaks={"RSSB": 2},
    )
    assert watch["sales"][0]["action"] == "WATCH_NATURAL_DILUTION"
    assert trim["sales"][0]["action"] == "REVIEW_TRIM_TO_SOFT_MAX"
    assert trim["proceeds"]["momentum_applied"] is False


def test_orange_hard_cap_has_no_natural_dilution_deferral():
    result = plan_hard_cap_sales_shadow(
        market_state="Orange",
        market_values_usd=_values(QLD=25_000),
        cash_equiv_value_usd=28_000,
        month_end_streaks={"QLD": 0},
    )
    qld = next(row for row in result["sales"] if row["ticker"] == "QLD")
    assert qld["action"] == "REVIEW_TRIM_TO_SOFT_MAX"
    assert qld["risk_or_crisis_override"] is True


def test_tactical_qld_cap_bounds_all_restoration_levels():
    band = effective_bands("Green", qld_effective_cap_pct=15)["QLD"]
    assert band["base_hard_cap"] == .33
    assert [band[key] for key in ("hard_floor", "soft_min", "target", "soft_max", "hard_cap")] == [.15] * 5
    result = plan_contribution_shadow(
        market_state="Green", market_values_usd=_values(QLD=14_000),
        cash_equiv_value_usd=25_000, contribution_usd=10_000,
        qld_effective_cap_pct=15,
    )
    qld_allocated = sum(row["amount_usd"] for row in result["allocations"] if row["ticker"] == "QLD")
    assert qld_allocated == 2_500


def test_early_dynamic_cap_creates_nonzero_review_and_parks_proceeds_when_blocked():
    proposed = plan_hard_cap_sales_shadow(
        market_state="Green", market_values_usd=_values(), cash_equiv_value_usd=10_000,
        qld_effective_cap_pct=24, risk_buys_blocked=True,
    )
    qld, = proposed["sales"]
    assert qld["action"] == "REVIEW_TRIM_TO_SOFT_MAX"
    assert qld["review_target_pct"] == qld["hard_cap_pct"] == 24
    assert qld["full_trim_usd"] == 5_000
    assert qld["indicative_proceeds_usd"] == 2_500
    assert proposed["proceeds"]["destinations"] == [
        {"ticker": "CASH_EQUIV", "stage": "SALE_PROCEEDS_CASH",
         "amount_usd": 2_500, "relative_gap": None},
    ]


def test_qld_trim_prioritizes_qqqm_and_large_trim_is_split():
    result = plan_hard_cap_sales_shadow(
        market_state="Green",
        market_values_usd=_values(QLD=40_000, QQQM=2_000, RSSB=13_000),
        cash_equiv_value_usd=0,
        month_end_streaks={"QLD": 2},
    )
    qld = next(row for row in result["sales"] if row["ticker"] == "QLD")
    assert qld["installment_count"] == 2
    assert result["proceeds"]["destinations"][0]["stage"] == "QLD_DELEVERAGE_PRIORITY"
    assert result["proceeds"]["destinations"][0]["ticker"] == "QQQM"


def test_inflation_group_cap_is_reviewed_without_becoming_a_target():
    result = plan_hard_cap_sales_shadow(
        market_state="Green",
        market_values_usd=_values(KMLM=10_000, GDE=11_000),
        cash_equiv_value_usd=10_000,
        economic_quadrant="Q1 Reflation",
    )
    group = result["group_constraints"][0]
    assert group["hard_cap_pct"] == 19.0
    assert group["state"] == "BREACH_REVIEW"
    assert group["indicative_trim_usd"] > 0
    assert group["forced_target"] is False


def test_satellite_caps_are_enforced_in_shadow_contract():
    result = satellite_envelope(
        {"CRWD": 3.1, "MSTR": 3.1, "QLD": 29},
        theme_by_ticker={"CRWD": "AI", "MSTR": "CRYPTO"})
    assert result["state"] == "BREACH"
    assert result["new_buys_allowed"] is False
    assert {row["ticker"] for row in result["violations"]} == {"CRWD", "MSTR"}
    assert "total_cap_pct" not in result


def test_satellites_substitute_for_qqqm_inside_growth_bucket():
    weights = {"QQQM": 5.0, "CRWD": 2.0, "MSTR": 2.0, "QLD": 29.0}
    bands = effective_bands("Green", weights_pct=weights)
    assert bands["QQQM"]["growth_bucket_target"] == 0.11
    assert bands["QQQM"]["satellite_offset"] == 0.04
    assert round(bands["QQQM"]["target"], 8) == 0.07
    envelope = satellite_envelope(weights, market_state="Green")
    assert envelope["growth_bucket_weight_pct"] == 9.0


def test_satellite_total_shares_state_bucket_and_red_buy_block_is_distinct():
    themes = {"CRWD": "AI", "MSTR": "CRYPTO"}
    amber = satellite_envelope(
        {"QQQM": 7.0, "CRWD": 2.0, "MSTR": 2.0},
        market_state="Amber", theme_by_ticker=themes)
    orange = satellite_envelope(
        {"QQQM": 5.0, "CRWD": 1.1, "MSTR": 1.0},
        market_state="Orange", theme_by_ticker=themes)
    red = satellite_envelope(
        {"QQQM": 4.0, "CRWD": 1.0}, market_state="Red",
        theme_by_ticker={"CRWD": "AI"})
    assert amber["state"] == "WITHIN"
    assert amber["growth_bucket_weight_pct"] == 11.0
    assert orange["state"] == "WITHIN"
    assert orange["growth_bucket_weight_pct"] == 7.1
    assert red["state"] == "WITHIN" and red["new_buys_allowed"] is False


def test_satellite_same_theme_cap_requires_complete_classification():
    incomplete = satellite_envelope({"CRWD": 2.0, "NVDA": 2.0})
    assert incomplete["state"] == "UNVERIFIED"
    assert incomplete["unclassified_tickers"] == ["CRWD", "NVDA"]
    breach = satellite_envelope(
        {"CRWD": 2.0, "NVDA": 2.1},
        theme_by_ticker={"CRWD": "AI", "NVDA": "AI"})
    assert breach["state"] == "BREACH"
    assert any(row["ticker"] == "THEME:AI" for row in breach["violations"])


def test_red_preposition_caps_expand_only_after_deep_buy_engagement():
    standby = effective_bands("Red")
    engaged = effective_bands("Red", deep_buy_engaged=True)
    assert standby["QLD"]["hard_cap"] == 0.15
    assert standby["QQQM"]["hard_cap"] == 0.10
    assert engaged["QLD"]["hard_cap"] == 0.32
    assert engaged["QQQM"]["hard_cap"] == 0.20


def test_deep_buy_uses_qqqm_scout_and_never_level3_immediate_all_in():
    level2 = adaptive_mdd_directive(
        qqq_mdd=-0.21, market_state="Green", gear_state="standby")
    level3 = adaptive_mdd_directive(
        qqq_mdd=-0.31, market_state="Green", gear_state="standby")
    assert level2["actions"][0]["ticker"] == "QQQM"
    assert level2["actions"][0]["funding_fraction"] == 0.40
    assert level3["immediate_level3_all_in"] is False
    assert all(row["ticker"] != "QLD" for row in level3["actions"])

    red = adaptive_mdd_directive(
        qqq_mdd=-0.11, market_state="Red", gear_state="standby")
    assert red["actions"][0]["ticker"] == "QQQM"

    confirmed = adaptive_mdd_directive(
        qqq_mdd=-0.21, market_state="Red", gear_state="scout_qqq",
        sma20_confirmed=True)
    assert confirmed["actions"][0]["ticker"] == "QLD"
    assert confirmed["actions"][0]["funding_fraction"] == 0.30
    final = adaptive_mdd_directive(
        qqq_mdd=-0.31, market_state="Red", gear_state="main_qqq",
        sma60_confirmed=True)
    assert final["actions"][0]["tranche"] == "MAIN2"
    assert final["actions"][0]["funding_fraction"] == 0.30
    assert confirmed["tranche_plan"] == {"SCOUT": 0.4, "MAIN1": 0.3, "MAIN2": 0.3}
    skew_blocked = adaptive_mdd_directive(
        qqq_mdd=-0.21, market_state="Red", gear_state="scout_qqq",
        sma20_confirmed=True, qld_buys_blocked=True)
    assert skew_blocked["actions"][0]["action"] == "HOLD"


def test_factor_rotation_is_not_part_of_adaptive_runtime():
    from config import ADAPTIVE_RUNTIME_POLICY
    from analyzers.tactic_registry import tactic_states

    assert ADAPTIVE_RUNTIME_POLICY["factor_rotation_enabled"] is False
    rows = tactic_states({"factor_rotation": {"gray_zone": True}})
    factor = next(row for row in rows if row["id"] == "factor_rotation")
    assert factor["active"] is True
    assert factor["destination_active"] is False
    assert factor["destination_status"] == "ARCHIVED_IN_ADAPTIVE"
    assert factor["authority_tier"] == "ARCHIVED_REFERENCE"

    ammo = next(row for row in tactic_states({
        "ammo_snapshot": {"active": True}
    }) if row["id"] == "ammo_snapshot")
    assert ammo["active"] is True
    assert ammo["destination_active"] is False
    assert ammo["authority_tier"] == "ARCHIVED_REFERENCE"


def test_momentum_v2_excludes_qld_and_requires_evidence_gates():
    def row(r3, r6, r12, vol, corr):
        return {
            "ret_3m": r3, "ret_6m": r6, "ret_12m": r12,
            "sgov_3m": 1, "sgov_6m": 2, "sgov_12m": 4,
            "vol_63d": vol, "corr_60d": corr,
        }

    metrics = {
        "QLD": row(20, 30, 40, 25, 0.9),
        "QQQ": row(8, 15, 25, 18, 0.8),
        "GDE": row(7, 12, 18, 12, 0.3),
        "AVUV": row(6, 14, 22, 16, 0.5),
    }
    shadow = rank_momentum_shadow(
        metrics, history_business_days=200, virtual_months=8,
        no_lookahead_verified=True, costs_included=True,
        total_return_verified=True)
    ready = rank_momentum_shadow(
        metrics, history_business_days=252, virtual_months=12,
        no_lookahead_verified=True, costs_included=True,
        total_return_verified=True)

    assert "QLD" not in shadow["ranking"]
    assert "QQQM" in shadow["ranking"]
    assert shadow["state"] == "SHADOW_ONLY"
    assert ready["state"] == "EVIDENCE_READY"
    assert ready["orders_enabled"] is False


def test_question_shadow_adds_destination_contribution_without_orders():
    result = plan_question_shadow(
        intent={"kind": "CONTRIBUTION", "amount_krw": 1_000_000},
        planning_context={
            "actions_usable": True,
            "data_quality": {"level": "ok"},
            "fx_rate": 1_400,
            "cash_accounting_usd": 5_000,
            "market_values": _values(),
        },
        market_state="Green",
    )
    assert result["state"] == "SHADOW_READY"
    assert result["orders_enabled"] is False
    assert result["momentum_ready"] is False
    assert result["allocations"]


def test_question_shadow_uses_saved_execution_fx_spread():
    result = plan_question_shadow(
        intent={"kind": "CONTRIBUTION", "amount_krw": 1_000_000},
        planning_context={
            "actions_usable": True,
            "data_quality": {"level": "ok"},
            "fx_rate": 1_400,
            "execution_costs": {
                "costs_configured": True,
                "commission_bps": 7.0,
                "minimum_commission_usd": 0.0,
                "fx_spread_bps": 7.5,
            },
            "cash_accounting_usd": 5_000,
            "market_values": _values(),
        },
        market_state="Green",
    )
    assert result["spot_fx_rate"] == 1400
    assert result["effective_fx_rate"] == 1401.05
    assert result["fx_spread_bps"] == 7.5
    assert result["net_contribution_usd"] == round(1_000_000 / 1401.05, 2)


def test_question_shadow_enforces_satellite_caps():
    values = _values(CRWD=1_900)
    result = plan_question_shadow(
        intent={
            "kind": "ORDER", "action": "BUY", "ticker": "CRWD",
            "amount_krw": 1_000_000, "funding_source": "NEW_CONTRIBUTION",
        },
        planning_context={
            "actions_usable": True,
            "data_quality": {"level": "ok"},
            "fx_rate": 1_400,
            "cash_accounting_usd": 5_000,
            "market_values": values,
            "satellite_theme_by_ticker": {"CRWD": "CLOUD"},
        },
        market_state="Green",
    )
    assert result["state"] == "BLOCKED_SATELLITE_NAME_CAP"
    assert result["limits"]["classification"] == "SATELLITE"


def test_question_shadow_qqqm_uses_growth_bucket_cap_without_double_subtraction():
    result = plan_question_shadow(
        intent={
            "kind": "ORDER", "action": "BUY", "ticker": "QQQM",
            "amount_krw": 1_000_000, "funding_source": "NEW_CONTRIBUTION",
        },
        planning_context={
            "actions_usable": True, "data_quality": {"level": "ok"},
            "fx_rate": 1_400, "cash_accounting_usd": 10_000,
            "market_values": _values(QQQM=5_000, CRWD=4_000),
        },
        market_state="Green",
    )
    assert result["state"] == "SHADOW_ALLOWED"
    assert result["limits"]["hard_cap_pct"] == 17.0


def test_question_shadow_reviews_paired_buy_into_core_cta():
    result = plan_question_shadow(
        intent={
            "kind": "PAIRED_REBALANCE", "source_ticker": "QLD",
            "destination_ticker": "CTA", "target_weight_pct": 25.0,
        },
        execution_plan={
            "source_weight_after_pct": 24.9,
            "destination_weight_after_pct": 12.0,
            "policy_assessment": {
                "destination": {"source_leg": "ALIGNED"},
            },
        },
        planning_context={
            "actions_usable": True,
            "data_quality": {"level": "ok"},
            "market_values": _values(),
        },
        market_state="Green",
    )
    assert result["state"] == "REVIEW_REQUIRED"
    assert result["orders_enabled"] is False
    assert result["overall_transition_alignment"] == "REVIEW"
    assert result["legs"][0]["alignment"] == "ALIGNED"
    assert result["legs"][1]["alignment"] == "REVIEW"


def test_question_shadow_preserves_alternative_alignment_without_orders():
    result = plan_question_shadow(
        intent={
            "kind": "PAIRED_REBALANCE", "source_ticker": "QLD",
            "destination_ticker": "CTA", "comparison_destination_ticker": "QQQM",
            "target_weight_pct": 25.0,
        },
        execution_plan={
            "kind": "PAIRED_REBALANCE_COMPARISON",
            "alternatives": [
                {
                    "destination_ticker": "CTA", "state": "REVIEW_REQUIRED_TRANSITION_CONFLICT",
                    "policy_assessment": {"destination": {
                        "source_leg": "ALIGNED", "destination_leg": "DIVERGENT"},
                        "overall_transition_alignment": "DIVERGENT"},
                },
                {
                    "destination_ticker": "QQQM", "state": "REVIEW_REQUIRED",
                    "policy_assessment": {"destination": {
                        "source_leg": "ALIGNED", "destination_leg": "ALIGNED"},
                        "overall_transition_alignment": "REVIEW"},
                },
            ],
        },
        planning_context={
            "actions_usable": True, "data_quality": {"level": "ok"},
            "market_values": _values(),
        },
        market_state="Green",
    )
    assert result["state"] == "REVIEW_REQUIRED_ALTERNATIVE_COMPARISON"
    assert result["alternatives"][0]["overall_transition_alignment"] == "DIVERGENT"
    assert result["alternatives"][1]["destination_leg"] == "ALIGNED"
    assert result["orders_enabled"] is False


def test_completed_month_policy_snapshots_drive_hard_cap_streak(temp_db, monkeypatch):
    from analyzers.policy_adapter import build_shadow_policy_snapshot
    import database
    from database import persist_strategy_shadow

    monkeypatch.setattr(database, "_now_kst", lambda: "2026-08-11 10:00:00")
    for as_of, rssb_weight in (
        ("2026-05-31", 13.0),
        ("2026-06-30", 15.0),
        ("2026-07-31", 14.5),
        ("2026-08-10", 16.0),  # 진행 중인 달은 지속성에서 제외
    ):
        snapshot = build_shadow_policy_snapshot(
            as_of_date=as_of,
            market_state="Green",
            weights_pct={"RSSB": rssb_weight},
            total_value_usd=100_000,
        )
        persist_strategy_shadow(snapshot)
    streaks = database.load_adaptive_hard_cap_streaks()
    assert streaks["RSSB"] == 2
