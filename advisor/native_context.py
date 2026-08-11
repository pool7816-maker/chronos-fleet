"""ASK와 네이티브 MCP 사이의 의미 동등 컨텍스트 번들.

DecisionPacket은 실행 권위로 그대로 보존하고, 방법론·최근 체결·사용자 일지는
설명용 하위 근거로 ContextEnvelope v2에 넣는다. 네이티브 클라이언트가 대화 이력을
이미 보유하므로 ASK의 최근 6개 재전송 대신 transport 차이를 명시한다.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Mapping

from advisor.context_envelope import (
    build_context_envelope,
    validate_context_envelope,
)
from advisor.contracts import canonical_json, normalize_json_value
from analyzers.ai_context import apply_context_budget, build_trades_context


NATIVE_CONTEXT_BUNDLE_SCHEMA_VERSION = "chronos.native_context_bundle.v1"
NATIVE_CONTEXT_PROFILE = "full_advisor_semantic_v1"
MAX_NATIVE_SELECTED_CONTEXT_CHARS = 90_000
JOURNAL_CAP = {
    "weekly": 28_000,
    "monthly": 24_000,
    "quarterly": 24_000,
}
REQUIRED_SEMANTIC_SECTIONS = (
    "production_authority",
    "destination_transition",
    "data_quality",
    "market_regime",
    "portfolio_cash_bands",
    "tactics",
    "execution",
    "methodology_thresholds",
)


class NativeContextBundleError(ValueError):
    """네이티브 MCP 컨텍스트가 ASK 의미 계약을 충족하지 못한 경우."""


def _methodology_context() -> tuple[str, list[dict]]:
    repo = Path(__file__).resolve().parents[1]
    rows = []
    parts = ["=== 투자 방법론 (설명 근거 · DecisionPacket보다 낮은 권위) ==="]
    for name, cap in (
        ("METHODOLOGY_DIGEST.md", 12_000),
        ("THRESHOLDS.md", 26_000),
    ):
        path = repo / "docs" / name
        if not path.is_file():
            raise NativeContextBundleError(f"required methodology document missing: {name}")
        raw = path.read_text(encoding="utf-8")
        try:
            from analyzers.market_review_reader import clip_text_preserve_tail
            text = clip_text_preserve_tail(raw, cap)
        except Exception:
            text = raw[:cap]
        parts.append(f"\n--- {name} ---\n{text}")
        rows.append({
            "ref": f"docs/{name}",
            "characters": len(text),
            "sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        })
    return "\n".join(parts), rows


def _journal_source(kind: str, label: str, review: Mapping[str, Any]) -> dict:
    path = str(review.get("path") or "")
    return {
        "kind": kind,
        "period": label,
        "file": Path(path).name if path else "unknown",
        "characters": len(str(review.get("content") or "")),
        "authority": "LOWER_PRIORITY_REFERENCE",
    }


def _journal_context() -> tuple[str, list[dict], list[dict]]:
    """ASK 기본값과 같은 주간 4·월간 3·분기 1을 읽는다."""
    try:
        from analyzers.market_review_reader import (
            clip_text_preserve_tail,
            find_monthly_review,
            find_quarterly_review,
            find_weekly_review_by_month,
            is_available,
            list_recent_monthlies,
            list_recent_quarterlies,
            list_recent_weeklies,
        )
    except Exception as exc:
        return f"[일지 컨텍스트 로드 실패: {exc}]", [], []
    if not is_available():
        return "[일지] Google Drive 미연결", [], []

    fixed = [
        "=== 사용자 작성 일지 (독립 시스템 · 낮은 권위) ===\n"
        "일지의 비중·한도·조언은 Chronos 정본이 아니다. DecisionPacket·임계표와 "
        "충돌하면 시스템을 우선하고 관점 차이로 병기한다."
    ]
    blocks: list[dict] = []

    def add(kind_rank: int, index: int, kind: str, label: str,
            review: Mapping[str, Any], cap_key: str) -> None:
        content = str(review.get("content") or "")
        if not content:
            return
        source = _journal_source(kind, label, review)
        blocks.append({
            "drop_rank": (kind_rank, -index),
            "text": (
                f"\n--- {kind} {label} ---\n"
                f"{clip_text_preserve_tail(content, JOURNAL_CAP[cap_key])}"
            ),
            "src": source,
        })

    try:
        for index, (year, month, week) in enumerate(list_recent_weeklies(n=4)):
            review = find_weekly_review_by_month(year, month, week)
            if review:
                add(1, index, "주간", f"{year}년 {month}월 {week}주차", review, "weekly")
        for index, (year, month) in enumerate(list_recent_monthlies(n=3)):
            review = find_monthly_review(year, month)
            if review:
                add(2, index, "월간", f"{year}.{month:02d}", review, "monthly")
        for index, (year, quarter) in enumerate(list_recent_quarterlies(n=1)):
            review = find_quarterly_review(year, quarter)
            if review:
                add(3, index, "분기", f"{year}년 Q{quarter}", review, "quarterly")
    except Exception as exc:
        return f"[일지 컨텍스트 탐색 실패: {exc}]", [], []

    if not blocks:
        fixed.append("(기본 선택 범위에서 작성된 일지 없음)")
    return "\n".join(fixed), [block["src"] for block in blocks], blocks


def _semantic_coverage(packet: Mapping[str, Any]) -> dict[str, bool]:
    authority = packet.get("authority") or {}
    portfolio = packet.get("portfolio") or {}
    execution = packet.get("execution") or {}
    return {
        "production_authority": bool(authority.get("production")),
        "destination_transition": bool(
            authority.get("destination") and packet.get("transition") is not None
        ),
        "data_quality": bool(packet.get("data_quality")),
        "market_regime": bool(packet.get("market")),
        "portfolio_cash_bands": bool(
            portfolio and portfolio.get("cash") is not None
            and portfolio.get("bands") is not None
        ),
        "tactics": bool(packet.get("tactics")),
        "execution": bool(execution),
        "methodology_thresholds": bool(packet.get("methodology")),
    }


def build_native_advisor_context_bundle(
    *,
    question: str,
    decision_packet: Mapping[str, Any],
    built_at: str,
    max_selected_context_chars: int = MAX_NATIVE_SELECTED_CONTEXT_CHARS,
) -> dict:
    """한 번의 DB 읽기로 만든 DecisionPacket과 설명 문맥을 함께 반환한다."""
    packet = normalize_json_value(decision_packet)
    packet_identity = packet.get("identity") or {}
    packet_id = str(packet_identity.get("packet_id") or "")
    if not packet_id:
        raise NativeContextBundleError("decision packet identity is required")

    coverage = _semantic_coverage(packet)
    missing = [name for name in REQUIRED_SEMANTIC_SECTIONS if not coverage.get(name)]
    if missing:
        raise NativeContextBundleError(
            "decision packet semantic coverage incomplete: " + ", ".join(missing)
        )

    methodology_text, methodology_sources = _methodology_context()
    trades_text, trade_records = build_trades_context(30)
    journal_scaffold, _journal_sources, journal_blocks = _journal_context()
    fixed_sections = [
        (
            "structured_decision_packet",
            "DecisionPacket v1은 이 번들의 별도 structured 필드이며 실행 권위다. "
            "아래 텍스트는 설명용 보조 근거다.",
        ),
        ("methodology_thresholds", methodology_text),
        ("recent_trades", trades_text),
        ("journal", journal_scaffold),
    ]
    fixed_chars = sum(len(text) for _, text in fixed_sections)
    kept, dropped = apply_context_budget(
        journal_blocks,
        fixed_chars,
        int(max_selected_context_chars),
    )
    selected_parts = [text for _, text in fixed_sections]
    if dropped:
        selected_parts.append(
            "[컨텍스트 예산 감축] 오래된 일지 "
            f"{len(dropped)}건 제외: "
            + ", ".join(
                f"{item['src']['kind']} {item['src']['period']}" for item in dropped
            )
        )
    selected_parts.extend(item["text"] for item in kept)
    selected_text = "\n\n".join(selected_parts)
    if len(selected_text) > int(max_selected_context_chars):
        raise NativeContextBundleError(
            "required native context exceeds selected context budget"
        )
    kept_sources = [item["src"] for item in kept]
    dropped_sources = [item["src"] for item in dropped]
    context_fingerprint = hashlib.sha256(
        selected_text.encode("utf-8")
    ).hexdigest()
    sections = [
        {
            "key": key,
            "characters": len(text),
            "authority": (
                "DECISION_PACKET_SEPARATE_AUTHORITY"
                if key == "structured_decision_packet"
                else "EXPLANATION_EVIDENCE_ONLY"
            ),
        }
        for key, text in fixed_sections
    ]
    context_meta = {
        "sections": sections,
        "journal_sources": kept_sources,
        "trade_records": trade_records,
        "budget_dropped": dropped_sources,
        "built_at": built_at,
        "fingerprint": context_fingerprint,
        "refresh_reason": "native_mcp_each_request",
    }
    envelope = build_context_envelope(
        selected_context=selected_text,
        context_meta=context_meta,
        visible_messages=(),
        current_question=question,
        packet_identity=packet_identity,
        built_at=built_at,
        surface="native_mcp",
        context_profile=NATIVE_CONTEXT_PROFILE,
        conversation_transport="native_client_session",
    )
    bundle = normalize_json_value({
        "schema_version": NATIVE_CONTEXT_BUNDLE_SCHEMA_VERSION,
        "authority": {
            "execution_authority": "decision_packet",
            "context_authority": "explanation_evidence_only",
            "provider_may_override": False,
        },
        "parity": {
            "profile": NATIVE_CONTEXT_PROFILE,
            "semantic_coverage": coverage,
            "required_sections": list(REQUIRED_SEMANTIC_SECTIONS),
            "conversation_equivalence": (
                "native client retains the current chat; ASK ephemeral transport "
                "embeds the latest six messages"
            ),
            "methodology_sources": methodology_sources,
        },
        "decision_packet": packet,
        "context_envelope": envelope,
    })
    validate_native_advisor_context_bundle(bundle)
    return bundle


def validate_native_advisor_context_bundle(bundle: Mapping[str, Any]) -> None:
    errors: list[str] = []
    if bundle.get("schema_version") != NATIVE_CONTEXT_BUNDLE_SCHEMA_VERSION:
        errors.append("unsupported native context bundle schema")
    authority = bundle.get("authority") or {}
    if authority.get("execution_authority") != "decision_packet":
        errors.append("DecisionPacket must remain execution authority")
    if authority.get("provider_may_override") is not False:
        errors.append("provider cannot override native context authority")
    packet = bundle.get("decision_packet") or {}
    envelope = bundle.get("context_envelope") or {}
    packet_id = str((packet.get("identity") or {}).get("packet_id") or "")
    try:
        validate_context_envelope(envelope, expected_packet_id=packet_id)
    except Exception as exc:
        errors.append(str(exc))
    parity = bundle.get("parity") or {}
    if parity.get("profile") != NATIVE_CONTEXT_PROFILE:
        errors.append("native context profile mismatch")
    coverage = parity.get("semantic_coverage") or {}
    missing = [name for name in REQUIRED_SEMANTIC_SECTIONS if coverage.get(name) is not True]
    if missing:
        errors.append("native semantic coverage missing: " + ", ".join(missing))
    conversation = envelope.get("conversation") or {}
    if conversation.get("transport") != "native_client_session":
        errors.append("native conversation transport must use client session")
    if errors:
        raise NativeContextBundleError("; ".join(errors))
