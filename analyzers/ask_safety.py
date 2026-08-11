# ══════════════════════════════════════════════════════════════════════
# analyzers/ask_safety.py — Phase 36 ASK 공급자 공통 안전 경계
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
from datetime import datetime, timedelta


def context_refresh_required(
    cached_fingerprint: str | None,
    built_at: datetime | None,
    current_fingerprint: str,
    *,
    ttl_minutes: int,
    now: datetime | None = None,
) -> tuple[bool, str]:
    """컨텍스트 재생성 여부와 사유를 결정하는 순수 함수."""
    now = now or datetime.now().astimezone()
    if not cached_fingerprint or built_at is None:
        return True, "initial"
    if cached_fingerprint != current_fingerprint:
        return True, "source_changed"
    if now - built_at >= timedelta(minutes=max(1, int(ttl_minutes))):
        return True, "ttl_expired"
    return False, "fresh"


def plan_for_ai(plan: dict) -> str:
    """계산 결과 전체를 공급자 공통 JSON 컨텍스트로 직렬화."""
    return (
        "=== 로컬 결정론적 주문 계산 결과 (AI가 변경 금지) ===\n"
        + json.dumps(plan, ensure_ascii=False, sort_keys=True, default=str)
    )


def plan_markdown(plan: dict) -> str:
    """ASK 화면 최상단에 표시할 시스템 소유 결론."""
    state = plan.get("state", "UNKNOWN")
    reason = plan.get("reason", "")
    icon = "🚫" if state.startswith("BLOCKED") else (
        "⚠️" if state != "READY_PLAN" else "✅")
    lines = [
        f"{icon} **로컬 집행 판정: `{state}`**",
        f"- {reason}",
    ]
    if plan.get("kind") == "ORDER" and plan.get("quantity") is not None:
        lines.extend([
            f"- {plan.get('ticker')} 정수 수량: **{plan.get('quantity')}주** "
            f"(가격 ${plan.get('price_usd')}, 비용 ${plan.get('total_cost_usd')})",
            f"- 비중: {plan.get('weight_before_pct')}% → "
            f"{plan.get('weight_after_pct')}% / 실효 상한 {plan.get('effective_max_pct')}%",
            f"- 자금: {plan.get('funding_source')} / 필요 "
            f"${plan.get('required_usd')} / 보유현금 ${plan.get('cash_available_usd')} / "
            f"부족 ${plan.get('cash_shortfall_usd')}",
            f"- 선택지: {', '.join(plan.get('funding_options') or [])}",
        ])
    if plan.get("kind") == "PAIRED_REBALANCE" and plan.get("orders"):
        lines.extend([
            f"- 1차: {plan.get('source_ticker')} **{plan.get('sell_quantity')}주 매도** "
            f"· ${plan.get('sell_notional_usd')} · 수수료 ${plan.get('sell_commission_usd')}",
            f"- 2차: {plan.get('destination_ticker')} **{plan.get('buy_quantity')}주 매수** "
            f"· ${plan.get('buy_notional_usd')} · 수수료 ${plan.get('buy_commission_usd')}",
            f"- 비중: {plan.get('source_ticker')} "
            f"{plan.get('source_weight_before_pct')}% → {plan.get('source_weight_after_pct')}% / "
            f"{plan.get('destination_ticker')} "
            f"{plan.get('destination_weight_before_pct')}% → "
            f"{plan.get('destination_weight_after_pct')}%",
            f"- 즉시 수수료 ${plan.get('immediate_commission_usd')} · "
            f"향후 조건부 재매도까지 현재가 가정 ${plan.get('estimated_three_leg_commission_usd')}",
            f"- 전환 정렬: `{((plan.get('policy_assessment') or {}).get('overall_transition_alignment') or 'REVIEW')}`",
        ])
        tax = plan.get("tax_preview") or {}
        if tax:
            lines.append(
                f"- 가상 세금: `{tax.get('status')}` · 원화 실현손익 "
                f"{tax.get('realized_gain_krw') if tax.get('realized_gain_krw') is not None else '확인 필요'}원 · "
                f"추가 예상세액 {tax.get('estimated_incremental_tax_krw') if tax.get('estimated_incremental_tax_krw') is not None else '확인 필요'}원")
        if plan.get("settlement_confirmation_required"):
            lines.append("- 매도대금 재사용 가능 시점은 주문 직전 브로커 결제 규칙을 확인해야 합니다.")
    orders = plan.get("orders") or []
    if plan.get("kind") == "CONTRIBUTION" and orders:
        lines.append("- 계산 주문:")
        for order in orders:
            lines.append(
                f"  - {order.get('stage')} · {order.get('ticker')} "
                f"{order.get('quantity')}주 / ${order.get('total_cost_usd')}"
            )
        lines.append(f"- 미배분 현금: ${plan.get('unallocated_usd')}")
    if plan.get("conditional_only"):
        lines.append("- 위 수치는 조건부 검토값이며 현재 주문 지시가 아닙니다.")
    return "\n".join(lines)


