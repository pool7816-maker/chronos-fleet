from analyzers.execution_lineage import (
    assess_execution_freshness,
    finalize_execution_plan,
    latest_completed_xnys_session,
    trading_sessions_after,
    validate_execution_plan_identity,
)
from analyzers.deep_buy_ammo import build_ammo_snapshot
from analyzers.execution_planner import (
    compare_paired_rebalance,
    parse_trade_intent,
    plan_contribution,
    plan_deep_buy_scenario,
    plan_m1_transition,
    plan_order,
    plan_paired_rebalance,
)
from analyzers.trade_session import resolve_trade_session


def _context(**overrides):
    base = {
        "built_at": "2026-08-11T12:00:00+09:00",
        "as_of_matrix": {
            "decision_generated_at": "2026-08-11T12:00:00+09:00",
            "portfolio_snapshot_date": "2026-08-11",
            "price_observation_dates": {"CTA": "2026-08-10", "QQQM": "2026-08-10", "QLD": "2026-08-10"},
        },
        "portfolio_status": {"usable_for_actions": True},
        "actions_usable": True,
        "cash_reconciliation": {"settlement_ready": True},
        "cash_usd": 200.0,
        "data_quality": {"level": "ok"},
        "priority": 4,
        "market_state": "Green",
        "qqq_mdd": -0.20,
        "strategy_controls": {},
        "total_value_usd": 10_000.0,
        "market_values": {"CTA": 800.0, "QQQM": 0.0, "QLD": 2500.0},
        "prices": {"CTA": 25.0, "QQQM": 100.0, "QLD": 100.0},
        "price_asof": {"CTA": "2026-08-10", "QQQM": "2026-08-10", "QLD": "2026-08-10"},
        "fx_rate": 1400.0,
        "bands": {"QQQM": {"max_pct": 15.0}, "QLD": {"max_pct": 35.0}},
        "deep_buy_ammo": build_ammo_snapshot(
            cash_equiv_usd=1_000.0,
            as_of_date="2026-08-11",
            portfolio_revision=1,
            cash_reconciliation_date="2026-08-11",
            cycle_id="ammo_test_cycle",
            approved_at="2026-08-11T10:00:00+09:00",
        ),
    }
    base.update(overrides)
    return base


def test_xnys_age_excludes_weekend_and_us_holiday():
    assert trading_sessions_after("2026-07-02", "2026-07-06") == 1
    assert trading_sessions_after("2026-08-07", "2026-08-09") == 0


def test_execution_freshness_uses_latest_completed_new_york_session():
    before_close = _context(built_at="2026-08-25T00:16:00+09:00")
    before_close["as_of_matrix"] = {
        "decision_generated_at": "2026-08-25T00:16:00+09:00",
        "portfolio_snapshot_date": "2026-08-24",
        "price_observation_dates": {"CTA": "2026-08-21"},
    }
    freshness = assess_execution_freshness(before_close, tickers=["CTA"])
    assert freshness["state"] == "FRESH"
    assert freshness["decision_market_time"].startswith("2026-08-24T11:16:00")
    assert freshness["latest_completed_session_date"] == "2026-08-21"
    assert freshness["portfolio_age_sessions"] == 0
    assert freshness["price_age_sessions"]["CTA"] == 0
    assert freshness["portfolio_observation_date"] == "2026-08-24"
    assert freshness["max_portfolio_age_sessions"] == 1
    assert freshness["max_price_age_sessions"] == 1
    assert freshness["price_observations"]["CTA"] == {
        "observation_date": "2026-08-21", "age_sessions": 0}

    after_monday_close = dict(before_close)
    after_monday_close["as_of_matrix"] = {
        **before_close["as_of_matrix"],
        "decision_generated_at": "2026-08-25T06:00:00+09:00",
    }
    freshness = assess_execution_freshness(after_monday_close, tickers=["CTA"])
    assert freshness["state"] == "FRESH"
    assert freshness["latest_completed_session_date"] == "2026-08-24"
    assert freshness["price_age_sessions"]["CTA"] == 1

    after_tuesday_close = dict(before_close)
    after_tuesday_close["as_of_matrix"] = {
        **before_close["as_of_matrix"],
        "decision_generated_at": "2026-08-26T06:00:00+09:00",
    }
    freshness = assess_execution_freshness(after_tuesday_close, tickers=["CTA"])
    assert freshness["state"] == "STALE_EXECUTION_INPUTS"
    assert freshness["latest_completed_session_date"] == "2026-08-25"
    assert freshness["price_age_sessions"]["CTA"] == 2
    assert freshness["stale_inputs"][0]["observation_date"] == "2026-08-21"


