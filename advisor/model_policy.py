"""구독형 Codex ASK의 모델·추론 강도 정책."""

from __future__ import annotations

from typing import Mapping


CODEX_SUBSCRIPTION_MODEL = "gpt-5.6-sol"
CODEX_REASONING_DEFAULT = "high"
CODEX_REASONING_TRADE = "high"
CODEX_REASONING_HIGH_STAKES = "max"
CODEX_TRADE_TIMEOUT_SECONDS = 120
CODEX_TRADE_RETRY_TIMEOUT_SECONDS = 60
CODEX_GENERAL_TIMEOUT_SECONDS = 300
CODEX_REASONING_EFFORTS = frozenset({
    "none", "low", "medium", "high", "xhigh", "max",
})

_HIGH_STAKES_TERMS = (
    "전환", "승격", "전략", "방법론", "위험헌법", "하드캡", "hard cap",
    "밴드 이탈", "손절", "딥바이", "deep buy",
)


def select_codex_reasoning_effort(
    question: str,
    intent: Mapping[str, object] | None = None,
) -> str:
    """로컬 계산 주문은 high, 개방형 전략 검토만 품질 우선 max를 쓴다."""
    parsed = dict(intent or {})
    if (
        parsed.get("confidence") == "high"
        and parsed.get("kind") in {"ORDER", "CONTRIBUTION", "PAIRED_REBALANCE"}
    ):
        return CODEX_REASONING_TRADE
    lowered = str(question or "").lower()
    if any(term in lowered for term in _HIGH_STAKES_TERMS):
        return CODEX_REASONING_HIGH_STAKES
    return CODEX_REASONING_DEFAULT


def validate_codex_model_policy(model: str, effort: str) -> None:
    if model != CODEX_SUBSCRIPTION_MODEL:
        raise ValueError(f"unsupported Codex subscription model: {model}")
    if effort not in CODEX_REASONING_EFFORTS:
        raise ValueError(f"unsupported Codex reasoning effort: {effort}")
