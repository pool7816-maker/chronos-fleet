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
    return (
        plan_markdown(plan)
        + "\n\n방향 신호는 유지되지만 신뢰도 게이트가 해제되기 전에는 "
          "신규 주문 수량을 만들지 않습니다. 다음 수집에서 critical 지표와 "
          "권위 보유 스냅샷이 정상화되면 같은 질문을 자동 갱신된 기준으로 "
          "다시 계산합니다."
    )


def apply_global_trade_guard(reply: str, planning_context: dict | None) -> str:
    """일반 질문에서도 blocked 상태의 AI 문장을 집행 지시로 오인하지 않게 고정."""
    dq = (planning_context or {}).get("data_quality") or {}
    if dq.get("level") != "blocked":
        return reply
    return (
        "🚫 **시스템 강제 결론: 데이터 신뢰도 차단 중 — 신규 매수·매도 집행 보류**\n\n"
        f"{dq.get('label') or 'critical 데이터 stale'}\n\n"
        "아래 AI 설명은 분석 참고일 뿐이며, 매수를 암시하는 문장이 있더라도 "
        "현재 집행 권한은 없습니다.\n\n---\n\n"
        + str(reply)
    )
