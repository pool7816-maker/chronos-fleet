from datetime import datetime, timedelta, timezone

from analyzers.ask_safety import (
    apply_global_trade_guard,
    blocked_trade_reply,
    context_refresh_required,
    plan_for_ai,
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
