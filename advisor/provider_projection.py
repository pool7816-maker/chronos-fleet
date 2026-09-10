"""구독형 AI 설명에 필요한 DecisionPacket의 검증된 최소 투영."""

from __future__ import annotations

from typing import Any, Mapping

from advisor.contracts import canonical_json, normalize_json_value


PROVIDER_BRIEF_SCHEMA_VERSION = "chronos.provider_decision_brief.v1"


def _rounded(value: Any) -> Any:
    """설명용 payload의 부동소수 노이즈만 제거한다."""
    if isinstance(value, Mapping):
        return {str(key): _rounded(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_rounded(item) for item in value]
    if isinstance(value, float):
        return round(value, 4)
    return value


def _pick(source: Mapping[str, Any] | None, *keys: str) -> dict:
    raw = dict(source or {})
    return {key: raw.get(key) for key in keys if key in raw}


def build_provider_decision_brief(packet: Mapping[str, Any]) -> dict:
    """전체 패킷을 로컬에 보존하고 공급자에는 답변 필요 필드만 투영한다."""
    identity = dict(packet.get("identity") or {})
    authority = dict(packet.get("authority") or {})
    production = dict(authority.get("production") or {})
    destination = dict(authority.get("destination") or {})
    data_quality = dict(packet.get("data_quality") or {})
    market = dict(packet.get("market") or {})
    portfolio = dict(packet.get("portfolio") or {})
    tactics = dict(packet.get("tactics") or {})
    execution = dict(packet.get("execution") or {})
    execution_plan = dict(execution.get("plan") or {})
    basis = dict(execution_plan.get("tax_basis_evidence") or {})
    if not basis:
        tax = dict(execution_plan.get("tax_preview") or {})
        basis = {
            "status": tax.get("status") or "UNAVAILABLE",
            "current_profit_claim_allowed": False,
            "average_cost_claim_allowed": False,
            "reason": "브로커 평단과 전체 FIFO 로트 완전성은 별도 증거가 필요",
        }
    methodology = dict(packet.get("methodology") or {})
    health = dict(data_quality.get("health") or {})

    brief = {
        "schema_version": PROVIDER_BRIEF_SCHEMA_VERSION,
        "identity": _pick(
            identity, "packet_id", "packet_hash", "as_of", "built_at"),
        "time_basis": packet.get("time_basis") or {},
        "authority": {
            "production": _pick(
                production, "policy_version", "authority", "actions"),
            "destination": _pick(
                destination, "policy_version", "authority", "market_state",
                "bands", "long_term_direction", "question_plan"),
            **_pick(
                authority, "migration_phase", "adaptive_production",
                "policy_authority", "execution_mode", "adaptive_live",
                "candidate_orders_enabled", "failed_activation_checks",
                "failed_fully_live_checks", "strategy_acceptance",
                "conflict_count"),
        },
        "data_quality": {
            **_pick(
                data_quality, "level", "actions_usable", "source_as_of",
                "portfolio_revision"),
            "label": (data_quality.get("detail") or {}).get("label"),
            "price_freshness": (data_quality.get("detail") or {}).get("price_freshness") or {},
            "health": _pick(health, "counts", "highest_severity", "total", "findings"),
        },
        "market": _pick(
            market, "market_state", "economic_quadrant", "label",
            "active_rule", "macro_light", "vix_weather", "qqq_mdd", "vix",
            "gear_state", "crisis_type", "active_overlays", "priority",
            "strategy_controls", "bond_defense_regime",
            "single_confirmation_watch"),
        "portfolio": {
            **_pick(portfolio, "as_of", "revision", "total_value_usd"),
            "cash": portfolio.get("cash") or {},
            "holdings": portfolio.get("holdings") or [],
            "bands": portfolio.get("bands") or {},
            "deep_buy_ammo": portfolio.get("deep_buy_ammo") or {},
            "user_constraints": portfolio.get("user_constraints") or {},
        },
        "tactics": _pick(
            tactics, "active_ids", "active_count", "destination_active_ids",
            "authority", "destination_factor_rotation_enabled"),
        "execution": _pick(
            execution, "state", "intent", "production_gate",
            "provider_may_override", "quantity_authority"),
        "methodology": {
            **_pick(
                methodology, "production_policy_version",
                "destination_policy_version", "archived_policy_version",
                "priority_order"),
            "documents": [
                _pick(item, "ref", "sha256", "authority")
                for item in methodology.get("documents") or []
                if isinstance(item, Mapping)
            ],
        },
    }
    brief["execution"]["tax_basis_evidence"] = basis
    return normalize_json_value(_rounded(brief))


def build_provider_payload(
    *,
    packet: Mapping[str, Any],
    context_envelope: Mapping[str, Any],
    current_question: str,
) -> dict:
    return {
        "decision_brief": build_provider_decision_brief(packet),
        "context_envelope": _rounded(context_envelope),
        "current_question": str(current_question or ""),
    }


def provider_payload_characters(
    *,
    packet: Mapping[str, Any],
    context_envelope: Mapping[str, Any],
    current_question: str,
) -> int:
    return len(canonical_json(build_provider_payload(
        packet=packet,
        context_envelope=context_envelope,
        current_question=current_question,
    )))
