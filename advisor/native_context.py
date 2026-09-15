"""ASK와 네이티브 MCP 사이의 의미 동등 컨텍스트 번들.

DecisionPacket은 실행 권위로 그대로 보존하고, 방법론·최근 체결·사용자 일지는
설명용 하위 근거로 ContextEnvelope v2에 넣는다. 네이티브 클라이언트가 대화 이력을
이미 보유하므로 ASK의 제한된 최근 대화 재전송 대신 transport 차이를 명시한다.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Literal, Mapping

from advisor.context_envelope import (
    build_context_envelope,
    validate_context_envelope,
)
from advisor.contracts import canonical_json, normalize_json_value
from advisor.journal_excerpt import select_journal_excerpt
from analyzers.ai_context import build_trades_context, format_trade_records


NATIVE_CONTEXT_BUNDLE_SCHEMA_VERSION = "chronos.native_context_bundle.v1"


def native_advisor_identity() -> dict:
    """MCP cannot observe the hosting client's selected model or reasoning effort."""
    return {
        "display_name": "크로노스 어드바이저",
        "model_selection_authority": "CLIENT_MANAGED",
        "project_default_model": None,
        "project_default_reasoning_effort": None,
        "effective_client_selection_available_to_mcp": False,
        "display_rule": "클라이언트가 실제 적용값을 명시한 경우에만 표시; 미확인 값은 추정 금지",
    }


NATIVE_CONTEXT_PROFILE = "full_advisor_semantic_v2"
NATIVE_TRANSPORT_PROFILES = ("full", "compact")
MAX_NATIVE_SELECTED_CONTEXT_CHARS = 90_000
JOURNAL_BUDGET_BUFFER_CHARS = 512
JOURNAL_METADATA_MIN_CHARS = 160
JOURNAL_PROFILES = {
    "execution": {
        "counts": {"weekly": 1, "monthly": 1, "quarterly": 1},
        "caps": {"weekly": 2_500, "monthly": 3_500, "quarterly": 4_000},
    },
    "balanced": {
        "counts": {"weekly": 1, "monthly": 1, "quarterly": 1},
        "caps": {"weekly": 2_000, "monthly": 3_000, "quarterly": 4_000},
    },
    "deep": {
        "counts": {"weekly": 1, "monthly": 1, "quarterly": 1},
        "caps": {"weekly": 4_000, "monthly": 6_000, "quarterly": 8_000},
    },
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
        ("CORE_VEHICLE_REPLACEMENT_GUIDE.md", 18_000),
        ("THRESHOLDS.md", 26_000),
    ):
        path = repo / "docs" / name
        if not path.is_file():
            raise NativeContextBundleError(f"required methodology document missing: {name}")
        raw_bytes = path.read_bytes()
        raw = raw_bytes.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        try:
            from analyzers.market_review_reader import clip_text_preserve_tail
            text = clip_text_preserve_tail(raw, cap)
        except Exception:
            text = raw[:cap]
        parts.append(f"\n--- {name} ---\n{text}")
        rows.append({
            "ref": f"docs/{name}",
            "characters": len(text),
            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "hash_basis": "FILE_BYTES",
            "original_characters": len(raw),
            "representation": "FULL" if text == raw else "TRUNCATED",
        })
    return "\n".join(parts), rows


def _journal_source(kind: str, label: str, review: Mapping[str, Any]) -> dict:
    path = str(review.get("path") or "")
    content = str(review.get("content") or "")
    modified = None
    digest = None
    try:
        item = Path(path)
        modified = item.stat().st_mtime if item.is_file() else None
    except OSError:
        modified = None
    if content:
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return {
        "kind": kind,
        "period": label,
        "file": Path(path).name if path else "unknown",
        "original_characters": len(content),
        "modified_epoch": modified,
        "sha256": digest,
        "authority": "LOWER_PRIORITY_REFERENCE",
    }


