"""Chronos 판단 결과를 공급자 중립 DecisionPacket v1으로 조립한다."""

from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Mapping
from zoneinfo import ZoneInfo

from advisor.contracts import finalize_decision_packet
from analyzers.execution_planner import (
    execution_state_blocks_quantity,
    parse_trade_intent,
    resolve_execution_block_reason,
    resolve_effective_execution_state,
)
from analyzers.tactic_registry import TACTIC_REGISTRY, tactic_states
from config import (
    ADAPTIVE_GROWTH_POLICY,
    LEGACY_STRATEGY_POLICY,
    LIVE_STRATEGY_POLICY,
    STRATEGY_MIGRATION_POLICY,
)


_ROOT = Path(__file__).resolve().parents[1]
_METHODOLOGY_FILES = (
    "docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md",
    "docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md",
    "docs/METHODOLOGY_DIGEST.md",
    "docs/THRESHOLDS.md",
)


def _document_evidence() -> list[dict]:
    rows = []
    for relative in _METHODOLOGY_FILES:
        path = _ROOT / relative
        try:
            raw = path.read_bytes()
            rows.append({
                "ref": relative,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "size_bytes": len(raw),
                "authority": "EXECUTION_AUTHORITY",
            })
        except OSError as exc:
            rows.append({
                "ref": relative,
                "sha256": None,
                "size_bytes": None,
                "authority": "EXECUTION_AUTHORITY",
                "error": type(exc).__name__,
            })
    return rows


def _holdings(planning: Mapping) -> list[dict]:
    values = planning.get("market_values") or {}
    prices = planning.get("prices") or {}
    asof = planning.get("price_asof") or {}
    quantities = planning.get("quantities") or {}
    costs = planning.get("average_costs") or {}
    classifications = planning.get("holding_classifications") or {}
    total = float(planning.get("total_value_usd") or 0.0)
    return [
        {
            "ticker": str(ticker),
            "market_value_usd": value,
            "weight_pct": (float(value) / total * 100.0) if total > 0 else None,
            "price_usd": prices.get(ticker),
            "price_asof": asof.get(ticker),
            "shares": quantities.get(ticker),
            "avg_cost_usd": costs.get(ticker),
            "cost_basis_source": "RECORDED_POSITION_AVERAGE_NOT_FIFO_TAX_BASIS",
            "classification": classifications.get(ticker),
        }
        for ticker, value in sorted(values.items())
    ]


