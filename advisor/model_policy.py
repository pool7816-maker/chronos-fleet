"""구독형 Codex ASK의 모델·추론 강도 정책."""

from __future__ import annotations

from typing import Mapping


CODEX_SUBSCRIPTION_MODEL = "gpt-5.6-sol"
CODEX_REASONING_DEFAULT = "high"
CODEX_REASONING_HIGH_STAKES = "max"
CODEX_REASONING_EFFORTS = frozenset({
    "none", "low", "medium", "high", "xhigh", "max",
})

_HIGH_STAKES_TERMS = (
    "매수", "매도", "주문", "적립", "리밸런싱", "전환", "승격",
    "전략", "방법론", "위험헌법", "하드캡", "hard cap", "밴드 이탈",
    "세금", "손절", "딥바이", "deep buy",
)


def select_codex_reasoning_effort(
    question: str,
    intent: Mapping[str, object] | None = None,
) -> str:
    """실행·전략 질문은 품질 우선 max, 나머지는 검증된 high를 쓴다."""
    parsed = dict(intent or {})
    if (
        parsed.get("confidence") == "high"
        and parsed.get("kind") in {"ORDER", "CONTRIBUTION", "PAIRED_REBALANCE"}
    ):
        return CODEX_REASONING_HIGH_STAKES
    lowered = str(question or "").lower()
    if any(term in lowered for term in _HIGH_STAKES_TERMS):
        return CODEX_REASONING_HIGH_STAKES
    return CODEX_REASONING_DEFAULT


def validate_codex_model_policy(model: str, effort: str) -> None:
    if model != CODEX_SUBSCRIPTION_MODEL:
        raise ValueError(f"unsupported Codex subscription model: {model}")
    if effort not in CODEX_REASONING_EFFORTS:
        raise ValueError(f"unsupported Codex reasoning effort: {effort}")