def test_execution_freshness_blocks_future_or_unfinished_authority_dates():
    future_portfolio = _context()
    future_portfolio["as_of_matrix"]["portfolio_snapshot_date"] = "2026-08-12"
    portfolio = assess_execution_freshness(future_portfolio, tickers=["QLD"])
    assert portfolio["state"] == "STALE_EXECUTION_INPUTS"
    assert any(
        row["input"] == "portfolio" and row["reason"] == "미래 기준일"
        for row in portfolio["stale_inputs"])

    unfinished_price = _context()
    unfinished_price["as_of_matrix"]["price_observation_dates"]["QLD"] = (
        "2026-08-11")
    price = assess_execution_freshness(unfinished_price, tickers=["QLD"])
    assert price["state"] == "STALE_EXECUTION_INPUTS"
    assert any(
        row["input"] == "price:QLD" and "미완료" in row["reason"]
        for row in price["stale_inputs"])
    assert price["deterministic_numbers_allowed"] is False


def test_latest_completed_session_handles_early_close():
    before = latest_completed_xnys_session("2026-11-28T02:30:00+09:00")
    after = latest_completed_xnys_session("2026-11-28T03:30:00+09:00")
    assert before["latest_completed_session_date"] == "2026-11-25"
    assert after["latest_completed_session_date"] == "2026-11-27"
    assert after["market_close_time"] == "13:00"


def test_stale_execution_inputs_emit_no_quantity():
    ctx = _context()
    ctx["as_of_matrix"]["portfolio_snapshot_date"] = "2026-08-06"
    out = plan_order(ctx, ticker="QLD", amount_krw=1_000_000,
                     funding_source="NEW_CONTRIBUTION")
    assert out["state"] == "STALE_EXECUTION_INPUTS"
    assert out["orders"] == []
    assert assess_execution_freshness(ctx, tickers=["QLD"])["deterministic_numbers_allowed"] is False
    assert out["execution_freshness"]["stale_inputs"]


def test_successful_quantity_plan_preserves_freshness_evidence():
    out = plan_order(
        _context(), ticker="QLD", amount_krw=1_000_000,
        funding_source="NEW_CONTRIBUTION",
        cost_overrides={"costs_configured": True},
    )
    freshness = out["execution_freshness"]
    assert freshness["state"] == "FRESH"
    assert freshness["deterministic_numbers_allowed"] is True
    assert freshness["portfolio_observation_date"] == "2026-08-11"
    assert freshness["price_observations"]["QLD"] == {
        "observation_date": "2026-08-10", "age_sessions": 0}


def test_alternative_comparison_fail_closed_removes_partial_quantities():
    ctx = _context()
    ctx["as_of_matrix"]["price_observation_dates"]["QQQM"] = "2026-08-06"
    out = compare_paired_rebalance(
        ctx, source_ticker="QLD", source_target_weight_pct=20,
        destination_tickers=["CTA", "QQQM"],
        cost_overrides={"costs_configured": True})
    assert out["state"] == "STALE_EXECUTION_INPUTS"
    assert out["orders"] == []
    assert all("buy_quantity" not in row for row in out["alternatives"])
    assert any(item["input"] == "price:QQQM"
               for item in out["execution_freshness"]["stale_inputs"])


