"""외부 웹검색 결과를 Chronos 실행 권위와 분리하는 연구 패킷 계약."""

from __future__ import annotations

import hashlib
from typing import Any, Mapping, Sequence
from urllib.parse import urlsplit

from advisor.contracts import canonical_json, normalize_json_value


EXTERNAL_RESEARCH_SCHEMA_VERSION = "chronos.external_research.v1"
RESEARCH_STATUSES = frozenset({
    "SOURCES_CAPTURED",
    "UNVERIFIED_NO_SOURCES",
    "PROVIDER_FAILED",
})
MAX_RESEARCH_SOURCES = 100
MAX_SEARCH_QUERIES = 20
MAX_SOURCE_URL_CHARS = 2048
MAX_SOURCE_TITLE_CHARS = 300


class ExternalResearchPacketError(ValueError):
    """외부 연구 출처·권위·hash 계약이 깨진 경우."""


def _hashable_packet(packet: Mapping[str, Any]) -> dict:
    normalized = normalize_json_value(packet)
    identity = dict(normalized.get("identity") or {})
    identity.pop("packet_hash", None)
    identity.pop("packet_id", None)
    return {**normalized, "identity": identity}


def compute_external_research_hash(packet: Mapping[str, Any]) -> str:
    return hashlib.sha256(
        canonical_json(_hashable_packet(packet)).encode("utf-8")
    ).hexdigest()


def _normalize_sources(
    sources: Sequence[Mapping[str, Any]],
    *,
    retrieved_at: str,
) -> tuple[list[dict], list[str]]:
    normalized: list[dict] = []
    warnings: list[str] = []
    by_url: dict[str, int] = {}
    for raw in sources:
        if len(normalized) >= MAX_RESEARCH_SOURCES:
            warnings.append("source_limit_applied")
            break
        url = str(raw.get("url") or "").strip()
        if len(url) > MAX_SOURCE_URL_CHARS:
            warnings.append("source_url_too_long")
            continue
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            if url:
                warnings.append(f"invalid_source_url:{url[:120]}")
            continue
        relation = str(raw.get("relation") or "cited")
        if relation not in {"cited", "consulted", "grounded"}:
            relation = "consulted"
        row = {
            "url": url,
            "title": str(raw.get("title") or parsed.netloc)[:MAX_SOURCE_TITLE_CHARS],
            "domain": parsed.netloc.lower(),
            "relation": relation,
            "retrieved_at": retrieved_at,
        }
        if url in by_url:
            existing = normalized[by_url[url]]
            if existing["relation"] == "consulted" and relation != "consulted":
                existing["relation"] = relation
            if existing["title"] == existing["domain"] and row["title"]:
                existing["title"] = row["title"]
            continue
        by_url[url] = len(normalized)
        normalized.append(row)
    return normalized, warnings


def build_external_research_packet(
    *,
    query: str,
    provider: str,
    model: str,
    decision_packet_id: str,
    requested_at: str,
    completed_at: str,
    sources: Sequence[Mapping[str, Any]],
    search_queries: Sequence[str] = (),
    provider_failed: bool = False,
) -> dict:
    """공급자 원시 출처를 검증하고 비권위 연구 패킷으로 봉인한다."""
    decision_id = str(decision_packet_id or "").strip()
    if not decision_id:
        raise ExternalResearchPacketError("decision_packet_id is required")
    normalized_sources, warnings = _normalize_sources(
        sources, retrieved_at=completed_at)
    if provider_failed:
        status = "PROVIDER_FAILED"
    elif normalized_sources:
        status = "SOURCES_CAPTURED"
    else:
        status = "UNVERIFIED_NO_SOURCES"
        warnings.append("web_search_requested_but_no_verifiable_sources")
    packet = {
        "identity": {
            "schema_version": EXTERNAL_RESEARCH_SCHEMA_VERSION,
            "built_at": completed_at,
            "decision_packet_id": decision_id,
        },
        "authority": {
            "level": "RESEARCH_ONLY",
            "may_override_decision_packet": False,
            "may_authorize_order": False,
            "may_change_strategy_state": False,
        },
        "request": {
            "query": str(query),
            "provider": str(provider),
            "model": str(model),
            "requested_at": requested_at,
            "search_queries": list(dict.fromkeys(
                str(value) for value in search_queries if str(value).strip()
            ))[:MAX_SEARCH_QUERIES],
        },
        "result": {
            "status": status,
            "source_count": len(normalized_sources),
            "sources": normalized_sources,
            "citation_scope": "provider_reported_sources_only",
            "warnings": warnings,
        },
    }
    digest = compute_external_research_hash(packet)
    packet["identity"]["packet_hash"] = digest
    packet["identity"]["packet_id"] = f"erp_{digest[:16]}"
    validate_external_research_packet(packet, expected_decision_packet_id=decision_id)
    return packet