def _commander_note_blocks(counts: Mapping[str, int]) -> list[dict]:
    try:
        from database import list_period_documents
    except Exception:
        return []
    blocks = []
    labels = {"weekly": "주간", "monthly": "월간", "quarterly": "분기"}
    for kind in ("weekly", "monthly", "quarterly"):
        wanted = int(counts.get(kind) or 0)
        if wanted <= 0:
            continue
        try:
            rows = list_period_documents(kind, limit=max(12, wanted * 4))
        except Exception:
            rows = []
        selected = [row for row in rows if str(row.get("commander_note") or "").strip()][:wanted]
        for index, row in enumerate(selected):
            note = str(row.get("commander_note") or "").strip()
            period = str(row.get("period_key") or "unknown")
            text = note[:1_200]
            blocks.append({
                "drop_rank": (0, -index),
                "required_horizon": False,
                "text": f"\n--- 사령관 메모 {labels[kind]} {period} ---\n{text}",
                "src": {
                    "kind": "사령관 메모",
                    "period_type": kind,
                    "period": period,
                    "file": "period_document",
                    "original_characters": len(note),
                    "sent_characters": len(text),
                    "representation": "FULL" if text == note else "TRUNCATED",
                    "reduction_reason": "PROFILE_CHARACTER_LIMIT" if text != note else None,
                    "authority": "LOWER_PRIORITY_REFERENCE",
                    "optional": True,
                },
            })
    return blocks


def _journal_context(
    profile: str = "balanced",
    include_commander_notes: bool = False,
) -> tuple[str, list[dict], list[dict], list[dict]]:
    """기간 다양성을 먼저 확보하고 최신순으로 제한된 일지 근거를 읽는다."""
    if profile not in JOURNAL_PROFILES:
        raise NativeContextBundleError(f"unsupported journal profile: {profile}")
    spec = JOURNAL_PROFILES[profile]
    counts = spec["counts"]
    caps = spec["caps"]
    try:
        from analyzers.market_review_reader import (
            find_monthly_review,
            find_quarterly_review,
            find_weekly_review_by_month,
            is_available,
            list_recent_monthlies,
            list_recent_quarterlies,
            list_recent_weeklies,
        )
    except Exception as exc:
        return f"[일지 컨텍스트 로드 실패: {exc}]", [], [], []
    if not is_available():
        return "[일지] Google Drive 미연결", [], [], []

    fixed = [
        "=== 사용자 작성 일지 (독립 시스템 · 낮은 권위) ===\n"
        "일지의 비중·한도·조언은 Chronos 정본이 아니다. DecisionPacket·임계표와 "
        "충돌하면 시스템을 우선하고 관점 차이로 병기한다. "
        "기본 범위는 최신 주간·월간·분기 각 1개다. 데일리·방송·이전 기간 원문은 "
        "사용자가 명시적으로 요청하지 않으면 추가 조회하지 않는다."
    ]
    blocks: list[dict] = []

    excluded: list[dict] = []

    def add(kind_rank: int, index: int, kind: str, label: str,
            review: Mapping[str, Any], cap_key: str) -> None:
        content = str(review.get("content") or "")
        if not content:
            return
        source = _journal_source(kind, label, review)
        clipped, selection = select_journal_excerpt(content, int(caps[cap_key]))
        source.update(selection)
        source["sent_characters"] = len(clipped)
        source["representation"] = "FULL" if clipped == content else "TRUNCATED"
        source["reduction_reason"] = (
            "PROFILE_CHARACTER_LIMIT" if clipped != content else None)
        source["selection_rank"] = index + 1
        blocks.append({
            "drop_rank": (0 if index else 2, kind_rank, -index),
            "required_horizon": index == 0,
            "text": (
                f"\n--- {kind} {label} ---\n"
                f"{clipped}"
            ),
            "src": source,
        })

    try:
        weekly = list_recent_weeklies(n=int(counts["weekly"]))
        for index, (year, month, week) in enumerate(weekly):
            review = find_weekly_review_by_month(year, month, week)
            if review:
                label = f"{year}년 {month}월 {week}주차"
                add(1, index, "주간", label, review, "weekly")
        monthly = list_recent_monthlies(n=int(counts["monthly"]))
        for index, (year, month) in enumerate(monthly):
            review = find_monthly_review(year, month)
            if review:
                label = f"{year}.{month:02d}"
                add(2, index, "월간", label, review, "monthly")
        quarterly = list_recent_quarterlies(n=int(counts["quarterly"]))
        for index, (year, quarter) in enumerate(quarterly):
            review = find_quarterly_review(year, quarter)
            if review:
                label = f"{year}년 Q{quarter}"
                add(3, index, "분기", label, review, "quarterly")
    except Exception as exc:
        return f"[일지 컨텍스트 탐색 실패: {exc}]", [], [], []

    if not blocks:
        fixed.append("(기본 선택 범위에서 작성된 일지 없음)")
    for kind, label in (("주간", "weekly"), ("월간", "monthly"), ("분기", "quarterly")):
        if not any(block["src"].get("kind") == kind for block in blocks):
            fixed.append(f"[일지 결손] 최신 {kind} 일지를 찾지 못함")
            excluded.append({"kind": kind, "reason": "NOT_AVAILABLE"})
    if include_commander_notes:
        blocks.extend(_commander_note_blocks(counts))
    return "\n".join(fixed), [block["src"] for block in blocks], blocks, excluded


