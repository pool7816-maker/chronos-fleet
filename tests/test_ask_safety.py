from datetime import datetime, timedelta, timezone

from analyzers.ask_safety import (
    apply_global_trade_guard,
    blocked_trade_reply,
    context_refresh_required,
    plan_for_ai,
    plan_markdown,
)


def test_context_refreshes_on_source_change_or_ttl():
    now = datetime(2026, 7, 29, 15, 0, tzinfo=timezone.utc)
    assert context_refresh_required(None, None, "a", ttl_minutes=15, now=now) == (
        True, "initial")
    assert context_refresh_required(
        "a", now - timedelta(minutes=1), "b", ttl_minutes=15, now=now
    ) == (True, "source_changed")
    assert context_refresh_required(
        "a", now - timedelta(minutes=15), "a", ttl_minutes=15, now=now
    ) == (True, "ttl_expired")
    assert context_refresh_required(
        "a", now - timedelta(minutes=14), "a", ttl_minutes=15, now=now
    ) == (False, "fresh")


def test_blocked_trade_reply_never_contains_order_quantity():
    plan = {
        "kind": "ORDER", "state": "BLOCKED_DATA", "reason": "MOVE stale",
        "orders": [], "conditional_only": True,
    }
    text = blocked_trade_reply(plan)
    assert "BLOCKED_DATA" in text
    assert "주문 수량을 만들지 않습니다" in text


def test_global_guard_makes_blocked_verdict_dominant():
    text = apply_global_trade_guard(
        "QLD 매수를 고려할 수 있습니다.",
        {"data_quality": {"level": "blocked", "label": "MOVE stale"}},
    )
    assert text.startswith("🚫 **시스템 강제 결론")
    assert "집행 권한은 없습니다" in text


def test_global_guard_makes_strategy_and_negative_cash_dominant():
    strategy = apply_global_trade_guard(
        "QLD 매수를 고려할 수 있습니다.",
        {"data_quality": {"level": "ok"}, "strategy_controls": {
            "block_all_risk_buys": True, "reasons": ["Crisis Type 3"]}},
    )
    assert strategy.startswith("🚫 **시스템 강제 결론")
    assert "Crisis Type 3" in strategy

    cash = apply_global_trade_guard(
        "신규 매수", {"data_quality": {"level": "ok"}, "cash_usd": -10.0})
    assert "음수 현금" in cash


def test_plan_for_ai_preserves_full_funding_fields():
    plan = {
        "state": "NEEDS_FUNDING_SOURCE",
        "required_usd": 1000,
        "cash_shortfall_usd": 900,
        "funding_options": ["NEW_CONTRIBUTION", "PAIRED_SELL"],
    }
    text = plan_for_ai(plan)
    assert '"required_usd": 1000' in text
    assert '"cash_shortfall_usd": 900' in text
    assert "PAIRED_SELL" in text


def test_paired_plan_markdown_survives_provider_failure_as_local_conclusion():
    text = plan_markdown({
        "kind": "PAIRED_REBALANCE",
        "state": "REVIEW_REQUIRED_TRANSITION_CONFLICT",
        "reason": "CTA 신규매수는 adaptive 목적지와 비정렬",
        "source_ticker": "QLD", "destination_ticker": "CTA",
        "sell_quantity": 3, "sell_notional_usd": 450,
        "sell_commission_usd": 0.32,
        "buy_quantity": 10, "buy_notional_usd": 440,
        "buy_commission_usd": 0.31,
        "source_weight_before_pct": 26.4, "source_weight_after_pct": 24.9,
        "destination_weight_before_pct": 7.7,
        "destination_weight_after_pct": 8.4,
        "immediate_commission_usd": 0.63,
        "estimated_three_leg_commission_usd": 0.94,
        "policy_assessment": {"overall_transition_alignment": "DIVERGENT"},
        "tax_preview": {
            "status": "COMPLETE", "realized_gain_krw": 120_000,
            "estimated_incremental_tax_krw": None,
            "annual_estimate_after_status": "PARTIAL_INTERNAL_ESTIMATE",
        },
        "portfolio_asof": "2026-08-09",
        "source_price_asof": "2026-08-10",
        "destination_price_asof": "2026-08-10",
        "settlement_confirmation_required": True,
        "orders": [{"action": "SELL"}, {"action": "BUY"}],
        "conditional_only": True,
    })
    assert "REVIEW_REQUIRED_TRANSITION_CONFLICT" in text
    assert "QLD **3주 매도**" in text
    assert "CTA **10주 매수**" in text
    assert "DIVERGENT" in text
    assert "CTA에 다시 넣는 조합은 보류합니다" in text
    assert "추가 예상세액 계산 보류" in text
    assert "확인 필요원" not in text
    assert "스프레드·슬리피지" in text
    assert "2026-08-09" in text
    assert "현재 주문 지시가 아닙니다" in text
