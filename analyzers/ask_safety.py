# ══════════════════════════════════════════════════════════════════════
# analyzers/ask_safety.py — Phase 36 ASK 공급자 공통 안전 경계
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
from datetime import datetime, timedelta


def _display_number(value, digits: int = 2) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    rendered = f"{number:,.{digits}f}"
    return rendered.rstrip("0").rstrip(".")


def _display_krw(value) -> str:
    try:
        return f"₩{float(value):,.0f}"
    except (TypeError, ValueError):
        return "계산 보류"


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


_LEGACY_PLAN_CONTEXT_MARKER = "=== 로컬 결정론적 주문 계산 결과 (AI가 변경 금지) ==="


def sanitize_provider_history(messages: list[dict] | None) -> list[dict]:
    """구버전이 패킷 검증 전에 저장한 수량 계획 이력이 있으면 세션을 비운다."""
    history = [dict(item) for item in (messages or [])]
    if any(
        _LEGACY_PLAN_CONTEXT_MARKER in str(item.get("content") or "")
        for item in history
    ):
        return []
    return history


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
        assessment = plan.get("policy_assessment") or {}
        production = assessment.get("production") or {}
        destination = assessment.get("destination") or {}
        overall = assessment.get("overall_transition_alignment") or "REVIEW"
        lines.extend([
            f"- 1차: {plan.get('source_ticker')} **{plan.get('sell_quantity')}주 매도** "
            f"· ${_display_number(plan.get('sell_notional_usd'))} · "
            f"수수료 ${_display_number(plan.get('sell_commission_usd'))}",
            f"- 2차: {plan.get('destination_ticker')} **{plan.get('buy_quantity')}주 매수** "
            f"· ${_display_number(plan.get('buy_notional_usd'))} · "
            f"수수료 ${_display_number(plan.get('buy_commission_usd'))}",
            f"- 비중: {plan.get('source_ticker')} "
            f"{_display_number(plan.get('source_weight_before_pct'))}% → "
            f"{_display_number(plan.get('source_weight_after_pct'))}% / "
            f"{plan.get('destination_ticker')} "
            f"{_display_number(plan.get('destination_weight_before_pct'))}% → "
            f"{_display_number(plan.get('destination_weight_after_pct'))}%",
            f"- 현행 생산 전략: {plan.get('source_ticker')} 축소 "
            f"`{production.get('source_leg') or 'UNASSESSED'}` / "
            f"{plan.get('destination_ticker')} 매수 "
            f"`{production.get('destination_leg') or 'UNASSESSED'}`",
            f"- adaptive 목적지: {plan.get('source_ticker')} 축소 "
            f"`{destination.get('source_leg') or 'UNASSESSED'}` / "
            f"{plan.get('destination_ticker')} 매수 "
            f"`{destination.get('destination_leg') or 'UNASSESSED'}` · "
            f"규칙 `{destination.get('destination_rule') or 'REVIEW'}`",
            f"- 즉시 수수료 ${_display_number(plan.get('immediate_commission_usd'))} · "
            f"향후 조건부 재매도까지 현재가 가정 "
            f"${_display_number(plan.get('estimated_three_leg_commission_usd'))}",
            f"- 전환 정렬: `{overall}`",
        ])
        if overall == "DIVERGENT":
            lines.append(
                f"- **로컬 결론:** {plan.get('source_ticker')} 축소는 목적지에 가까워지지만, "
                f"그 매도금을 {plan.get('destination_ticker')}에 다시 넣는 조합은 보류합니다. "
                "전환계획의 허용 목적지를 별도로 재계산해야 합니다.")
        tax = plan.get("tax_preview") or {}
        if tax:
            incremental_tax = tax.get("estimated_incremental_tax_krw")
            if incremental_tax is None:
                annual_status = tax.get("annual_estimate_after_status") or "UNKNOWN"
                incremental_text = (
                    f"연간 추정 `{annual_status}` — 추가 예상세액 계산 보류")
            else:
                incremental_text = f"추가 예상세액 {_display_krw(incremental_tax)}"
            lines.append(
                f"- 가상 세금: 매도 로트 `{tax.get('status')}` · "
                f"원화 실현손익 {_display_krw(tax.get('realized_gain_krw'))} · "
                f"{incremental_text}")
        lines.append(
            "- 비용 추정에는 표시된 수수료만 포함하며 호가 스프레드·슬리피지·"
            "체결 사이 가격변동은 포함하지 않습니다.")
        if plan.get("portfolio_asof"):
            lines.append(
                f"- 기준일: 포트폴리오 {plan.get('portfolio_asof')} · "
                f"{plan.get('source_ticker')} 가격 {plan.get('source_price_asof') or '—'} · "
                f"{plan.get('destination_ticker')} 가격 "
                f"{plan.get('destination_price_asof') or '—'}")
        if plan.get("settlement_confirmation_required"):
            lines.append("- 매도대금 재사용 가능 시점은 주문 직전 브로커 결제 규칙을 확인해야 합니다.")
    if (plan.get("kind") == "PAIRED_REBALANCE_COMPARISON"
            and plan.get("alternatives")):
        sale = plan.get("shared_source_sale") or {}
        lines.append(
            f"- 공통 매도: {sale.get('ticker')} **{sale.get('quantity')}주** · "
            f"${_display_number(sale.get('notional_usd'))} · "
            f"수수료 ${_display_number(sale.get('commission_usd'))}")
        for item in plan.get("alternatives") or []:
            assessment = item.get("policy_assessment") or {}
            lines.append(
                f"- 대안 {item.get('destination_ticker')}: "
                f"**{item.get('buy_quantity')}주 매수** · "
                f"수수료 ${_display_number(item.get('immediate_commission_usd'))} · "
                f"잔여현금 ${_display_number(item.get('residual_cash_usd'))} · "
                f"전환 `{assessment.get('overall_transition_alignment') or 'REVIEW'}`")
        for delta in plan.get("deltas_vs_first") or []:
            lines.append(
                f"- {delta.get('alternative_destination_ticker')} − "
                f"{delta.get('baseline_destination_ticker')}: 수수료 "
                f"${_display_number(delta.get('immediate_commission_delta_usd'))} · "
                f"잔여현금 ${_display_number(delta.get('residual_cash_delta_usd'))}")
        tax = sale.get("tax_preview") or {}
        if tax:
            lines.append(
                f"- 공통 매도 세금 근거: `{tax.get('status')}` · "
                f"원화 실현손익 {_display_krw(tax.get('realized_gain_krw'))}")
        lines.append("- 두 대안은 같은 동결 입력의 하나의 비교 계획이며 선택·실제 주문은 아닙니다.")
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
    if plan.get("plan_id") and plan.get("plan_hash"):
        from analyzers.execution_lineage import validate_execution_plan_identity

        validation = validate_execution_plan_identity(plan)
        lines.append(
            f"- 검증: hash_verified={'true' if validation.get('valid') else 'false'} · "
            f"plan_id={plan.get('plan_id')} · plan_hash={plan.get('plan_hash')}")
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
            "음수·비수치 CASH 원장 또는 선택 재원 부족을 해소하기 전에는 "
            "신규 주문 수량을 만들지 않습니다.")
    elif state == "BLOCKED_SNAPSHOT":
        recovery = "권위 보유 스냅샷을 다시 발행하기 전에는 주문 수량을 만들지 않습니다."
    elif state == "BLOCKED_JUDGE":
        recovery = (
            "실패한 판정이 정상화되어 action_items가 다시 발행되기 전에는 "
            "주문 수량을 만들지 않습니다.")
    elif state == "BLOCKED_POLICY_ACCOUNTING":
        recovery = (
            "최신 포트폴리오·현금 회계가 현재 정책에 다시 연결되기 전에는 "
            "이전 계획이나 주문 수량을 재사용하지 않습니다.")
    elif state == "BLOCKED_COMPARISON_INCONSISTENT":
        recovery = (
            "같은 매도 조건의 대안별 수량·대금이 일치하도록 다시 계산하기 전에는 "
            "일부 대안의 주문 수량도 사용하지 않습니다.")
    elif state == "NEEDS_AMMO_SNAPSHOT":
        recovery = (
            "사용자 승인으로 고정된 딥바이 탄약 cycle/hash가 확인되기 전에는 "
            "40/30/30 주문 수량을 만들지 않습니다.")
    elif state == "STALE_EXECUTION_INPUTS":
        recovery = (
            "가격·보유·환율의 실행 신선도가 회복되기 전에는 방향만 설명하고 "
            "수량·비용·사후비중을 만들지 않습니다.")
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
