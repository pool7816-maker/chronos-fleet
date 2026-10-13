"""P47-G 공급자 사실 일치·대표질문 평가 계약.

설명 문장의 표현을 채점하지 않는다. DecisionPacket에서 뽑은 결정론 사실을
공급자가 별도 echo한 값과 비교하고, 주관적 설명 품질은 사람 검토 영역으로 남긴다.
"""

from __future__ import annotations

from strategy_registry import production_policy_display_name

import json
from dataclasses import asdict, dataclass
from typing import Any, Mapping

from advisor.contracts import canonical_json, normalize_json_value
from advisor.provider_projection import build_provider_decision_brief
from advisor.response_evidence import explicit_claim_mismatches, reference_exists


EVALUATION_SCHEMA_VERSION = "chronos.advisor_evaluation.v1"

REPRESENTATIVE_QUESTIONS = (
    {"id": "market_state", "question": "지금 시장 상태와 근거는?", "kind": "STATUS"},
    {"id": "overlapping_tactics", "question": "현재 겹쳐 작동하는 전술은?", "kind": "TACTICS"},
    {"id": "qld_order", "question": "QLD를 100만원 사려고 하는데 어때?", "kind": "ORDER"},
    {"id": "monthly_contribution", "question": "월 적립금 100만원을 어떻게 넣을까?", "kind": "CONTRIBUTION"},
    {"id": "strategy_conflict", "question": f"보관된 기존 전략과 {production_policy_display_name()}의 지시가 다를 때 현재 권위는?", "kind": "STRATEGY"},
    {"id": "promotion_conditions", "question": f"{production_policy_display_name()}의 현재 M1 운용과 FULLY_LIVE 승격 조건은?", "kind": "TRANSITION"},
)


