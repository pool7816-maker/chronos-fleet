"""공급자 종류와 무관하게 결정론 결과를 답변 위에 고정하는 후처리."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from analyzers.ask_safety import (
    apply_global_trade_guard,
    blocked_trade_reply,
    plan_markdown,
)
from analyzers.execution_planner import BLOCKED_STATES


@dataclass(frozen=True)
class GuardedResponse:
    text: str
    provider_called: bool
    guard_applied: bool
    rejected: bool
    reason: str


def finalize_provider_reply(
    provider_reply: str,
    planning_context: Mapping | None,
    execution_plan: Mapping | None = None,
    *,
    provider_called: bool,
) -> GuardedResponse:
    """차단 결론·전역 가드·결정론 계획을 공급자 답변보다 우선한다."""
    plan = dict(execution_plan or {})
    if plan and plan.get("state") in BLOCKED_STATES:
        return GuardedResponse(
            text=blocked_trade_reply(plan),
            provider_called=False,
            guard_applied=True,
            rejected=True,
            reason=str(plan.get("state")),
        )

    provider_text = str(provider_reply or "").strip()
    guarded = (
        apply_global_trade_guard(provider_text, dict(planning_context or {}))
        if provider_text else "")
    guard_applied = guarded != provider_text
    if plan and guarded:
        guarded = plan_markdown(plan) + "\n\n---\n\n" + guarded
    elif plan:
        guarded = plan_markdown(plan)
    return GuardedResponse(
        text=guarded,
        provider_called=provider_called,
        guard_applied=guard_applied,
        rejected=False,
        reason="GLOBAL_GUARD" if guard_applied else "PASSED",
    )
