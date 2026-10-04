"""DecisionPacket과 공급자 adapter의 직렬화 가능한 공통 계약."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any, Mapping, Protocol


DECISION_PACKET_SCHEMA_VERSION = "chronos.decision_packet.v1"
ADVISOR_RESPONSE_SCHEMA_VERSION = "chronos.advisor_response.v3"

REQUIRED_PACKET_SECTIONS = (
    "identity",
    "question",
    "authority",
    "data_quality",
    "market",
    "portfolio",
    "tactics",
    "transition",
    "execution",
    "methodology",
    "research",
    "evidence",
)


class AuthMode(str, Enum):
    SUBSCRIPTION_NATIVE = "subscription_native"
    API_KEY = "api_key"
    LOCAL = "local"


class ProviderHealth(str, Enum):
    READY = "READY"
    LOGIN_REQUIRED = "LOGIN_REQUIRED"
    LIMITED = "LIMITED"
    UNAVAILABLE = "UNAVAILABLE"
    POLICY_UNVERIFIED = "POLICY_UNVERIFIED"
    RATE_LIMITED = "RATE_LIMITED"
    ERROR = "ERROR"


@dataclass(frozen=True)
class ProviderCapabilities:
    structured_output: bool = False
    conversation_resume: bool = False
    local_subscription_auth: bool = False
    tool_calling: bool = False
    usage_reporting: bool = False


@dataclass(frozen=True)
class ProviderStatus:
    provider_id: str
    health: ProviderHealth
    auth_mode: AuthMode
    billing_label: str
    capabilities: ProviderCapabilities = field(default_factory=ProviderCapabilities)
    detail: str | None = None


@dataclass(frozen=True)
class AdvisorRequest:
    request_id: str
    packet: Mapping[str, Any]
    user_prompt: str
    response_schema: Mapping[str, Any]
    timeout_seconds: int = 120
    context_envelope: Mapping[str, Any] | None = None
    model: str | None = None
    reasoning_effort: str | None = None


@dataclass(frozen=True)
class AdvisorResponse:
    request_id: str
    provider: str
    model: str
    auth_mode: AuthMode
    text: str
    structured: Mapping[str, Any] | None = None
    usage: Mapping[str, Any] | None = None
    finish_reason: str = "completed"
    warnings: tuple[str, ...] = ()


class AdvisorProvider(Protocol):
    """월정액·API·로컬 adapter가 구현할 최소 인터페이스."""

    provider_id: str

    def probe(self) -> ProviderStatus: ...

    def invoke(self, request: AdvisorRequest) -> AdvisorResponse: ...

    def cancel(self, request_id: str) -> None: ...


class DecisionPacketError(ValueError):
    """패킷 schema·hash·권위 불변식이 깨졌을 때 발생한다."""


def normalize_json_value(value: Any) -> Any:
    """DB·계산기 결과를 안정적인 JSON 값으로 정규화한다."""
    if is_dataclass(value):
        return normalize_json_value(asdict(value))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {
            str(key): normalize_json_value(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (list, tuple)):
        return [normalize_json_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted((normalize_json_value(item) for item in value), key=str)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def canonical_json(value: Any) -> str:
    return json.dumps(
        normalize_json_value(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hashable_packet(packet: Mapping[str, Any]) -> dict:
    normalized = normalize_json_value(packet)
    identity = dict(normalized.get("identity") or {})
    identity.pop("packet_hash", None)
    identity.pop("packet_id", None)
    return {**normalized, "identity": identity}


def compute_packet_hash(packet: Mapping[str, Any]) -> str:
    raw = canonical_json(_hashable_packet(packet)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def finalize_decision_packet(
    sections: Mapping[str, Any],
    *,
    built_at: str,
    as_of: str | None,
) -> dict:
    """섹션을 정규화하고 재현 가능한 packet ID와 hash를 부여한다."""
    body = normalize_json_value(dict(sections))
    body.pop("identity", None)
    packet = {
        "identity": {
            "schema_version": DECISION_PACKET_SCHEMA_VERSION,
            "built_at": built_at,
            "as_of": as_of,
        },
        **body,
    }
    digest = compute_packet_hash(packet)
    packet["identity"]["packet_hash"] = digest
    packet["identity"]["packet_id"] = f"dp_{digest[:16]}"
    validate_decision_packet(packet)
    return packet


def validate_decision_packet(packet: Mapping[str, Any]) -> None:
    """필수 섹션·권위·실행 상태·hash를 fail-closed로 검증한다."""
    errors: list[str] = []
    for section in REQUIRED_PACKET_SECTIONS:
        if section not in packet:
            errors.append(f"missing section: {section}")

    identity = packet.get("identity") or {}
    if identity.get("schema_version") != DECISION_PACKET_SCHEMA_VERSION:
        errors.append("unsupported decision packet schema")
    if not identity.get("built_at"):
        errors.append("identity.built_at is required")
    actual_hash = str(identity.get("packet_hash") or "")
    if actual_hash and actual_hash != compute_packet_hash(packet):
        errors.append("packet hash mismatch")
    if not actual_hash:
        errors.append("identity.packet_hash is required")
    if actual_hash and identity.get("packet_id") != f"dp_{actual_hash[:16]}":
        errors.append("packet id does not match hash")

    authority = packet.get("authority") or {}
    if not (authority.get("production") or {}).get("policy_version"):
        errors.append("authority.production.policy_version is required")
    if not (authority.get("destination") or {}).get("policy_version"):
        errors.append("authority.destination.policy_version is required")

    execution = packet.get("execution") or {}
    if not execution.get("state"):
        errors.append("execution.state is required")
    plan_raw = execution.get("plan")
    plan = dict(plan_raw) if isinstance(plan_raw, Mapping) else {}
    if plan_raw is not None and not isinstance(plan_raw, Mapping):
        errors.append("execution.plan must be an object or null")
    gate = dict(execution.get("production_gate") or {})
    if execution.get("actions_usable") is False:
        gate["actions_usable"] = False
        gate.setdefault("state", execution.get("state"))
    try:
        from analyzers.execution_planner import resolve_effective_execution_state

        _effective_state, quantity_blocked = resolve_effective_execution_state(
            plan_state=plan.get("state"),
            execution_state=execution.get("state"),
            production_gate=gate,
            intent=execution.get("intent") or {},
            plan_present=bool(plan),
        )
    except Exception as exc:
        quantity_blocked = True
        errors.append(
            "execution quantity-blocking validation failed: "
            + type(exc).__name__
        )

    quantity_raw = execution.get("quantity_authority")
    quantity_authority = (
        dict(quantity_raw) if isinstance(quantity_raw, Mapping) else {}
    )
    if quantity_raw is not None and not isinstance(quantity_raw, Mapping):
        errors.append("execution.quantity_authority must be an object or null")
    if quantity_blocked and quantity_authority:
        errors.append("quantity authority forbidden for blocked execution")
    if quantity_authority:
        canonical_raw = quantity_authority.get("canonical_execution_plan")
        canonical = (
            dict(canonical_raw) if isinstance(canonical_raw, Mapping) else {}
        )
        if not canonical:
            errors.append("quantity authority canonical execution plan is required")
        else:
            try:
                from analyzers.execution_lineage import validate_execution_plan_identity

                validation = validate_execution_plan_identity(canonical)
                if not validation["valid"]:
                    errors.append(
                        "quantity authority canonical plan identity mismatch"
                    )
                if quantity_authority.get("hash_verified") is not True:
                    errors.append("quantity authority hash_verified must be true")
                if quantity_authority.get("plan_id") != validation.get("plan_id"):
                    errors.append("quantity authority plan_id mismatch")
                if quantity_authority.get("plan_hash") != validation.get("plan_hash"):
                    errors.append("quantity authority plan_hash mismatch")
                if not plan or normalize_json_value(plan) != normalize_json_value(canonical):
                    errors.append("quantity authority canonical plan mismatch")
            except Exception as exc:
                errors.append(
                    "quantity authority identity validation failed: "
                    + type(exc).__name__
                )

    tactics = packet.get("tactics") or {}
    catalog = tactics.get("catalog")
    if not isinstance(catalog, list):
        errors.append("tactics.catalog must be a list")
    elif len({str(item.get("id")) for item in catalog}) != len(catalog):
        errors.append("tactics.catalog contains duplicate ids")
    expected_ids = [str(value) for value in tactics.get("expected_ids") or []]
    if expected_ids and [str(item.get("id")) for item in catalog or []] != expected_ids:
        errors.append("tactics.catalog does not match expected_ids")

    if "annex_shadow" in packet or "annex_shadow" in plan:
        try:
            from annex_binding import validate_reference
            validate_reference(packet.get("annex_shadow"))
            if plan and plan.get("annex_shadow") != packet.get("annex_shadow"):
                errors.append("packet/plan annex shadow reference mismatch")
            from research_observations import instant
            if instant(packet["annex_shadow"]["read_at"]) > instant(identity.get("built_at")):
                errors.append("annex shadow reference is newer than packet")
        except (ValueError, TypeError, KeyError):
            errors.append("invalid packet annex shadow reference")

    if "annex_generation" in packet or "annex_generation" in plan:
        try:
            from annex_generation_reference import validate_reference as validate_generation
            validate_generation(packet.get("annex_generation"))
            if plan and plan.get("annex_generation") != packet.get("annex_generation"):
                errors.append("packet/plan generation reference mismatch")
            from research_observations import instant
            if instant(packet["annex_generation"]["read_at"]) > instant(identity.get("built_at")):
                errors.append("generation reference is newer than packet")
        except (ValueError,TypeError,KeyError):
            errors.append("invalid packet generation reference")

    if errors:
        raise DecisionPacketError("; ".join(errors))