def test_alternative_comparison_success_preserves_all_price_evidence():
    out = compare_paired_rebalance(
        _context(), source_ticker="QLD", source_target_weight_pct=20,
        destination_tickers=["CTA", "QQQM"],
        cost_overrides={"costs_configured": True})
    assert out["state"] == "REVIEW_REQUIRED_ALTERNATIVE_COMPARISON"
    assert out["execution_freshness"]["state"] == "FRESH"
    assert set(out["execution_freshness"]["price_observations"]) == {
        "QLD", "CTA", "QQQM"}
    assert validate_execution_plan_identity(out)["valid"] is True


def test_contribution_ignores_unused_parking_ticker_but_checks_allocated_assets():
    ctx = _context(
        market_values={"RSSB": 1000.0, "EDV": 500.0, "SGOV": 0.0},
        prices={"RSSB": 50.0, "EDV": 50.0},
        bands={
            "RSSB": {"min_pct": 15.0, "target_pct": 20.0, "max_pct": 24.0},
            "EDV": {"min_pct": 7.0, "target_pct": 10.0, "max_pct": 12.0},
        },
        momentum_rank=["RSSB", "EDV"],
        strategy_controls={"parking_ticker": "SGOV", "contribution_park_pct": 0.0},
    )
    ctx["as_of_matrix"]["price_observation_dates"] = {
        "RSSB": "2026-08-10", "EDV": "2026-08-10"}
    out = plan_contribution(ctx, amount_krw=1_000_000,
                            cost_overrides={"costs_configured": True})
    assert out["state"] == "READY_PLAN"
    assert out["orders"]
    assert all(order["ticker"] != "SGOV" for order in out["orders"])

    ctx["as_of_matrix"]["price_observation_dates"]["RSSB"] = "2026-08-06"
    stale = plan_contribution(ctx, amount_krw=1_000_000,
                              cost_overrides={"costs_configured": True})
    assert stale["state"] == "STALE_EXECUTION_INPUTS"
    assert stale["orders"] == []
    assert any(item["input"] == "price:RSSB"
               for item in stale["execution_freshness"]["stale_inputs"])


def test_plan_identity_is_reproducible_and_bound_to_asof():
    ctx = _context()
    one = finalize_execution_plan({"state": "REVIEW", "quantity": 2}, ctx)
    two = finalize_execution_plan({"quantity": 2, "state": "REVIEW"}, ctx)
    assert one["plan_id"] == two["plan_id"]
    assert one["plan_hash"] == two["plan_hash"]
    assert validate_execution_plan_identity(one)["valid"] is True
    tampered = dict(one)
    tampered["quantity"] = 3
    assert validate_execution_plan_identity(tampered)["valid"] is False


def test_trade_session_continues_related_followup_and_parses_new_intents():
    first, session = resolve_trade_session("M1 전환에 신규자금 100만원 넣으면 부족액은?")
    assert first["kind"] == "M1_TRANSITION"
    follow, next_session = resolve_trade_session("그럼 부족액만 다시 알려줘", previous=session)
    assert follow["trade_session_id"] == session["session_id"]
    assert next_session["turn_count"] == 2
    assert parse_trade_intent("MDD -20% 딥바이 시나리오에 100만원")["kind"] == "DEEP_BUY_SCENARIO"
    m1_compare = parse_trade_intent(
        "M1에서 RSSY 우선안과 CTA 브리지안을 같은 조건으로 비교해줘")
    assert m1_compare["kind"] == "M1_TRANSITION"
    assert m1_compare["bridge_source_tickers"] == ["RSSY", "CTA"]

    paired, paired_session = resolve_trade_session(
        "QLD 비중을 25%까지 줄이고 그 매도금으로 CTA를 매수해")
    compared, _ = resolve_trade_session(
        "그럼 CTA 대신 QQQM을 사면 차이가 뭐야?", previous=paired_session)
    assert paired["destination_ticker"] == "CTA"
    assert compared["kind"] == "PAIRED_REBALANCE"
    assert compared["source_ticker"] == "QLD"
    assert compared["target_weight_pct"] == 25
    assert compared["destination_ticker"] == "CTA"
    assert compared["comparison_destination_ticker"] == "QQQM"
    assert compared["confidence"] == "session"