def _apply_journal_budget(
    blocks: list[dict], fixed_chars: int, budget_chars: int,
) -> tuple[list[dict], list[dict]]:
    """최신 주·월·분기의 존재를 보존하되 보조 원문이 계산을 막지 않게 한다.

    오래된 선택 일지는 먼저 제외한다. 그래도 부족하면 최신 주·월·분기 원문을
    공평하게 축약하며, 극단적으로 예산이 작을 때도 기간·파일·해시 메타데이터는
    남긴다. DecisionPacket은 이 텍스트와 별도 필드이므로 일지 원문 부족을 이유로
    실행 권위 패킷을 폐기하지 않는다.
    """
    kept = [
        {**block, "src": dict(block.get("src") or {})}
        for block in blocks
    ]
    total = fixed_chars + sum(len(block.get("text") or "") for block in kept)
    if total <= budget_chars:
        for block in kept:
            block["src"].setdefault("representation", "FULL")
        return kept, []
    optional = sorted(
        [block for block in kept if not block.get("required_horizon")],
        key=lambda block: block.get("drop_rank", (0, 0, 0)),
    )
    dropped: list[dict] = []
    for block in optional:
        if total <= budget_chars:
            break
        kept.remove(block)
        dropped.append(block)
        total -= len(block.get("text") or "")

    required = [block for block in kept if block.get("required_horizon")]
    optional_kept_chars = sum(
        len(block.get("text") or "")
        for block in kept if not block.get("required_horizon")
    )
    raw_available = max(
        0,
        int(budget_chars) - int(fixed_chars) - optional_kept_chars,
    )
    assembly_buffer = min(
        JOURNAL_BUDGET_BUFFER_CHARS,
        max(0, raw_available // 10),
    )
    available = max(0, raw_available - assembly_buffer)
    required_chars = sum(len(block.get("text") or "") for block in required)
    if required and required_chars > available:
        base = min(JOURNAL_METADATA_MIN_CHARS, available // len(required))
        allocations = [min(len(block.get("text") or ""), base) for block in required]
        remaining = max(0, available - sum(allocations))
        while remaining > 0:
            active = [
                idx for idx, block in enumerate(required)
                if allocations[idx] < len(block.get("text") or "")
            ]
            if not active:
                break
            share = max(1, remaining // len(active))
            progressed = 0
            for idx in active:
                need = len(required[idx].get("text") or "") - allocations[idx]
                add = min(need, share, remaining)
                allocations[idx] += add
                remaining -= add
                progressed += add
                if remaining <= 0:
                    break
            if progressed <= 0:
                break

        for block, limit in zip(required, allocations):
            text = str(block.get("text") or "")
            source = block["src"]
            kind = str(source.get("kind") or "일지")
            period = str(source.get("period") or "unknown")
            digest = str(source.get("sha256") or "")
            metadata = (
                f"\n--- {kind} {period} ---\n"
                "[컨텍스트 예산으로 원문 대신 메타데이터만 포함] "
                f"파일 {source.get('file') or 'unknown'} · "
                f"원문 {int(source.get('original_characters') or 0):,}자"
                + (f" · SHA256 {digest[:12]}" if digest else "")
            )
            if limit < JOURNAL_METADATA_MIN_CHARS:
                replacement = _clip_text_to_budget(metadata, limit)
                representation = "METADATA_ONLY"
            else:
                replacement = _clip_text_to_budget(text, limit)
                representation = "TRUNCATED"
            # 이 단계가 다시 축약하면 이전 선택 위치가 최종 전달 범위를 인증하지 않는다.
            source["selected_spans_before_budget_reduction"] = source.pop("selected_spans", [])
            source["final_spans_verified"] = False
            block["text"] = replacement
            source["sent_characters"] = len(replacement)
            source["representation"] = representation
            source["reduction_reason"] = "CONTEXT_BUDGET_REPRESENTATION_REDUCED"
    for block in kept:
        block["src"].setdefault("representation", "FULL")
    return kept, dropped


def _clip_text_to_budget(text: str, limit: int) -> str:
    """헤더와 최근 결론을 함께 남기는 결정론적 문자 예산 축약."""
    raw = str(text or "")
    cap = max(0, int(limit))
    if len(raw) <= cap:
        return raw
    if cap <= 0:
        return ""
    marker = "\n[중간 내용 예산상 생략]\n"
    if cap <= len(marker) + 8:
        return raw[:cap]
    body = cap - len(marker)
    head = max(1, body * 2 // 5)
    tail = max(1, body - head)
    return raw[:head] + marker + raw[-tail:]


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
    journal_profile: str = "balanced",
    include_commander_notes: bool = False,
    transport_profile: Literal["full", "compact"] = "full",
) -> dict:
    """한 번의 DB 읽기로 만든 DecisionPacket과 설명 문맥을 함께 반환한다."""
    if transport_profile not in NATIVE_TRANSPORT_PROFILES:
        raise NativeContextBundleError(
            f"unsupported native transport profile: {transport_profile}")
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
    methodology_original_characters = len(methodology_text)
    trades_original_characters = len(trades_text)
    trade_records_available_count = len(trade_records)
    journal_scaffold, _journal_sources, journal_blocks, profile_excluded = (
        _journal_context(journal_profile, include_commander_notes)
    )
    if transport_profile == "compact":
        # DecisionPacket과 고정 세션은 그대로 보존하고, 15만 자 MCP 전송 한도에
        # 영향을 주는 낮은 권위의 원문만 결정론적으로 줄인다. 이 경로는 계산 실패나
        # 재시도가 아니라 동일 패킷의 전송 표현 변경이다.
        budget = max(1_500, int(max_selected_context_chars))
        scaffold_chars = (
            len(journal_scaffold)
            + len(
                "DecisionPacket v1은 이 번들의 별도 structured 필드이며 실행 권위다. "
                "아래 텍스트는 설명용 보조 근거다."
            )
            + 64
        )
        journal_reserve = min(
            sum(len(block["text"]) for block in journal_blocks) + JOURNAL_BUDGET_BUFFER_CHARS,
            max(500, budget // 2),
        )
        fixed_evidence_budget = max(
            400, budget - scaffold_chars - journal_reserve)
        methodology_budget = max(250, fixed_evidence_budget * 3 // 4)
        trades_budget = max(150, fixed_evidence_budget - methodology_budget)
        methodology_text = _clip_text_to_budget(
            methodology_text, methodology_budget)
        if trade_records:
            trade_records = list(trade_records[:10])
            trades_text = format_trade_records(trade_records)
            # Drop complete oldest rows, not text fragments with stale row metadata.
            while trade_records and len(trades_text) > trades_budget:
                trade_records.pop()
                trades_text = format_trade_records(trade_records)
            if not trade_records:
                trades_text = "[매매 기록] 전송 예산으로 체결 원문 제외"
        else:
            trades_text = _clip_text_to_budget(trades_text, trades_budget)
        for source in methodology_sources:
            source["transport_representation"] = (
                "TRUNCATED"
                if len(methodology_text) < methodology_original_characters
                else "FULL"
            )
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
    kept, dropped = _apply_journal_budget(
        journal_blocks,
        fixed_chars,
        int(max_selected_context_chars),
    )
    selected_parts = [text for _, text in fixed_sections]
    if dropped:
        selected_parts.append(
            "[컨텍스트 예산 감축] 선택 일지 "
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
    dropped_sources = [
        {**item["src"], "reason": "CONTEXT_BUDGET"} for item in dropped
    ]
    reduced_sources = [
        {**item, "reason": item.get("reduction_reason")
         or "CONTEXT_BUDGET_REPRESENTATION_REDUCED"}
        for item in kept_sources
        if str(item.get("representation") or "FULL") != "FULL"
    ]
    context_fingerprint = hashlib.sha256(
        selected_text.encode("utf-8")
    ).hexdigest()
    journal_horizons = {
        "weekly": any(item.get("kind") == "주간" for item in kept_sources),
        "monthly": any(item.get("kind") == "월간" for item in kept_sources),
        "quarterly": any(item.get("kind") == "분기" for item in kept_sources),
    }
    journal_representations = {
        str(item.get("representation") or "FULL") for item in kept_sources
    }
    if not all(journal_horizons.values()):
        journal_state = "INCOMPLETE"
    elif "METADATA_ONLY" in journal_representations:
        journal_state = "METADATA_ONLY"
    elif "TRUNCATED" in journal_representations:
        journal_state = "TRUNCATED"
    elif dropped_sources:
        journal_state = "REDUCED"
    else:
        journal_state = "OK"
    source_health = {
        "trade_history": {
            "state": (
                "ERROR" if trades_text.startswith("[매매 기록 로드 실패:")
                else "TRUNCATED"
                if (
                    len(trades_text) < trades_original_characters
                    or len(trade_records) < trade_records_available_count
                )
                else "EMPTY" if not trade_records else "OK"),
            "included_count": len(trade_records),
            "available_count": trade_records_available_count,
            "original_characters": trades_original_characters,
            "sent_characters": len(trades_text),
            "latest_trade_date": (
                trade_records[0].get("날짜") if trade_records else None),
            "filter": "EXCLUDE_CASH_AND_AUTO_CASH",
        },
        "journals": {
            "state": journal_state,
            "included_count": len(kept_sources),
            "required_horizons": journal_horizons,
            "profile_excluded_count": len(profile_excluded),
            "budget_dropped_count": len(dropped_sources),
            "representation_counts": {
                state: sum(
                    1 for item in kept_sources
                    if str(item.get("representation") or "FULL") == state
                )
                for state in ("FULL", "TRUNCATED", "METADATA_ONLY")
            },
        },
    }
    journal_delivery = {
        "scope": "CURRENT_CONTEXT_CALL_ONLY",
        "result_packet_id": packet_id,
        "profile": journal_profile,
        "state": journal_state,
        "selected_context_characters": len(selected_text),
        "selected_context_budget_characters": int(max_selected_context_chars),
        "included_count": len(kept_sources),
        "representation_counts": dict(source_health["journals"]["representation_counts"]),
        "budget_reduced_count": len(reduced_sources),
        "budget_dropped_count": len(dropped_sources),
        "profile_excluded_count": len(profile_excluded),
        "calculation_authority_preserved": True,
        "calculation_policy": "CONTINUE_WITH_DECISION_PACKET",
        "user_instruction_required": False,
        "transport_profile": transport_profile,
    }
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
        "journal_profile": journal_profile,
        "transport_profile": transport_profile,
        "methodology_original_characters": methodology_original_characters,
        "methodology_sent_characters": len(methodology_text),
        "journal_policy": {
            "default_scope": "LATEST_WEEK_MONTH_QUARTER_ONLY",
            "daily_broadcast_history_requires_explicit_request": True,
            "excluded_bodies_read": False,
            "minimum_horizon_reserve": {"weekly": 1, "monthly": 1, "quarterly": 1},
            "selected_counts": JOURNAL_PROFILES[journal_profile]["counts"],
            "include_commander_notes": bool(include_commander_notes),
            "authority": "EXPLANATION_EVIDENCE_ONLY",
        },
        "trade_records": trade_records,
        "source_health": source_health,
        "journal_delivery": journal_delivery,
        "budget_dropped": dropped_sources,
        "budget_reduced": reduced_sources,
        "profile_excluded": profile_excluded,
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
        "advisor_identity": native_advisor_identity(),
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
            "journal_profile": journal_profile,
            "transport_profile": transport_profile,
        },
        "journal_delivery": journal_delivery,
        "context_delivery": {
            "state": (
                "TRANSPORT_COMPACT" if transport_profile == "compact" else "FULL"
            ),
            "reason": (
                "MCP_TOOL_OUTPUT_BUDGET"
                if transport_profile == "compact" else None
            ),
            "calculation_authority_preserved": True,
            "decision_packet_preserved": True,
            "user_instruction_required": False,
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
