"""구독형 Codex ASK의 모델·추론 강도 정책."""

from __future__ import annotations

from typing import Mapping


CODEX_SUBSCRIPTION_MODEL = "gpt-5.6-sol"
CODEX_REASONING_DEFAULT = "high"
CODEX_REASONING_TRADE = "high"
CODEX_REASONING_HIGH_STAKES = "max"
CODEX_TRADE_TIMEOUT_SECONDS = 120
CODEX_GENERAL_TIMEOUT_SECONDS = 120
CODEX_DEEP_TIMEOUT_SECONDS = 300
CODEX_REASONING_EFFORTS = frozenset({
    "none", "low", "medium", "high", "xhigh", "max",
})

def select_codex_reasoning_effort(
    question: str,
    intent: Mapping[str, object] | None = None,
    *,
    deep_analysis: bool = False,
) -> str:
    """최고 모델은 유지하되 max는 사용자가 명시한 심층 분석에만 쓴다."""
    if deep_analysis:
        return CODEX_REASONING_HIGH_STAKES
    parsed = dict(intent or {})
    if (
        parsed.get("confidence") == "high"
        and parsed.get("kind") in {"ORDER", "CONTRIBUTION", "PAIRED_REBALANCE"}
    ):
        return CODEX_REASONING_TRADE
    return CODEX_REASONING_DEFAULT


def validate_codex_model_policy(model: str, effort: str) -> None:
    if model != CODEX_SUBSCRIPTION_MODEL:
        raise ValueError(f"unsupported Codex subscription model: {model}")
    if effort not in CODEX_REASONING_EFFORTS:
        raise ValueError(f"unsupported Codex reasoning effort: {effort}")
