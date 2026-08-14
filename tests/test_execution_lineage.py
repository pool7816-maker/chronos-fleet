from analyzers.execution_lineage import (
    assess_execution_freshness,
    finalize_execution_plan,
    trading_sessions_after,
    validate_execution_plan_identity,
)
from analyzers.execution_planner import (
    compare_paired_rebalance,
    parse_trade_intent,
    plan_contribution,
    plan_deep_buy_scenario,
    plan_m1_transition,
    plan_order,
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
    }
    base.update(overrides)
    return base


def test_xnys_age_excludes_weekend_and_us_holiday():
    assert trading_sessions_after("2026-07-02", "2026-07-06") == 1
    assert trading_sessions_after("2026-08-07", "2026-08-09") == 0


def test_stale_execution_inputs_emit_no_quantity():
    ctx = _context()
    ctx["as_of_matrix"]["portfolio_snapshot_date"] = "2026-08-06"
    out = plan_order(ctx, ticker="QLD", amount_krw=1_000_000,
                     funding_source="NEW_CONTRIBUTION")
    assert out["state"] == "STALE_EXECUTION_INPUTS"
    assert out["orders"] == []
    assert assess_execution_freshness(ctx, tickers=["QLD"])["deterministic_numbers_allowed"] is False
    assert out["execution_freshness"]["stale_inputs"]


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
    assert out["capital_basis"] == "INITIAL_DEEP_BUY_CAPITAL"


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


def test_m1_rejects_unreconciled_settled_cash():
    ctx = _context(cash_reconciliation={"settlement_ready": False})
    out = plan_m1_transition(ctx, include_settled_cash=True)
    assert out["state"] == "BLOCKED_CASH"
    assert out["orders"] == []
