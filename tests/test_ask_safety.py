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


def test_global_guard_overrides_ai_when_strategy_blocks_risk_buys():
    text = apply_global_trade_guard(
        "QLD 매수를 검토하세요",
        {"data_quality": {"level": "ok"}, "strategy_controls": {
            "block_all_risk_buys": True,
            "reasons": ["Crisis Type 3"],
        }},
    )
    assert "현행 전략상 위험자산 신규 매수 보류" in text
    assert "Crisis Type 3" in text
    assert text.endswith("QLD 매수를 검토하세요")


def test_blocked_strategy_reply_explains_strategy_release_not_data_refresh():
    text = blocked_trade_reply({
        "kind": "ORDER", "state": "BLOCKED_STRATEGY",
        "reason": "Crisis Type 3", "orders": [], "conditional_only": True,
    })
    assert "전략 해제 조건" in text
    assert "critical 지표가 정상화" not in text


def test_global_guard_warns_ticker_specific_strategy_block():
    text = apply_global_trade_guard(
        "시장 상황을 분석합니다.",
        {"data_quality": {"level": "ok"}, "strategy_controls": {
            "block_all_risk_buys": False,
            "blocked_buy_tickers": ["QLD"],
            "reasons": ["§4-2 SKEW 다이버전스"],
        }},
    )
    assert "QLD 신규 매수 보류" in text
    assert "§4-2" in text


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