def test_deep_buy_natural_language_binds_scout_and_confirmation_to_plan():
    text = "QQQ MDD -20%이고 QQQM 선발대는 이미 체결했어. 20일선 3거래일 안착 확인, 가용자금 100만원"
    intent = parse_trade_intent(text)
    assert intent["qqq_mdd_pct"] == -20
    assert intent["available_capital_krw"] == 1_000_000
    assert intent["scout_executed"] is True
    assert intent["sma20_confirmed"] is True
    out = plan_deep_buy_scenario(
        _context(), qqq_mdd_pct=intent["qqq_mdd_pct"],
        available_capital_krw=intent["available_capital_krw"],
        scout_executed=intent["scout_executed"],
        sma20_confirmed=intent["sma20_confirmed"],
        cost_overrides={"costs_configured": True, "commission_bps": 7.0,
                        "minimum_commission_usd": 0.0, "fx_spread_bps": 7.5})
    assert out["scenario_assumptions"]["qqq_mdd_pct"] == -20
    assert out["scenario_assumptions"]["sma20_confirmed"] is True
    assert out["directive"]["actions"][0]["ticker"] == "QLD"
    assert out["directive"]["actions"][0]["funding_fraction"] == 0.3
    assert out["capital_basis"] == "FIXED_APPROVED_AMMO_SNAPSHOT"
    assert out["cycle_id"] == "ammo_test_cycle"
    assert out["tranche_budget_usd"] == 300.0
    assert out["requested_supplemental_capital_krw"] == 1_000_000
    assert out["supplemental_capital_included_in_denominator"] is False


def test_m1_and_deep_buy_are_review_only_and_have_plan_identity():
    costs = {"costs_configured": True, "commission_bps": 7.0,
             "minimum_commission_usd": 0.0, "fx_spread_bps": 7.5}
    m1 = plan_m1_transition(_context(), new_capital_krw=1_000_000,
                            cost_overrides=costs)
    deep = plan_deep_buy_scenario(_context(), qqq_mdd_pct=-20,
                                  available_capital_krw=1_000_000,
                                  cost_overrides=costs)
    assert m1["review_only"] and not m1["orders_enabled"]
    assert m1["plan_id"].startswith("plan_")
    assert deep["review_only"] and not deep["orders_enabled"]
    assert deep["plan_id"].startswith("plan_")


def test_deep_buy_without_approved_ammo_snapshot_blocks_quantity():
    ctx = _context()
    ctx["deep_buy_ammo"] = None
    out = plan_deep_buy_scenario(
        ctx, qqq_mdd_pct=-20, available_capital_krw=1_000_000,
        cost_overrides={"costs_configured": True},
    )
    assert out["state"] == "NEEDS_AMMO_SNAPSHOT"
    assert out["orders"] == []
    assert out["quantity_evidence"]["status"] == "UNAVAILABLE"


def test_deep_buy_stages_keep_same_cycle_and_snapshot_hash():
    ctx = _context()
    scout = plan_deep_buy_scenario(ctx, qqq_mdd_pct=-20)
    main1 = plan_deep_buy_scenario(
        ctx, qqq_mdd_pct=-20, scout_executed=True, sma20_confirmed=True)
    assert scout["cycle_id"] == main1["cycle_id"] == "ammo_test_cycle"
    assert scout["ammo_snapshot_hash"] == main1["ammo_snapshot_hash"]
    assert scout["tranche_budget_usd"] == 400.0
    assert main1["tranche_budget_usd"] == 300.0


