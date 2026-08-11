"""ASK 질문 형태별 설명 문맥 프로필과 타임아웃 축약 문맥."""

from __future__ import annotations

import json
from typing import Any, Mapping


TRADE_CONTEXT_PROFILE = "trade_decision_compact_v1"
GENERAL_CONTEXT_PROFILE = "ask_selected_full_v1"
RETRY_CONTEXT_PROFILE = "trade_decision_retry_minimal_v1"
TRADE_INTENT_KINDS = frozenset({"ORDER", "CONTRIBUTION", "PAIRED_REBALANCE"})
MAX_TRADE_CONTEXT_CHARS = 16_000
MAX_RETRY_CONTEXT_CHARS = 3_000

_DIGEST_SECTIONS = (
    "1. 권한을 먼저 확인한다",
    "2. 절대 헌법과 투자 목적",
    "3. 구조",
    "5. 밴드 행동",
    "6. 네 판단 계층",
    "11. 실행 안전",
    "12. AI 응답 의무",
)


def select_context_profile(
    intent: Mapping[str, Any] | None,
    *,
    deep_context: bool = False,
) -> str:
    if not deep_context and str((intent or {}).get("kind") or "") in TRADE_INTENT_KINDS:
        return TRADE_CONTEXT_PROFILE
    return GENERAL_CONTEXT_PROFILE


def _selected_digest_sections(text: str) -> str:
    chunks: list[str] = []
    current: list[str] = []
    keep = False
    for line in str(text or "").splitlines():
        if line.startswith("## "):
            if keep and current:
                chunks.append("\n".join(current).strip())
            title = line[3:].strip()
            keep = any(title.startswith(prefix) for prefix in _DIGEST_SECTIONS)
            current = [line] if keep else []
        elif keep:
            current.append(line)
    if keep and current:
        chunks.append("\n".join(current).strip())
    return "\n\n".join(chunk for chunk in chunks if chunk)


def build_trade_decision_context(
    *,
    methodology_digest: str,
    intent: Mapping[str, Any] | None,
    execution_plan: Mapping[str, Any] | None,
    built_at: str,
    fingerprint: str,
    refresh_reason: str,
) -> tuple[str, dict]:
    """DecisionPacket과 중복되지 않는 주문 질문용 최소 설명 문맥."""
    parsed = dict(intent or {})
    plan = dict(execution_plan or {})
    tickers = [
        str(value).upper() for value in (
            parsed.get("source_ticker"), parsed.get("destination_ticker"),
            parsed.get("ticker"),
        ) if value
    ]
    tickers = list(dict.fromkeys(tickers))
    digest = _selected_digest_sections(methodology_digest)
    plan_summary = {
        key: plan.get(key) for key in (
            "kind", "state", "reason", "source_ticker", "destination_ticker",
            "source_target_weight_pct", "source_weight_before_pct",
            "source_weight_after_pct", "destination_weight_before_pct",
            "destination_weight_after_pct", "immediate_commission_usd",
            "estimated_three_leg_commission_usd", "policy_assessment", "tax_preview",
        ) if plan.get(key) is not None
    }
    text = (
        "=== 매매 판단 축약 컨텍스트 ===\n"
        "DecisionPacket이 시장·보유·밴드·현금·전술·주문 계산의 실행 권위다. "
        "아래 문서는 설명 원칙만 보충한다. 원시 일지와 전체 거래내역은 구전략 "
        "혼입과 지연을 막기 위해 제외했으며, 관련 FIFO 결과는 로컬 계산값을 쓴다.\n"
        f"관련 자산: {', '.join(tickers) if tickers else '없음'}\n\n"
        f"{digest}\n\n"
        "=== 로컬 계산 요약 (DecisionPacket과 불일치 시 패킷 우선) ===\n"
        + json.dumps(plan_summary, ensure_ascii=False, sort_keys=True, default=str)
    )
    if len(text) > MAX_TRADE_CONTEXT_CHARS:
        text = text[:MAX_TRADE_CONTEXT_CHARS]
    meta = {
        "sections": [{"섹션": "매매 판단 축약", "분량(자)": f"{len(text):,}"}],
        "journal_sources": [],
        "trade_records": [],
        "budget_dropped": [],
        "profile_exclusions": ["raw_journals", "raw_trade_history", "full_threshold_table"],
        "built_at": built_at,
        "fingerprint": fingerprint,
        "refresh_reason": refresh_reason,
        "context_profile": TRADE_CONTEXT_PROFILE,
    }
    return text, meta


def build_retry_context(
    *,
    packet_id: str,
    execution_plan: Mapping[str, Any] | None,
) -> tuple[str, dict]:
    plan = dict(execution_plan or {})
    summary = {
        key: plan.get(key) for key in (
            "kind", "state", "reason", "source_ticker", "destination_ticker",
            "source_weight_after_pct", "destination_weight_after_pct",
            "policy_assessment", "tax_preview",
        ) if plan.get(key) is not None
    }
    text = (
        "=== 타임아웃 자동 축약 재시도 ===\n"
        f"DecisionPacket {packet_id}만 실행 권위로 사용한다. 목적지 정책은 REVIEW_ONLY이며 "
        "주문으로 승격하지 않는다. 누락 사실은 추측하지 않는다.\n"
        + json.dumps(summary, ensure_ascii=False, sort_keys=True, default=str)
    )[:MAX_RETRY_CONTEXT_CHARS]
    return text, {
        "sections": [{"섹션": "자동 재시도 최소문맥", "분량(자)": f"{len(text):,}"}],
        "journal_sources": [],
        "trade_records": [],
        "budget_dropped": [],
        "profile_exclusions": [
            "conversation_history", "raw_journals", "raw_trade_history",
            "full_methodology", "full_threshold_table",
        ],
        "context_profile": RETRY_CONTEXT_PROFILE,
        "refresh_reason": "timeout_retry",
    }