def blocked_trade_reply(plan: dict) -> str:
    """차단된 주문 질문은 외부 AI를 호출하지 않고 결정론적으로 종결."""
    state = plan.get("state")
    if state == "BLOCKED_STRATEGY":
        recovery = (
            "현재 전략 해제 조건이 충족되어 action_items가 갱신되기 전에는 "
            "위험자산 신규 주문 수량을 만들지 않습니다. SGOV 파킹 또는 명시된 "
            "매도 지시만 별도로 검토합니다.")
    elif state == "BLOCKED_CASH":
        recovery = (
            "음수 현금·미수·증거금 또는 브로커 대사 차이를 해소하기 전에는 "
            "신규 주문 수량을 만들지 않습니다.")
    elif state == "BLOCKED_SNAPSHOT":
        recovery = "권위 보유 스냅샷을 다시 발행하기 전에는 주문 수량을 만들지 않습니다."
    elif state == "BLOCKED_JUDGE":
        recovery = (
            "실패한 판정이 정상화되어 action_items가 다시 발행되기 전에는 "
            "주문 수량을 만들지 않습니다.")
    else:
        recovery = (
            "신뢰도 게이트가 해제되기 전에는 주문 수량을 만들지 않습니다. "
            "다음 수집에서 critical 지표가 정상화되면 다시 계산합니다.")
    return (
        plan_markdown(plan)
        + "\n\n방향 신호와 주문 가능성은 별개입니다. " + recovery
    )


def apply_global_trade_guard(reply: str, planning_context: dict | None) -> str:
    """일반 질문에서도 데이터·전략 차단을 집행 지시로 오인하지 않게 고정."""
    dq = (planning_context or {}).get("data_quality") or {}
    if dq.get("level") == "blocked":
        return (
            "🚫 **시스템 강제 결론: 데이터 신뢰도 차단 중 — 신규 매수·매도 집행 보류**\n\n"
            f"{dq.get('label') or 'critical 데이터 stale'}\n\n"
            "아래 AI 설명은 분석 참고일 뿐이며 현재 집행 권한은 없습니다."
            "\n\n---\n\n" + str(reply))
    cash = (planning_context or {}).get("cash_usd")
    if isinstance(cash, (int, float)) and cash < -0.01:
        return (
            "🚫 **시스템 강제 결론: 음수 현금 원장 — 신규 매수 보류**\n\n"
            f"달러 현금 ${cash:,.2f}. 미수·증거금 또는 대사 오류를 먼저 "
            "확인해야 합니다.\n\n---\n\n" + str(reply))
    controls = (planning_context or {}).get("strategy_controls") or {}
    reasons = "; ".join(controls.get("reasons") or [])
    if controls.get("block_all_risk_buys"):
        return (
            "🚫 **시스템 강제 결론: 현행 전략상 위험자산 신규 매수 보류**\n\n"
            f"{reasons or '전략 방어 게이트 활성'}\n\n"
            "매도·SGOV 파킹은 현재 action_items와 로컬 계산 결과에 한해 "
            "검토할 수 있습니다.\n\n---\n\n" + str(reply))
    blocked = controls.get("blocked_buy_tickers") or []
    if blocked:
        return (
            f"⚠️ **시스템 전략 제한: {', '.join(blocked)} 신규 매수 보류**\n\n"
            f"{reasons or '종목별 전략 게이트 활성'}\n\n"
            "아래 설명은 분석 참고이며 해당 종목의 신규 매수 권한이 아닙니다."
            "\n\n---\n\n" + str(reply))
    return reply