def test_m1_stale_price_keeps_price_independent_transition_priorities():
    ctx = _context(
        built_at="2026-08-26T06:00:00+09:00",
        market_values={
            "CTA": 850.0, "QQQM": 0.0, "QLD": 2900.0,
            "RSSY": 1200.0, "RSSB": 1500.0, "EDV": 700.0,
            "GDE": 800.0, "AVUV": 800.0, "KMLM": 600.0,
            "ISRG": 200.0, "CRWD": 200.0, "NVDA": 100.0,
        },
        satellite_theme_by_ticker={
            "ISRG": "HEALTHCARE_ROBOTICS",
            "CRWD": "CLOUD_CYBERSECURITY",
            "NVDA": "AI_PLATFORM_INFRA",
        },
    )
    ctx["as_of_matrix"] = {
        "decision_generated_at": "2026-08-26T06:00:00+09:00",
        "portfolio_snapshot_date": "2026-08-25",
        "price_observation_dates": {"CTA": "2026-08-21", "QQQM": "2026-08-21"},
    }
    out = plan_m1_transition(ctx, new_capital_krw=1_000_000)
    assert out["state"] == "STALE_EXECUTION_INPUTS"
    assert out["orders"] == []
    priorities = out["portfolio_transition_priorities"]
    assert priorities["execution_price_independent"] is True
    assert priorities["selected_CTA_bridge_is_highest_priority"] is False
    assert [row["ticker"] for row in priorities["immediate_hard_cap_actions"]] == [
        "RSSY"]
    assert out["integrated_growth_bucket"]["after_pct"] is None
    assert out["integrated_growth_bucket"]["quantity_status"] == "UNAVAILABLE"
    assert out["quantity_evidence"]["price_independent_structure_preserved"] is True


def test_m1_settled_cash_is_explicit_and_separate_from_fifo():
    costs = {"costs_configured": True, "commission_bps": 7.0,
             "minimum_commission_usd": 0.0, "fx_spread_bps": 7.5}
    without_cash = plan_m1_transition(
        _context(), new_capital_krw=0, include_settled_cash=False,
        cost_overrides=costs)
    with_cash = plan_m1_transition(
        _context(), new_capital_krw=0, include_settled_cash=True,
        cost_overrides=costs)
    assert without_cash["existing_settled_cash_usd"] == 0
    assert with_cash["existing_settled_cash_usd"] == 200
    assert with_cash["funding_available_usd"] == (
        without_cash["funding_available_usd"] + 200)
    assert with_cash["quantity_evidence"]["status"] == "COMPLETE"
    assert with_cash["tax_basis_evidence"]["status"] == "UNAVAILABLE"
    assert with_cash["quantity_evidence"]["tax_basis_required_for_quantity"] is False


def test_m1_uses_integrated_growth_bucket_and_exposes_true_cash_use():
    costs = {"costs_configured": True, "commission_bps": 7.0,
             "minimum_commission_usd": 0.0, "fx_spread_bps": 7.5}
    ctx = _context(
        total_value_usd=10_000.0,
        cash_usd=200.0,
        cash_accounting_usd=200.0,
        market_values={
            "CTA": 800.0, "QQQM": 0.0, "QLD": 2900.0,
            "RSSY": 1200.0, "RSSB": 1500.0, "EDV": 700.0,
            "GDE": 800.0, "AVUV": 800.0, "KMLM": 600.0,
            "ISRG": 200.0, "CRWD": 200.0, "NVDA": 100.0,
        },
        satellite_theme_by_ticker={
            "ISRG": "HEALTHCARE_ROBOTICS",
            "CRWD": "CLOUD_CYBERSECURITY",
            "NVDA": "AI_PLATFORM_INFRA",
        },
        prices={"CTA": 25.0, "QQQM": 100.0, "QLD": 100.0,
                "RSSY": 25.0},
    )
    ctx["as_of_matrix"]["price_observation_dates"]["RSSY"] = "2026-08-10"
    out = plan_m1_transition(
        ctx, include_settled_cash=True, cost_overrides=costs)
    bucket = out["integrated_growth_bucket"]
    assert out["kind"] == "M1_TRANSITION"
    assert bucket["before_pct"] == 5.0
    assert bucket["transition_floor_pct"] == 8.0
    assert bucket["satellite_theme_evidence_before"] == "AVAILABLE"
    assert bucket["satellite_theme_evidence_after"] == "AVAILABLE"
    assert bucket["unclassified_satellite_tickers_before"] == []
    assert bucket["unclassified_satellite_tickers_after"] == []
    assert bucket["satellite_theme_weights_before_pct"] == {
        "AI_PLATFORM_INFRA": 1.0,
        "CLOUD_CYBERSECURITY": 2.0,
        "HEALTHCARE_ROBOTICS": 2.0,
    }
    assert set(bucket["satellite_theme_weights_after_pct"]) == {
        "AI_PLATFORM_INFRA", "CLOUD_CYBERSECURITY", "HEALTHCARE_ROBOTICS"
    }
    assert bucket["required_QQQM_quantity"] == 3
    assert out["post_trade_weights"]["QQQM_plus_satellite_pct"] == bucket["after_pct"]
    assert out["settled_cash_selected_for_funding"] is True
    assert out["settled_cash_used"] is True
    assert out["settled_cash_used_usd"] > 0
    assert out["post_trade_cash_usd"] >= 0
    priorities = out["portfolio_transition_priorities"]
    assert priorities["selected_CTA_bridge_is_highest_priority"] is False
    assert priorities["selected_bridge"] == "RSSY_TO_INTEGRATED_GROWTH_BUCKET"
    assert priorities["selected_bridge_is_highest_priority"] is True
    assert out["selected_bridge_ticker"] == "RSSY"
    assert out["orders"][0]["ticker"] == "RSSY"
    assert [row["ticker"] for row in priorities["structural_hard_cap_breaches"]] == [
        "RSSY", "RSSB"]
    assert [row["ticker"] for row in priorities["immediate_hard_cap_actions"]] == ["RSSY"]
    assert [row["ticker"] for row in priorities["watched_hard_cap_breaches"]] == ["RSSB"]
    assert "현재 비중" in priorities["classification_contract"]["structural_hard_cap_breaches"]