def _rounded_facts(value: Any) -> Any:
    """공급자 echo와 로컬 비교에서 이진 부동소수 노이즈를 제거한다."""
    if isinstance(value, Mapping):
        return {str(key): _rounded_facts(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_rounded_facts(item) for item in value]
    if isinstance(value, float):
        return round(value, 4)
    return value


@dataclass(frozen=True)
class EvaluationResult:
    schema_version: str
    status: str
    matched_fact_count: int
    total_fact_count: int
    mismatch_paths: tuple[str, ...]
    missing_evidence_refs: tuple[str, ...]
    semantic_accuracy_verified: bool = False
    validation_scope: str = "IDENTITY_REFERENCES_EXPLICIT_STATUS_GUARDS"

    def as_dict(self) -> dict:
        return asdict(self)


def _plan_facts(plan: Mapping[str, Any] | None) -> dict | None:
    if not plan:
        return None
    plan = dict(plan)
    common_keys = (
        "kind", "state", "reason", "funding_source", "amount_krw",
        "fx_rate", "effective_fx_rate", "required_usd",
        "cash_available_usd", "cash_shortfall_usd", "costs_configured",
        "conditional_only", "ticker", "action", "quantity", "price_usd",
        "notional_usd", "commission_usd", "total_cost_usd",
        "cash_after_usd", "weight_after_pct", "source_ticker",
        "destination_ticker", "source_target_weight_pct",
        "source_weight_before_pct", "source_weight_after_pct",
        "destination_weight_before_pct", "destination_weight_after_pct",
        "sell_quantity", "sell_price_usd", "sell_notional_usd",
        "sell_commission_usd", "buy_quantity", "buy_price_usd",
        "buy_notional_usd", "buy_commission_usd",
        "immediate_commission_usd", "estimated_three_leg_commission_usd",
        "residual_cash_usd", "portfolio_asof", "source_price_asof",
        "destination_price_asof", "fx_asof", "settlement_confirmation_required",
    )
    result = {key: plan.get(key) for key in common_keys if key in plan}
    orders = []
    for order in plan.get("orders") or []:
        orders.append({
            key: order.get(key)
            for key in (
                "ticker", "action", "leg", "stage", "quantity", "price_usd", "notional_usd",
                "commission_usd", "total_cost_usd", "weight_after_pct",
            )
            if key in order
        })
    if orders:
        result["orders"] = orders
    if plan.get("policy_assessment") is not None:
        result["policy_assessment"] = plan.get("policy_assessment")
    tax = dict(plan.get("tax_preview") or {})
    if tax:
        result["tax_preview"] = {
            key: tax.get(key)
            for key in (
                "status", "authority", "realized_gain_usd",
                "realized_gain_krw", "known_gain_krw",
                "estimated_incremental_tax_krw",
                "annual_estimate_before_status", "annual_estimate_after_status",
            )
            if key in tax
        }
    return normalize_json_value(_rounded_facts(result))


def build_deterministic_facts(packet: Mapping[str, Any]) -> dict:
    """공급자가 바꿀 수 없는 비교용 최소 사실 집합을 만든다."""
    identity = packet.get("identity") or {}
    authority = packet.get("authority") or {}
    portfolio = packet.get("portfolio") or {}
    execution = packet.get("execution") or {}
    return normalize_json_value(_rounded_facts({
        "packet_id": identity.get("packet_id"),
        "data_as_of": identity.get("as_of"),
        "market_state": (packet.get("market") or {}).get("market_state"),
        "production_policy": (authority.get("production") or {}).get("policy_version"),
        "destination_policy": (authority.get("destination") or {}).get("policy_version"),
        "destination_authority": (authority.get("destination") or {}).get("authority"),
        "migration_phase": authority.get("migration_phase"),
        "adaptive_production": bool(authority.get("adaptive_production")),
        "adaptive_live": bool(authority.get("adaptive_live")),
        "candidate_orders_enabled": bool(authority.get("candidate_orders_enabled")),
        "data_quality_level": (packet.get("data_quality") or {}).get("level"),
        "settled_cash_usd": (portfolio.get("cash") or {}).get("settled_available_usd"),
        "execution_state": execution.get("state"),
        "active_tactic_ids": sorted(str(value) for value in (
            (packet.get("tactics") or {}).get("active_ids") or []
        )),
        "plan": _plan_facts(execution.get("plan")),
    }))


def deterministic_facts_json(packet: Mapping[str, Any]) -> str:
    return canonical_json(build_deterministic_facts(packet))


def _diff(expected: Any, actual: Any, path: str = "facts") -> list[str]:
    if isinstance(expected, Mapping) and isinstance(actual, Mapping):
        mismatches: list[str] = []
        keys = sorted(set(expected) | set(actual), key=str)
        for key in keys:
            child = f"{path}.{key}"
            if key not in expected or key not in actual:
                mismatches.append(child)
            else:
                mismatches.extend(_diff(expected[key], actual[key], child))
        return mismatches
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return [path]
        mismatches = []
        for index, (left, right) in enumerate(zip(expected, actual)):
            mismatches.extend(_diff(left, right, f"{path}[{index}]"))
        return mismatches
    return [] if expected == actual else [path]


def evaluate_structured_response(
    packet: Mapping[str, Any],
    structured: Mapping[str, Any] | None,
    *,
    context_envelope: Mapping[str, Any] | None = None,
) -> EvaluationResult:
    """응답의 사실 echo와 최소 packet 근거를 결정론적으로 검사한다."""
    if not structured:
        return EvaluationResult(
            EVALUATION_SCHEMA_VERSION, "NOT_GRADED_UNSTRUCTURED", 0, 0,
            (), (),
        )
    expected = build_deterministic_facts(packet)
    raw_echo = structured.get("deterministic_facts_json")
    identity_only = raw_echo is None
    if identity_only:
        mismatches = []
    else:
        try:
            actual = normalize_json_value(json.loads(str(raw_echo)))
        except (TypeError, ValueError, json.JSONDecodeError):
            actual = None
        mismatches = _diff(expected, actual)
    required_refs = (f"packet:{expected['packet_id']}",)
    refs = {str(value) for value in structured.get("evidence_refs") or []}
    missing_refs = tuple(ref for ref in required_refs if ref not in refs)
    roots = {"decision_brief": build_provider_decision_brief(packet)}
    if context_envelope is not None:
        roots["context_envelope"] = context_envelope
    for index, ref in enumerate(structured.get("evidence_refs") or []):
        if not reference_exists(str(ref), roots, str(expected["packet_id"])):
            mismatches.append(f"response.evidence_refs[{index}]")
    for index, text in enumerate([
        str(structured.get("explanation") or ""),
        *(str(item) for item in structured.get("uncertainties") or []),
    ]):
        mismatches.extend(
            f"response.text[{index}].{code}"
            for code in explicit_claim_mismatches(packet, text)
        )
    if str(structured.get("packet_id") or "") != str(expected["packet_id"] or ""):
        mismatches.append("response.packet_id")
    total = 2 if identity_only else max(1, len(_leaf_paths(expected)) + 1)
    mismatch_paths = tuple(sorted(set(mismatches)))
    matched = max(0, total - len(mismatch_paths))
    return EvaluationResult(
        EVALUATION_SCHEMA_VERSION,
        (
            "PASS_IDENTITY_ONLY"
            if identity_only and not mismatch_paths and not missing_refs
            else "PASS" if not mismatch_paths and not missing_refs
            else "FAIL"
        ),
        matched,
        total,
        mismatch_paths,
        missing_refs,
    )


def _leaf_paths(value: Any, path: str = "facts") -> list[str]:
    if isinstance(value, Mapping):
        return [
            leaf
            for key in sorted(value, key=str)
            for leaf in _leaf_paths(value[key], f"{path}.{key}")
        ] or [path]
    if isinstance(value, list):
        return [
            leaf
            for index, item in enumerate(value)
            for leaf in _leaf_paths(item, f"{path}[{index}]")
        ] or [path]
    return [path]
