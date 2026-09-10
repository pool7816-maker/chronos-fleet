"""새 Codex 세션마다 완결된 설명 문맥을 전달하는 ContextEnvelope v2."""

from __future__ import annotations

import hashlib
from typing import Any, Mapping, Sequence

from advisor.contracts import canonical_json, normalize_json_value


CONTEXT_ENVELOPE_SCHEMA_VERSION = "chronos.context_envelope.v2"
MAX_CONVERSATION_MESSAGES = 4
MAX_CONVERSATION_MESSAGE_CHARS = 2_000


class ContextEnvelopeError(ValueError):
    """문맥 봉투가 불완전하거나 전송 전 변조된 경우."""


def _hashable_envelope(envelope: Mapping[str, Any]) -> dict:
    normalized = normalize_json_value(envelope)
    identity = dict(normalized.get("identity") or {})
    identity.pop("envelope_hash", None)
    identity.pop("envelope_id", None)
    return {**normalized, "identity": identity}


def compute_context_envelope_hash(envelope: Mapping[str, Any]) -> str:
    raw = canonical_json(_hashable_envelope(envelope)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _conversation_excerpt(messages: Sequence[Mapping[str, Any]]) -> list[dict]:
    excerpt = []
    for message in list(messages)[-MAX_CONVERSATION_MESSAGES:]:
        role = "user" if message.get("role") == "user" else "assistant"
        content = str(message.get("content") or "")
        if len(content) > MAX_CONVERSATION_MESSAGE_CHARS:
            content = content[:MAX_CONVERSATION_MESSAGE_CHARS] + "\n[이하 대화 생략]"
        item = {"role": role, "content": content}
        research_packet = message.get("external_research")
        if isinstance(research_packet, Mapping):
            item["external_research"] = normalize_json_value(research_packet)
        excerpt.append(item)
    return excerpt


def build_context_envelope(
    *,
    selected_context: str,
    context_meta: Mapping[str, Any] | None,
    visible_messages: Sequence[Mapping[str, Any]],
    current_question: str,
    packet_identity: Mapping[str, Any],
    built_at: str,
    surface: str = "ask_ephemeral",
    context_profile: str = "ask_selected",
    conversation_transport: str = "embedded_recent_messages",
) -> dict:
    """선택 문맥 전문과 최근 대화를 매 질문에 재전송할 봉투로 고정한다."""
    context_text = str(selected_context or "")
    if not context_text.strip():
        raise ContextEnvelopeError("selected context text is required")
    packet_id = str(packet_identity.get("packet_id") or "")
    if not packet_id:
        raise ContextEnvelopeError("packet identity is required")
    meta = normalize_json_value(dict(context_meta or {}))
    envelope = {
        "identity": {
            "schema_version": CONTEXT_ENVELOPE_SCHEMA_VERSION,
            "built_at": built_at,
            "packet_id": packet_id,
            "surface": str(surface),
            "context_profile": str(context_profile),
        },
        "authority": {
            "execution_authority": "decision_packet",
            "selected_context_role": "explanation_evidence_only",
            "recent_conversation_role": "lower_priority_reference",
        },
        "current_question": str(current_question),
        "selected_context": {
            "text": context_text,
            "characters": len(context_text),
            "sections": meta.get("sections") or [],
            "journal_sources": meta.get("journal_sources") or [],
            "journal_profile": meta.get("journal_profile"),
            "journal_policy": meta.get("journal_policy") or {},
            "profile_excluded": (
                meta.get("profile_excluded") or meta.get("profile_exclusions") or []),
            "trade_records": meta.get("trade_records") or [],
            "source_health": meta.get("source_health") or {},
            "journal_delivery": meta.get("journal_delivery") or {},
            "budget_reduced": meta.get("budget_reduced") or [],
        },
        "conversation": {
            "messages": _conversation_excerpt(visible_messages),
            "limit": MAX_CONVERSATION_MESSAGES,
            "transport": str(conversation_transport),
        },
        "freshness": {
            "context_built_at": meta.get("built_at"),
            "context_fingerprint": meta.get("fingerprint"),
            "refresh_reason": meta.get("refresh_reason"),
        },
        "truncation": {
            "applied": bool(
                meta.get("budget_dropped") or meta.get("budget_reduced")),
            "dropped_sources": meta.get("budget_dropped") or [],
            "reduced_sources": meta.get("budget_reduced") or [],
            "policy": (
                "latest_weekly_monthly_quarterly_reference_reserved_then_"
                "optional_oldest_first_then_required_excerpt_reduced"
            ),
        },
    }
    digest = compute_context_envelope_hash(envelope)
    envelope["identity"]["envelope_hash"] = digest
    envelope["identity"]["envelope_id"] = f"ce_{digest[:16]}"
    validate_context_envelope(envelope, expected_packet_id=packet_id)
    return envelope


def validate_context_envelope(
    envelope: Mapping[str, Any],
    *,
    expected_packet_id: str | None = None,
) -> None:
    identity = envelope.get("identity") or {}
    errors: list[str] = []
    if identity.get("schema_version") != CONTEXT_ENVELOPE_SCHEMA_VERSION:
        errors.append("unsupported context envelope schema")
    if not identity.get("built_at"):
        errors.append("identity.built_at is required")
    if not identity.get("surface"):
        errors.append("identity.surface is required")
    if not identity.get("context_profile"):
        errors.append("identity.context_profile is required")
    packet_id = str(identity.get("packet_id") or "")
    if not packet_id:
        errors.append("identity.packet_id is required")
    if expected_packet_id and packet_id != expected_packet_id:
        errors.append("context envelope packet mismatch")
    selected = envelope.get("selected_context") or {}
    if not str(selected.get("text") or "").strip():
        errors.append("selected_context.text is required")
    conversation = envelope.get("conversation") or {}
    if conversation.get("transport") not in {
        "embedded_recent_messages", "embedded_last_6", "native_client_session",
    }:
        errors.append("unsupported conversation transport")
    actual_hash = str(identity.get("envelope_hash") or "")
    if not actual_hash:
        errors.append("identity.envelope_hash is required")
    elif actual_hash != compute_context_envelope_hash(envelope):
        errors.append("context envelope hash mismatch")
    if actual_hash and identity.get("envelope_id") != f"ce_{actual_hash[:16]}":
        errors.append("context envelope id does not match hash")
    if errors:
        raise ContextEnvelopeError("; ".join(errors))