def validate_external_research_packet(
    packet: Mapping[str, Any],
    *,
    expected_decision_packet_id: str | None = None,
) -> None:
    identity = packet.get("identity") or {}
    authority = packet.get("authority") or {}
    request = packet.get("request") or {}
    result = packet.get("result") or {}
    errors: list[str] = []
    if identity.get("schema_version") != EXTERNAL_RESEARCH_SCHEMA_VERSION:
        errors.append("unsupported external research schema")
    decision_id = str(identity.get("decision_packet_id") or "")
    if not decision_id:
        errors.append("identity.decision_packet_id is required")
    if not identity.get("built_at"):
        errors.append("identity.built_at is required")
    if expected_decision_packet_id and decision_id != expected_decision_packet_id:
        errors.append("external research decision packet mismatch")
    if authority.get("level") != "RESEARCH_ONLY":
        errors.append("external research authority must be RESEARCH_ONLY")
    if any(authority.get(key) is not False for key in (
        "may_override_decision_packet",
        "may_authorize_order",
        "may_change_strategy_state",
    )):
        errors.append("external research cannot grant execution authority")
    if result.get("status") not in RESEARCH_STATUSES:
        errors.append("unsupported external research status")
    if not request.get("provider") or not request.get("model"):
        errors.append("external research provider and model are required")
    sources = result.get("sources") or []
    if len(sources) > MAX_RESEARCH_SOURCES:
        errors.append("external research source limit exceeded")
    if int(result.get("source_count") or 0) != len(sources):
        errors.append("external research source count mismatch")
    if result.get("status") == "SOURCES_CAPTURED" and not sources:
        errors.append("captured research requires at least one source")
    if result.get("status") == "UNVERIFIED_NO_SOURCES" and sources:
        errors.append("unverified no-sources status cannot contain sources")
    seen_urls: set[str] = set()
    for source in sources:
        parsed = urlsplit(str(source.get("url") or ""))
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            errors.append("external research source URL is unsafe")
            break
        if source.get("url") in seen_urls:
            errors.append("external research contains duplicate source URLs")
            break
        seen_urls.add(str(source.get("url")))
    actual_hash = str(identity.get("packet_hash") or "")
    if not actual_hash:
        errors.append("identity.packet_hash is required")
    elif actual_hash != compute_external_research_hash(packet):
        errors.append("external research hash mismatch")
    if actual_hash and identity.get("packet_id") != f"erp_{actual_hash[:16]}":
        errors.append("external research packet id does not match hash")
    if errors:
        raise ExternalResearchPacketError("; ".join(errors))


def research_history_notice(packet: Mapping[str, Any]) -> str:
    """다음 턴 모델이 과거 외부 결과를 실행 권위로 오인하지 않게 붙이는 표식."""
    identity = packet.get("identity") or {}
    result = packet.get("result") or {}
    return (
        "[ExternalResearchPacket v1 — RESEARCH_ONLY, 실행·전략 권위 없음]\n"
        f"research_packet_id={identity.get('packet_id') or 'unknown'} · "
        f"decision_packet_id={identity.get('decision_packet_id') or 'unknown'} · "
        f"status={result.get('status') or 'unknown'} · "
        f"sources={result.get('source_count') or 0}"
    )
