"""ASK 질문 형태별 단일 호출용 압축 설명 문맥."""

from __future__ import annotations

from typing import Any, Mapping


TRADE_CONTEXT_PROFILE = "trade_decision_compact_v1"
GENERAL_CONTEXT_PROFILE = "advisor_explanation_compact_v2"
TRADE_INTENT_KINDS = frozenset({"ORDER", "CONTRIBUTION", "PAIRED_REBALANCE"})
MAX_TRADE_CONTEXT_CHARS = 16_000
MAX_GENERAL_CONTEXT_CHARS = 12_000

_DIGEST_SECTIONS = (
    "권한", "목적", "구조", "위성", "밴드와 자금", "전술",
    "현금·세금·실행", "검증과 AI 응답",
)


def select_context_profile(
    intent: Mapping[str, Any] | None,
    *,
    deep_context: bool = False,
) -> str:
    if str((intent or {}).get("kind") or "") in TRADE_INTENT_KINDS:
        return TRADE_CONTEXT_PROFILE
    return GENERAL_CONTEXT_PROFILE


def build_general_explanation_context(
    *,
    methodology_digest: str,
    built_at: str,
    fingerprint: str,
    refresh_reason: str,
) -> tuple[str, dict]:
    """전체 일지·거래내역 대신 현행 AI 방법론 정본만 보내는 일반 상담 문맥."""
    digest = str(methodology_digest or "").strip()
    text = (
        "=== AI 해설용 압축 문맥 ===\n"
        "DecisionBrief가 현재 시장·보유·현금·전술·정책 권위의 정본이다. "
        "아래 다이제스트는 해설 원칙이며 수치와 주문을 덮어쓰지 않는다.\n\n"
        + digest
    )[:MAX_GENERAL_CONTEXT_CHARS]
    return text, {
        "sections": [{"섹션": "AI 해설 압축 문맥", "분량(자)": f"{len(text):,}"}],
        "journal_sources": [],
        "trade_records": [],
        "budget_dropped": [],
        "profile_exclusions": [
            "raw_journals", "raw_trade_history", "full_threshold_table",
            "duplicate_system_context", "duplicate_portfolio_context",
        ],
        "built_at": built_at,
        "fingerprint": fingerprint,
        "refresh_reason": refresh_reason,
        "context_profile": GENERAL_CONTEXT_PROFILE,
    }


def _selected_digest_sections(text: str) -> str:
    chunks: list[str] = []
    current: list[str] = []
    keep = False
    found: set[str] = set()
    for line in str(text or "").splitlines():
        if line.startswith("## "):
            if keep and any(line.strip() for line in current[1:]):
                chunks.append("\n".join(current).strip())
                found.add(current[0][3:].strip())
            title = line[3:].strip()
            keep = title in _DIGEST_SECTIONS
            current = [line] if keep else []
        elif keep:
            current.append(line)
    if keep and any(line.strip() for line in current[1:]):
        chunks.append("\n".join(current).strip())
        found.add(current[0][3:].strip())
    missing = set(_DIGEST_SECTIONS) - found
    if missing:
        raise ValueError("required methodology sections missing: " + ", ".join(sorted(missing)))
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
    tickers = [
        str(value).upper() for value in (
            parsed.get("source_ticker"), parsed.get("destination_ticker"),
            parsed.get("ticker"),
        ) if value
    ]
    tickers = list(dict.fromkeys(tickers))
    digest = _selected_digest_sections(methodology_digest)
    text = (
        "=== 매매 판단 축약 컨텍스트 ===\n"
        "DecisionPacket이 시장·보유·밴드·현금·전술·주문 계산의 실행 권위다. "
        "아래 문서는 설명 원칙만 보충한다. 원시 일지와 전체 거래내역은 구전략 "
        "혼입과 지연을 막기 위해 제외했으며, 관련 FIFO 결과는 로컬 계산값을 쓴다.\n"
        f"관련 자산: {', '.join(tickers) if tickers else '없음'}\n\n"
        f"{digest}\n\n"
        "로컬 계산값은 별도 검증된 DecisionBrief에 한 번만 포함된다."
    )
    if len(text) > MAX_TRADE_CONTEXT_CHARS:
        raise ValueError("required methodology exceeds trade context budget")
    meta = {
        "sections": [{"섹션": "매매 판단 축약", "분량(자)": f"{len(text):,}"}],
        "journal_sources": [],
        "trade_records": [],
        "budget_dropped": [],
        "profile_exclusions": [
            "raw_journals", "raw_trade_history", "full_threshold_table",
            "duplicate_execution_plan",
        ],
        "built_at": built_at,
        "fingerprint": fingerprint,
        "refresh_reason": refresh_reason,
        "context_profile": TRADE_CONTEXT_PROFILE,
        "methodology_selected_characters": len(digest),
    }
    return text, meta
