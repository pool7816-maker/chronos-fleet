from analyzers.execution_planner import (
    parse_krw_amount,
    parse_trade_intent,
    plan_contribution,
    plan_order,
)


def _context(**overrides):
    base = {
        "portfolio_status": {"usable_for_actions": True},
        "actions_usable": True,
        "data_quality": {"level": "ok"},
        "priority": 4,
        "fx_rate": 1400.0,
        "fx_asof": "2026-07-29",
        "cash_usd": 1000.0,
        "total_value_usd": 10_000.0,
        "market_values": {"QLD": 2500.0, "RSSB": 1500.0, "KMLM": 1000.0,
                          "CTA": 1000.0, "SGOV": 3000.0},
        "prices": {"QLD": 100.0, "RSSB": 50.0, "KMLM": 40.0, "CTA": 25.0},
        "price_asof": {"QLD": "2026-07-29", "RSSB": "2026-07-29",
                       "KMLM": "2026-07-29", "CTA": "2026-07-29"},
        "bands": {
            "QLD": {"min_pct": 15.0, "target_pct": 20.0, "max_pct": 38.0},
            "RSSB": {"min_pct": 16.0, "target_pct": 20.0, "max_pct": 24.0},
            "KMLM": {"min_pct": 7.0, "target_pct": 10.0, "max_pct": 14.0},
            "CTA": {"min_pct": 7.0, "target_pct": 10.0, "max_pct": 14.0},
        },
        "accumulation_split": {
            "available": True,
            "rank1": {"ticker": "KMLM", "pct": 0.7},
            "rank2": {"ticker": "CTA", "pct": 0.3},
        },
        "momentum_rank": ["KMLM", "CTA", "QLD"],
    }
    base.update(overrides)
    return base


def _costs():
    return {"costs_configured": True, "commission_bps": 10.0,
            "minimum_commission_usd": 0.0, "fx_spread_bps": 0.0}


def test_parse_korean_amounts_and_intent():
    assert parse_krw_amount("100만원 넣을게") == 1_000_000
    assert parse_krw_amount("1.5억원") == 150_000_000
    assert parse_krw_amount("1,000,000원") == 1_000_000
    out = parse_trade_intent("QLD 100만원 사려고 하는데 어때?")
    assert out["kind"] == "ORDER"
    assert out["ticker"] == "QLD"
    assert out["amount_krw"] == 1_000_000
    assert out["funding_source"] == "UNSPECIFIED"
    out = parse_trade_intent("월 적립금 100만원 어떻게 넣을까?")
    assert out["kind"] == "CONTRIBUTION"
    assert out["funding_source"] == "NEW_CONTRIBUTION"
    out = parse_trade_intent("QLD 100만원을 95달러 지정가로 새 돈으로 매수")
    assert out["limit_price_usd"] == 95.0
    assert out["funding_source"] == "NEW_CONTRIBUTION"


def test_blocked_data_never_emits_quantities():
    ctx = _context(data_quality={"level": "blocked", "label": "MOVE stale"})
    order = plan_order(ctx, ticker="QLD", amount_krw=1_000_000)
    contribution = plan_contribution(ctx, amount_krw=1_000_000)
    assert order["state"] == contribution["state"] == "BLOCKED_DATA"
    assert order["orders"] == contribution["orders"] == []
    assert order["executable"] is contribution["executable"] is False


def test_order_applies_integer_quantity_fee_and_hard_cap():
    ctx = _context()
    out = plan_order(
        ctx, ticker="QLD", amount_krw=1_000_000,
        funding_source="NEW_CONTRIBUTION", cost_overrides=_costs())
    assert out["state"] == "READY_PLAN"
    assert isinstance(out["quantity"], int)
    assert out["quantity"] == 7
    assert out["commission_usd"] == 0.7
    assert out["weight_after_pct"] <= 38.0


def test_order_without_funding_source_is_not_executable():
    out = plan_order(
        _context(), ticker="QLD", amount_krw=1_000_000,
        funding_source="UNSPECIFIED", cost_overrides=_costs())
    assert out["state"] == "NEEDS_FUNDING_SOURCE"
    assert out["quantity"] > 0
    assert out["executable"] is False
    assert out["required_usd"] > 0
    assert out["cash_shortfall_usd"] == 0
    assert "PAIRED_SELL" in out["funding_options"]


def test_paired_sell_needs_target_and_does_not_invent_post_exposure():
    out = plan_order(
        _context(), ticker="QLD", amount_krw=1_000_000,
        funding_source="PAIRED_SELL", cost_overrides=_costs())
    assert out["state"] == "NEEDS_FUNDING_SOURCE"
    assert out["executable"] is False
    assert out["paired_trade_usd"] == out["total_cost_usd"]
    assert out["post_exposure"]["available"] is False


def test_contribution_fills_band_step0_before_70_30():
    out = plan_contribution(
        _context(), amount_krw=1_000_000, cost_overrides=_costs())
    assert out["state"] == "READY_PLAN"
    assert out["orders"]
    assert out["orders"][0]["ticker"] == "RSSB"
    assert out["orders"][0]["stage"] == "STEP0_BAND"
    assert all(isinstance(order["quantity"], int) for order in out["orders"])


def test_contribution_uses_70_30_when_no_band_deficit():
    ctx = _context(
        market_values={"QLD": 2500.0, "RSSB": 2000.0, "KMLM": 1000.0,
                       "CTA": 1000.0, "SGOV": 2500.0},
    )
    out = plan_contribution(ctx, amount_krw=1_000_000, cost_overrides=_costs())
    tickers = [o["ticker"] for o in out["orders"]]
    assert tickers[:2] == ["KMLM", "CTA"]
    assert all(o["stage"] == "STEP1_70_30" for o in out["orders"])


def test_costs_unconfigured_keeps_plan_non_executable():
    out = plan_order(
        _context(), ticker="QLD", amount_krw=1_000_000,
        funding_source="NEW_CONTRIBUTION")
    assert out["state"] == "REVIEW_REQUIRED_COSTS"
    assert out["quantity"] > 0
    assert out["executable"] is False