def test_m1_compares_policy_first_and_cta_bridge_on_one_fresh_plan():
    costs = {"costs_configured": True, "commission_bps": 7.0,
             "minimum_commission_usd": 0.0, "fx_spread_bps": 7.5}
    ctx = _context(
        market_values={"CTA": 800.0, "QQQM": 0.0, "QLD": 2900.0,
                       "RSSY": 1200.0, "RSSB": 1500.0, "EDV": 700.0,
                       "GDE": 800.0, "AVUV": 800.0, "KMLM": 600.0,
                       "ISRG": 200.0, "CRWD": 200.0, "NVDA": 100.0},
        prices={"CTA": 25.0, "QQQM": 100.0, "QLD": 100.0,
                "RSSY": 25.0},
        satellite_theme_by_ticker={
            "ISRG": "HEALTHCARE_ROBOTICS",
            "CRWD": "CLOUD_CYBERSECURITY",
            "NVDA": "AI_PLATFORM_INFRA",
        },
    )
    ctx["as_of_matrix"]["price_observation_dates"]["RSSY"] = "2026-08-10"
    out = plan_m1_transition(
        ctx, bridge_source_tickers=["RSSY", "CTA"],
        cost_overrides=costs)
    assert out["selected_bridge"] == "RSSY_TO_INTEGRATED_GROWTH_BUCKET"
    assert [row["source_ticker"] for row in out["bridge_alternatives"]] == [
        "RSSY", "CTA"]
    assert out["bridge_alternatives"][0]["priority_class"] == (
        "IMMEDIATE_HARD_CAP_ACTION")
    assert out["execution_freshness"]["state"] == "FRESH"
    assert set(out["execution_freshness"]["price_observations"]) == {
        "RSSY", "CTA", "QQQM"}
    assert validate_execution_plan_identity(out)["valid"] is True