def assemble_decision_packet(
    question: str,
    *,
    regime: Mapping,
    operations_snapshot: Mapping,
    planning_context: Mapping,
    intent: Mapping | None = None,
    execution_plan: Mapping | None = None,
    built_at: str | None = None,
) -> dict:
    """이미 계산된 읽기 전용 결과를 단일 패킷으로 조립한다."""
    r = dict(regime or {})
    ops = dict(operations_snapshot or {})
    planning = dict(planning_context or {})
    intent = dict(intent or parse_trade_intent(question))
    plan = dict(execution_plan or {})
    production_gate = dict(ops.get("execution") or {})
    _, production_gate_blocked = resolve_effective_execution_state(
        production_gate=production_gate,
    )
    if production_gate_blocked:
        # 상위 게이트가 닫힌 패킷은 이전 계획의 identity를 검증·재봉인하지도 않는다.
        # 차단 근거만 보존하고 수량 본문은 즉시 폐기한다.
        plan = {}
    if plan:
        from analyzers.execution_lineage import (
            finalize_execution_plan,
            normalize_json_value,
            validate_execution_plan_identity,
        )

        has_id = bool(plan.get("plan_id"))
        has_hash = bool(plan.get("plan_hash"))
        if has_id != has_hash:
            raise ValueError("execution plan identity incomplete")
        if has_id:
            incoming_validation = validate_execution_plan_identity(plan)
            if not incoming_validation["valid"]:
                raise ValueError("execution plan identity mismatch")
            incoming_matrix = normalize_json_value(plan.get("as_of_matrix") or {})
            current_matrix = normalize_json_value(planning.get("as_of_matrix") or {})
            if incoming_matrix != current_matrix:
                raise ValueError("execution plan context mismatch")
            if plan.get("annex_shadow") != planning.get("annex_shadow"):
                raise ValueError("execution plan shadow reference mismatch")
        if not plan.get("quantity_evidence"):
            plan_state = str(plan.get("state") or "")
            blocked = execution_state_blocks_quantity(plan_state)
            plan["quantity_evidence"] = {
                "status": "UNAVAILABLE" if blocked else "COMPLETE",
                "holdings_source": "authoritative_portfolio_snapshot",
                "price_source": "execution_planner_as_of_matrix",
                "tax_basis_required_for_quantity": False,
                "reason": (
                    "실행 입력이 차단되어 수량을 산출하지 않음"
                    if blocked else "보유수량·가격 증거로 산출하며 FIFO 세금원가와 독립"
                ),
            }
        if not plan.get("tax_basis_evidence"):
            tax = dict(
                plan.get("tax_preview")
                or ((plan.get("shared_source_sale") or {}).get("tax_preview"))
                or {})
            raw_status = str(tax.get("status") or "UNAVAILABLE").upper()
            status = ("COMPLETE" if raw_status == "COMPLETE"
                      else "PARTIAL" if "PARTIAL" in raw_status or raw_status == "KRW_COST_REQUIRED"
                      else "UNAVAILABLE")
            plan["tax_basis_evidence"] = {
                "status": status,
                "fifo_tax_preview_status": raw_status,
                "current_profit_claim_allowed": False,
                "average_cost_claim_allowed": False,
                "reason": "가상 매도 FIFO와 브로커 전체 포지션 평단은 동일 증거가 아님",
            }
        if "annex_generation" in plan and plan.get("annex_generation") != planning.get("annex_generation"):
            raise ValueError("execution plan generation reference mismatch")
        if planning.get("annex_generation") is not None:
            from annex_generation_reference import validate_reference as validate_generation
            plan["annex_generation"] = validate_generation(planning["annex_generation"])
        plan = finalize_execution_plan(plan, planning)
        plan_validation = validate_execution_plan_identity(plan)
        if not plan_validation["valid"]:
            raise ValueError("execution plan identity mismatch")
    authority_raw = dict(ops.get("authority") or {})
    horizons = dict(ops.get("strategy_horizons") or {})
    actual = dict(horizons.get("actual") or {})
    destination = dict(horizons.get("destination") or {})
    source_as_of = dict(ops.get("source_as_of") or {})
    tactics_catalog = list(ops.get("tactics") or tactic_states(r))
    active_tactics = [
        str(item.get("id")) for item in tactics_catalog
        if (
            item.get("destination_active")
            if authority_raw.get("adaptive_production") else item.get("active")
        )
    ]
    transition_plan = dict((ops.get("portfolio") or {}).get("transition") or {})
    migration = dict(ops.get("migration_state") or {})
    generated = built_at or datetime.now(ZoneInfo("Asia/Seoul")).isoformat(
        timespec="microseconds")
    production_actions_usable = production_gate.get("actions_usable", True) is not False
    # 실행 원장이 이미 생성됐어도 최신 포트폴리오·현금→정책 연결이
    # 깨지면 생산 게이트가 계획 상태보다 우선한다. 이전 수량을 재사용하지 않는다.
    execution_state, quantity_blocked = resolve_effective_execution_state(
        plan_state=plan.get("state"),
        production_gate=production_gate,
        intent=intent,
        plan_present=bool(plan),
    )
    blocked_plan_diagnostic = None
    if quantity_blocked and plan:
        blocked_plan_diagnostic = {
            "kind": plan.get("kind"),
            "state": execution_state,
            "reason": resolve_execution_block_reason(
                effective_state=execution_state,
                production_gate=production_gate,
                plan=plan,
                fallback="실행 권위가 수량 계획을 차단함",
            ),
        }
        # 차단 계획의 숫자는 quantity_authority 밖의 plan/question shadow 경로로도
        # 공급자에게 전달하지 않는다. 상태·이유만 진단으로 보존한다.
        plan = {}
    from analyzers.adaptive_engine import plan_question_shadow

    policy_snapshot = dict(ops.get("policy_snapshot") or {})
    qld_effective = (policy_snapshot.get("qld_effective_cap") or {}).get("cap")
    try:
        if quantity_blocked:
            destination_question_plan = {
                "schema_version": "adaptive_question_shadow.v1",
                "policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
                "state": execution_state,
                "reason": "상위 실행 권위가 차단되어 목적지 모의 수량도 계산하지 않음",
                "review_only": True,
                "orders_enabled": False,
            }
        else:
            destination_question_plan = plan_question_shadow(
                intent=intent,
                planning_context=planning,
                market_state=(ops.get("market_context") or {}).get("market_state") or "Green",
                economic_quadrant=(ops.get("market_context") or {}).get("economic_quadrant"),
                qld_effective_cap_pct=(float(qld_effective) * 100.0
                                       if qld_effective is not None else None),
                execution_plan=plan,
            )
        if authority_raw.get("adaptive_production"):
            # 함수명은 하위 호환을 위해 남아 있지만 M1에서는 v2 방향이 생산 권위다.
            # 자동 주문 권한과 혼동하지 않도록 두 상태를 명시적으로 분리한다.
            destination_question_plan = {
                **destination_question_plan,
                "review_only": False,
                "policy_authority": "PRODUCTION_DIRECTION",
                "orders_enabled": False,
            }
    except Exception as exc:
        destination_question_plan = {
            "schema_version": "adaptive_question_shadow.v1",
            "policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
            "state": "BLOCKED_ENGINE",
            "reason": f"신전략 질문별 그림자 계산 실패: {type(exc).__name__}",
            "review_only": True,
            "orders_enabled": False,
        }

    sections = {
        "time_basis": {
            **dict(planning.get("as_of_matrix") or {}),
            "decision_generated_at": generated,
        },
        "question": {
            "raw": question,
            "intent": intent,
        },
        "authority": {
            "production": {
                "policy_version": authority_raw.get("production_policy_version")
                or actual.get("policy_version")
                or LIVE_STRATEGY_POLICY["policy_version"],
                "authority": authority_raw.get("policy_authority")
                or "BLOCKED_POLICY_AUTHORITY",
                "actions": actual.get("actions") or [],
            },
            "destination": {
                "policy_version": authority_raw.get("candidate_policy_version")
                or destination.get("policy_version")
                or ADAPTIVE_GROWTH_POLICY["policy_version"],
                "authority": destination.get("authority") or "REVIEW_ONLY",
                "market_state": destination.get("market_state"),
                "bands": destination.get("bands") or [],
                "long_term_direction": destination.get("long_term_direction"),
                "shadow_decision": destination.get("shadow_decision") or {},
                "question_plan": destination_question_plan,
            },
            "migration_phase": authority_raw.get("phase")
            or migration.get("phase")
            or STRATEGY_MIGRATION_POLICY["default_phase"],
            "adaptive_production": bool(
                authority_raw.get("adaptive_production")),
            "policy_authority": authority_raw.get("policy_authority"),
            "execution_mode": authority_raw.get("execution_mode"),
            "adaptive_live": bool(authority_raw.get("adaptive_live")),
            "candidate_orders_enabled": bool(authority_raw.get("orders_enabled")),
            "activation_checks": authority_raw.get("authority_checks") or {},
            "failed_activation_checks": authority_raw.get(
                "failed_activation_checks") or [],
            "failed_fully_live_checks": authority_raw.get(
                "failed_fully_live_checks") or [],
            "strategy_acceptance": authority_raw.get(
                "strategy_acceptance") or {},
            "conflict_count": horizons.get("conflict_count") or 0,
        },
        "data_quality": {
            "level": (planning.get("data_quality") or {}).get("level") or "unknown",
            "detail": planning.get("data_quality") or {},
            "actions_usable": bool(
                planning.get("actions_usable", False) and production_actions_usable),
            "source_as_of": {
                **source_as_of,
                "market": (planning.get("as_of_matrix") or {}).get("market_observation_date"),
                "market_materialization": (planning.get("as_of_matrix") or {}).get(
                    "market_materialization_date"),
            },
            "portfolio_revision": planning.get("portfolio_revision"),
            "health": ops.get("health") or {},
        },
        "market": {
            **dict(ops.get("market_context") or {}),
            "priority": planning.get("priority"),
            "annex_d_4tier": r.get("annex_d_4tier") or {},
            "single_confirmation_watch": (
                (r.get("annex_d_4tier") or {}).get(
                    "single_confirmation_watch") or {}
            ),
            "layer0": r.get("layer0") or {},
            "layer1": r.get("layer1") or {},
            "strategy_controls": planning.get("strategy_controls") or {},
        },
        "portfolio": {
            "as_of": planning.get("portfolio_asof") or source_as_of.get("portfolio"),
            "revision": planning.get("portfolio_revision"),
            "total_value_usd": planning.get("total_value_usd"),
            "cash": {
                "settled_available_usd": planning.get("cash_usd"),
                "accounting_usd": planning.get("cash_accounting_usd"),
                "reconciliation": planning.get("cash_reconciliation") or {},
            },
            "holdings": _holdings(planning),
            "bands": planning.get("bands") or {},
            "accounting": (ops.get("portfolio") or {}).get("accounting") or {},
            "structure_blocks": (ops.get("portfolio") or {}).get(
                "structure_blocks") or [],
            "risk_budget": (ops.get("portfolio") or {}).get("risk_budget") or {},
            **({"trim_judgment": ops["portfolio_trim"]} if "portfolio_trim" in ops else {}),
            "deep_buy_ammo": planning.get("deep_buy_ammo") or {},
            "user_constraints": transition_plan.get("user_inputs") or {},
        },
        "tactics": {
            "catalog": tactics_catalog,
            "expected_ids": [str(item["id"]) for item in TACTIC_REGISTRY],
            "active_ids": active_tactics,
            "active_count": len(active_tactics),
            "destination_enabled_ids": [
                str(item.get("id")) for item in tactics_catalog
                if item.get("destination_enabled")
            ],
            "destination_active_ids": [
                str(item.get("id")) for item in tactics_catalog
                if item.get("destination_active")
            ],
            "authority": "EXPLANATORY_WITH_OVERRIDE_EVIDENCE",
            "destination_factor_rotation_enabled": bool(
                ((destination.get("shadow_decision") or {}).get(
                    "factor_rotation_enabled"))),
        },
        "transition": {
            "migration_state": migration,
            "plan": transition_plan,
            "strategy_horizons": horizons,
            "automatic_promotion": False,
        },
        "execution": {
            "state": execution_state,
            "intent": intent,
            "plan": plan or None,
            "plan_diagnostic": blocked_plan_diagnostic,
            "production_gate": production_gate,
            "provider_may_override": False,
            "quantity_authority": (
                {
                    "plan_id": plan.get("plan_id"),
                    "plan_hash": plan.get("plan_hash"),
                    "hash_verified": True,
                    "rule": "LOCAL_CALCULATOR_ONLY",
                    "model_arithmetic_allowed": False,
                    "packet_mixing_allowed": False,
                    "canonical_execution_plan": plan,
                } if plan and not quantity_blocked else None
            ),
        },
        "methodology": {
            "production_policy_version": LIVE_STRATEGY_POLICY["policy_version"],
            "destination_policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
            "archived_policy_version": LEGACY_STRATEGY_POLICY["policy_version"],
            "documents": _document_evidence(),
            "priority_order": [
                "DATA_AUTHORITY",
                "VEHICLE_INTEGRITY",
                "PORTFOLIO_RISK",
                "MARKET_AND_CRISIS",
                "TACTIC_OVERRIDES",
                "HARD_FLOOR_CAP",
                "SOFT_BAND_TARGET",
                "EXECUTION_70_30",
                "TAX_AND_COST",
            ],
        },
        "research": {
            "authority": "RESEARCH_ONLY",
            "included": False,
            "results": [],
        },
        "evidence": [
            {
                "ref": "analyzers.regime.run_regime(save=False)",
                "as_of": source_as_of.get("market") or r.get("date"),
                "authority": "EXECUTION_AUTHORITY",
            },
            {
                "ref": "analyzers.operations_console.build_operations_snapshot",
                "as_of": source_as_of,
                "authority": "EXECUTION_AUTHORITY",
            },
            {
                "ref": "analyzers.execution_planner.build_planning_context",
                "as_of": planning.get("built_at"),
                "authority": "EXECUTION_AUTHORITY",
            },
        ],
    }
    as_of = (
        source_as_of.get("portfolio")
        or planning.get("portfolio_asof")
        or source_as_of.get("market")
        or r.get("date")
    )
    if planning.get("annex_shadow") is not None:
        from annex_binding import validate_reference
        sections["annex_shadow"] = validate_reference(planning["annex_shadow"])
    if planning.get("annex_generation") is not None:
        from annex_generation_reference import validate_reference as validate_generation
        sections["annex_generation"] = validate_generation(planning["annex_generation"])
    return finalize_decision_packet(sections, built_at=generated, as_of=as_of)


def build_live_decision_packet(
    question: str,
    *,
    regime: Mapping,
    planning_context: Mapping,
    quadrant_snapshot: Mapping | None = None,
    intent: Mapping | None = None,
    execution_plan: Mapping | None = None,
    built_at: str | None = None,
) -> dict:
    """질문 action 뒤 DB 읽기만 사용해 최신 운용 스냅샷과 패킷을 만든다."""
    from analyzers.operations_console import build_operations_snapshot

    quadrant = dict(quadrant_snapshot or {})
    if not quadrant:
        try:
            from analyzers.period_analytics import get_quadrant_snapshot

            quadrant = get_quadrant_snapshot(period_label="현재") or {}
        except Exception:
            quadrant = {}
    operations = build_operations_snapshot(
        regime=regime,
        quadrant_snapshot=quadrant,
    )
    return assemble_decision_packet(
        question,
        regime=regime,
        operations_snapshot=operations,
        planning_context=planning_context,
        intent=intent,
        execution_plan=execution_plan,
        built_at=built_at,
    )