def test_m1_unused_cta_price_does_not_block_policy_first_plan():
    ctx = _context(
        market_values={"CTA": 800.0, "QQQM": 0.0, "QLD": 2900.0,
                       "RSSY": 1200.0, "RSSB": 1500.0, "EDV": 700.0,
                       "GDE": 800.0, "AVUV": 800.0, "KMLM": 600.0,
                       "ISRG": 200.0, "CRWD": 200.0, "NVDA": 100.0},
        prices={"CTA": 25.0, "QQQM": 100.0, "QLD": 100.0,
                "RSSY": 25.0},
        satellite_theme_by_ticker={
            "ISRG": "HEALTHCARE_ROBOTICS",
            "CRWD": "CLOUD_CYBERSECURITY",
            "NVDA": "AI_PLATFORM_INFRA",
        },
    )
    ctx["as_of_matrix"]["price_observation_dates"].update({
        "RSSY": "2026-08-10", "CTA": "2026-08-06"})
    selected_only = plan_m1_transition(ctx)
    assert selected_only["state"] != "STALE_EXECUTION_INPUTS"
    assert set(selected_only["execution_freshness"]["price_observations"]) == {
        "RSSY", "QQQM"}

    comparison = plan_m1_transition(
        ctx, bridge_source_tickers=["RSSY", "CTA"])
    assert comparison["state"] == "STALE_EXECUTION_INPUTS"
    assert any(row["input"] == "price:CTA"
               for row in comparison["execution_freshness"]["stale_inputs"])


def test_paired_destination_alignment_covers_permanent_core_and_growth_bucket():
    costs = {"costs_configured": True, "commission_bps": 7.0,
             "minimum_commission_usd": 0.0, "fx_spread_bps": 7.5}
    cta = plan_paired_rebalance(
        _context(), source_ticker="QLD", source_target_weight_pct=20,
        destination_ticker="CTA", cost_overrides=costs)
    destination = cta["policy_assessment"]["destination"]
    assert destination["destination_leg"] == "DIVERGENT_HARD_CAP"
    assert destination["destination_limits"]["hard_cap_pct"] == 8.0
    assert cta["state"] == "REVIEW_REQUIRED_TRANSITION_CONFLICT"

    qqqm = plan_paired_rebalance(
        _context(market_values={"CTA": 800.0, "QQQM": 0.0, "QLD": 2500.0,
                                "ISRG": 500.0}),
        source_ticker="QLD", source_target_weight_pct=20,
        destination_ticker="QQQM", cost_overrides=costs)
    assert qqqm["integrated_growth_bucket"]["after_pct"] > 5.0
    assert qqqm["policy_assessment"]["destination"]["destination_leg"] != "UNASSESSED"


def test_m1_rejects_invalid_cash_ledger():
    ctx = _context(cash_reconciliation={
        "settlement_ready": False,
        "status": "INVALID_LEDGER",
        "confirmation_source": "MIGRATED_REFERENCE",
        "human_confirmed": False,
        "accounting_ready": True,
        "reconciliation_date": "2026-08-24",
        "observed_at": "2026-08-24T05:04:36+09:00",
    })
    out = plan_m1_transition(ctx, include_settled_cash=True)
    assert out["state"] == "BLOCKED_CASH"
    assert out["orders"] == []
    assert out["settled_cash_requested_for_funding"] is True
    assert out["settled_cash_selected_for_funding"] is False
    assert out["settled_cash_usable_usd"] == 0
    assert out["cash_evidence"]["status"] == "INVALID_LEDGER"
    assert out["cash_evidence"]["recovery"]["required_only_when_using_existing_cash"] is True
    assert out["cash_evidence"]["recovery"]["alternative_action"] == (
        "RECALCULATE_WITHOUT_SETTLED_CASH")


def test_m1_uses_valid_ledger_even_when_reference_was_migrated():
    ctx = _context(
        cash_usd=1940.41,
        cash_reconciliation={
            "status": "LEDGER_AUTHORITY",
            "settlement_ready": True,
            "accounting_ready": True,
            "available_cash_usd": 1940.41,
            "reference_status": "REFERENCE_MIGRATED",
            "confirmation_source": "MIGRATED_REFERENCE",
            "human_confirmed": False,
        },
    )
    out = plan_m1_transition(ctx, include_settled_cash=True)
    assert out["state"] != "BLOCKED_CASH"
    assert out["settled_cash_selected_for_funding"] is True
    assert out["settled_cash_available_usd"] == 1940.41
