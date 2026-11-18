"""adaptive_growth_v2 단계 전환의 읽기 전용 제어 계층.

전환안과 ASK 권한을 한 곳에서 계산한다. 이 모듈은 주문을 만들거나 DB 상태를
승격하지 않는다. 실제 매매와 생산 권한 변경은 별도 승인 절차의 책임이다.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Mapping
from zoneinfo import ZoneInfo

from config import (
    ADAPTIVE_GROWTH_POLICY,
    ADAPTIVE_RUNTIME_POLICY,
    LEGACY_STRATEGY_POLICY,
    LIVE_STRATEGY_POLICY,
    STRATEGY_ACCEPTANCE_POLICY,
    STRATEGY_MIGRATION_POLICY,
)
from numeric_utils import finite_or_none
from strategy_registry import canonical_migration_phase, destination_strategic_tickers


PHASE_SEQUENCE = tuple(
    str(item["code"]) for item in STRATEGY_MIGRATION_POLICY["phases"]
)


def _snapshot_date_valid_and_not_future(snapshot: Mapping) -> bool:
    raw = str(snapshot.get("as_of_date") or "").strip()
    try:
        parsed = date.fromisoformat(raw)
    except (TypeError, ValueError):
        return False
    return (
        raw == parsed.isoformat()
        and parsed <= datetime.now(ZoneInfo("Asia/Seoul")).date()
    )

_REVIEW_OPERATIONAL_CHECKS = (
    "holdings_reconciled",
    "accounting_denominator_valid",
)
_EXECUTION_ONLY_CHECKS = (
    "cash_reconciled",
    "settlement_reconciled",
)
_BLOCKED_DATA_LEVELS = {"blocked", "unknown", "missing", "error", ""}


def assess_m0_evidence_readiness(snapshot: Mapping | None) -> dict:
    """구조 매매 전 필요한 데이터·회계 증거를 구조 보유조건과 분리한다."""
    snap = snapshot or {}
    structure = snap.get("structure_readiness") or {}
    structure_checks = structure.get("checks") or {}
    accounting = snap.get("portfolio_accounting") or {}
    accounting_total = finite_or_none(accounting.get("total_value_usd"))
    data_level = str(snap.get("data_quality_level") or "").strip().casefold()
    checks = {
        "data_quality_usable": data_level not in _BLOCKED_DATA_LEVELS,
        "snapshot_date_present": bool(snap.get("as_of_date")),
        "portfolio_accounting_available": bool(accounting.get("weights_pct"))
        and accounting_total is not None and accounting_total > 0,
    }
    checks.update({
        name: bool(structure_checks.get(name))
        for name in (*_REVIEW_OPERATIONAL_CHECKS, *_EXECUTION_ONLY_CHECKS)
    })
    review_check_names = (
        "data_quality_usable",
        "snapshot_date_present",
        "portfolio_accounting_available",
        *_REVIEW_OPERATIONAL_CHECKS,
    )
    failed_review_checks = [name for name in review_check_names if not checks[name]]
    return {
        "ready_for_transition_plan": not failed_review_checks,
        "checks": checks,
        "failed_checks": failed_review_checks,
        "execution_deferred_checks": [
            name for name in _EXECUTION_ONLY_CHECKS if not checks[name]
        ],
        "structure_target_checks_deferred": [
            name for name, passed in structure_checks.items()
            if name not in (*_REVIEW_OPERATIONAL_CHECKS, *_EXECUTION_ONLY_CHECKS)
            and not passed
        ],
        "automatic_phase_advance": False,
    }


def _state_aware_growth_bucket_transition_floor(snapshot: Mapping) -> float:
    """QQQM+위성 성장 버킷의 상태별 최소 전환선."""
    band = ((snapshot.get("bands") or {}).get("QQQM") or {})
    target = finite_or_none(band.get("target"))
    return min(0.08, max(0.0, float(target or 0.0)))


def build_structure_transition_plan(
    snapshot: Mapping | None,
    *,
    user_constraints: Mapping | None = None,
) -> dict:
    """M0 구조 갭 초안. M1 주문 수량이나 실행 권한은 만들지 않는다."""
    snap = snapshot or {}
    evidence = assess_m0_evidence_readiness(snap)
    accounting = snap.get("portfolio_accounting") or {}
    weights = {
        str(key).upper(): float(finite_or_none(value) or 0.0) / 100.0
        for key, value in (accounting.get("weights_pct") or {}).items()
    }
    parsed_total = finite_or_none(accounting.get("total_value_usd"))
    total = float(parsed_total) if parsed_total is not None and parsed_total > 0 else None
    bands = snap.get("bands") or {}
    actions = []
    if user_constraints is None:
        from analyzers.user_constraints import default_user_constraints

        # 계산기는 순수 함수로 유지한다. 운영 호출부가 DB에서 읽은 값을 명시 주입한다.
        constraints = default_user_constraints()
    else:
        from analyzers.user_constraints import normalize_user_constraints

        constraints = normalize_user_constraints(user_constraints)
    from analyzers.user_constraints import constraint_readiness, estimate_commission_usd

    input_readiness = constraint_readiness(constraints)
    execution_costs = constraints["execution_costs"]

    def add_action(
        ticker: str,
        action: str,
        target_weight: float,
        reason: str,
        *,
        current_weight: float | None = None,
    ) -> None:
        current = weights.get(ticker, 0.0) if current_weight is None else current_weight
        delta = target_weight - current
        actions.append({
            "ticker": ticker,
            "action": action,
            "current_weight_pct": round(current * 100.0, 4),
            "review_target_weight_pct": round(target_weight * 100.0, 4),
            "delta_weight_pct": round(delta * 100.0, 4),
            "indicative_value_usd": round(abs(delta) * total, 2) if total else None,
            "estimated_commission_usd": (
                round(estimate_commission_usd(abs(delta) * total, execution_costs), 2)
                if total and execution_costs.get("costs_configured") else None
            ),
            "reason": reason,
        })

    growth_bucket_floor = _state_aware_growth_bucket_transition_floor(snap)
    if weights and total:
        qual = weights.get("QUAL", 0.0)
        if qual > 1e-9:
            add_action("QUAL", "REVIEW_EXIT", 0.0, "새 정책 생산 목표 0%")

        strategic = destination_strategic_tickers()
        satellite = sum(value for ticker, value in weights.items()
                        if ticker not in strategic)
        growth_bucket = weights.get("QQQM", 0.0) + satellite
        if growth_bucket < growth_bucket_floor - 1e-9:
            required_qqqm = max(0.0, growth_bucket_floor - satellite)
            add_action(
                "QQQM", "REVIEW_RAISE", required_qqqm,
                "QQQM+위성 통합 성장 버킷을 상태별 최소 전환선까지 확보",
            )

        for ticker in ADAPTIVE_GROWTH_POLICY["permanent_core"]:
            band = bands.get(ticker) or {}
            floor = finite_or_none(band.get("hard_floor"))
            cap = finite_or_none(band.get("hard_cap"))
            soft_max = finite_or_none(band.get("soft_max"))
            current = weights.get(ticker, 0.0)
            if cap is not None and current > cap + 1e-9:
                review_target = min(soft_max, cap) if soft_max is not None else cap
                add_action(
                    ticker, "REVIEW_TRIM_CAP", float(review_target),
                    "영구 코어 Hard Cap 초과 — 유효 밴드까지 축소 검토",
                )
            elif floor is not None and current < floor - 1e-9:
                add_action(
                    ticker, "REVIEW_RESTORE_FLOOR", float(floor),
                    "영구 코어 Hard Floor 복원")

        qld_cap = finite_or_none((snap.get("qld_effective_cap") or {}).get("cap"))
        if qld_cap is not None and weights.get("QLD", 0.0) > qld_cap + 1e-9:
            soft_max = finite_or_none((bands.get("QLD") or {}).get("soft_max"))
            review_target = min(soft_max, qld_cap) if soft_max is not None else qld_cap
            add_action("QLD", "REVIEW_TRIM_CAP", float(review_target), "현재 QLD 실효 Hard Cap")

        cash_target = finite_or_none((bands.get("CASH_EQUIV") or {}).get("target")) or 0.0
        cash_weight = finite_or_none(
            (snap.get("structure_readiness") or {}).get("cash_equiv_weight_pct"))
        if cash_weight is not None and cash_weight / 100.0 < cash_target - 1e-9:
            add_action(
                "CASH_EQUIV", "REVIEW_BUILD_CASH", float(cash_target),
                "현재 상태 사전배치 목표", current_weight=cash_weight / 100.0,
            )

    if not evidence["ready_for_transition_plan"]:
        state = "BLOCKED_INPUT"
    elif not actions:
        state = "REVIEW_NO_STRUCTURAL_ACTION"
    else:
        state = "REVIEW_ONLY"
    buy_actions = {
        "REVIEW_RAISE", "REVIEW_RESTORE_FLOOR", "REVIEW_BUILD_CASH"}
    sell_actions = {"REVIEW_TRIM", "REVIEW_EXIT", "REVIEW_TRIM_CAP"}
    gross_buy = sum(
        float(item["indicative_value_usd"] or 0.0)
        for item in actions if item["action"] in buy_actions)
    gross_sell = sum(
        float(item["indicative_value_usd"] or 0.0)
        for item in actions if item["action"] in sell_actions)
    buy_commission = sum(
        float(item["estimated_commission_usd"] or 0.0)
        for item in actions if item["action"] in buy_actions)
    sell_commission = sum(
        float(item["estimated_commission_usd"] or 0.0)
        for item in actions if item["action"] in sell_actions)
    costs_configured = bool(execution_costs.get("costs_configured"))
    settled_reference = finite_or_none(accounting.get("settled_cash_available_usd"))
    settled_reference = max(0.0, float(settled_reference or 0.0))
    # 구조 초안은 사용자가 기존 현금 사용을 선택했다고 가정하지 않는다. 실제 M1
    # 계산기에서 include_settled_cash를 선택한 경우에만 주문 재원으로 편입한다.
    settled_selected = 0.0
    funding_available = settled_selected + gross_sell
    funding_shortfall = max(0.0, gross_buy - funding_available)
    gross_buy_after_cost = gross_buy + buy_commission
    funding_after_cost = settled_selected + max(0.0, gross_sell - sell_commission)
    shortfall_after_cost = max(0.0, gross_buy_after_cost - funding_after_cost)
    effective_shortfall = shortfall_after_cost if costs_configured else funding_shortfall
    if state == "BLOCKED_INPUT":
        funding_state = "BLOCKED_INPUT"
    elif effective_shortfall > 0.01:
        funding_state = "NEEDS_FUNDING_SOURCE"
    elif costs_configured:
        funding_state = "REVIEW_FUNDED_AFTER_COST"
    else:
        funding_state = "REVIEW_FUNDED_PRE_COST"
    if not evidence["ready_for_transition_plan"]:
        review_state = "BLOCKED_INPUT"
    elif not input_readiness["costs_configured"] and not input_readiness["risk_policy_defined"]:
        review_state = "NEEDS_COSTS_AND_RISK_POLICY"
    elif not input_readiness["costs_configured"]:
        review_state = "NEEDS_COSTS"
    elif not input_readiness["risk_policy_defined"]:
        review_state = "NEEDS_RISK_POLICY"
    else:
        review_state = "READY_FOR_COMMANDER_REVIEW"
    return {
        "state": state,
        "plan_kind": "STRUCTURE_GAP_DRAFT",
        "review_only": True,
        "orders_enabled": False,
        "orders": [],
        "as_of_date": snap.get("as_of_date"),
        "market_state": snap.get("market_state"),
        "evidence_readiness": evidence,
        "actions": actions,
        "action_count": len(actions),
        "growth_bucket_transition_floor_pct": round(
            growth_bucket_floor * 100.0, 4),
        # 구형 소비자 호환 필드. 의미는 v2부터 QQQM 단독이 아니라 통합 버킷이다.
        "qqqm_transition_floor_pct": round(growth_bucket_floor * 100.0, 4),
        "missing_inputs": evidence["failed_checks"],
        "user_inputs": {
            "as_of_date": constraints.get("as_of_date"),
            "review_state": review_state,
            "costs_configured": costs_configured,
            "ready_for_m1_review": input_readiness["ready_for_m1_review"],
            "execution_costs": execution_costs,
            "missing_risk_fields": input_readiness["missing_risk_fields"],
            "risk_policy": constraints["risk_policy"],
            "automatic_phase_advance": False,
        },
        "funding": {
            "state": funding_state,
            "gross_buy_required_usd": round(gross_buy, 2),
            "review_sell_proceeds_usd": round(gross_sell, 2),
            # 호환 필드는 실제 확인된 참고액이다. 초안에 반영된 금액은 selected 필드.
            "settled_cash_available_usd": round(settled_reference, 2),
            "settled_cash_reference_usd": round(settled_reference, 2),
            "settled_cash_selected_usd": round(settled_selected, 2),
            "available_pre_cost_usd": round(funding_available, 2),
            "cash_shortfall_pre_cost_usd": round(funding_shortfall, 2),
            "estimated_buy_commission_usd": (
                round(buy_commission, 2) if costs_configured else None
            ),
            "estimated_sell_commission_usd": (
                round(sell_commission, 2) if costs_configured else None
            ),
            "estimated_total_commission_usd": (
                round(buy_commission + sell_commission, 2)
                if costs_configured else None
            ),
            "buy_required_after_cost_usd": (
                round(gross_buy_after_cost, 2) if costs_configured else None
            ),
            "available_after_sell_cost_usd": (
                round(funding_after_cost, 2) if costs_configured else None
            ),
            "cash_shortfall_after_cost_usd": (
                round(shortfall_after_cost, 2) if costs_configured else None
            ),
            "costs_included": costs_configured,
            "fx_spread_applied": False,
            "fx_note": (
                "신규 원화 자금 선택 시에만 저장된 환전 스프레드를 별도 적용"
            ),
            "options": (
                (
                    (["USE_SETTLED_CASH"] if settled_reference > 0.01 else [])
                    + ["NEW_CASH", "ADDITIONAL_APPROVED_SELL", "DEFER_TRANSITION"]
                )
                if effective_shortfall > 0.01 else []
            ),
        },
        "next_step": (
            "보유·회계 분모와 데이터 품질을 먼저 복구"
            if state == "BLOCKED_INPUT"
            else (
                "주문 비용과 사용자 위험헌법을 입력한 뒤 다시 검토"
                if review_state != "READY_FOR_COMMANDER_REVIEW"
                else (
                    "M1 계산기에서 재원 사용 여부를 선택하고 사령관 승인 전에는 실행하지 않음"
                    if funding_state == "NEEDS_FUNDING_SOURCE"
                    else "사령관 검토 전에는 실행하지 않음"
                )
            )
        ),
    }


def resolve_strategy_authority(
    snapshot: Mapping | None,
    migration_state: Mapping | None,
) -> dict:
    """ASK/화면이 사용할 생산 판단 권한과 주문 권한을 분리해 결정한다."""
    snap = snapshot or {}
    state = migration_state or {}
    phase = canonical_migration_phase(
        state.get("phase") or snap.get("migration_phase")
    )
    fully_live_phase = str(STRATEGY_MIGRATION_POLICY["fully_live_phase"])
    transition_phase = str(
        STRATEGY_MIGRATION_POLICY["production_transition_phase"])
    try:
        transition_activated = (
            PHASE_SEQUENCE.index(phase) >= PHASE_SEQUENCE.index(transition_phase)
        )
    except ValueError:
        transition_activated = False
    production_checks = {
        "snapshot_date_valid_and_not_future": (
            _snapshot_date_valid_and_not_future(snap)),
        "configured_production_policy_match": (
            LIVE_STRATEGY_POLICY["policy_version"]
            == ADAPTIVE_GROWTH_POLICY["policy_version"]
        ),
        "phase_transition_activated": transition_activated,
        "snapshot_transition_mode": snap.get("mode") in {
            "adaptive_transition_live", "adaptive_live",
        },
        "policy_version_match": (
            snap.get("policy_version")
            == ADAPTIVE_GROWTH_POLICY["policy_version"]
        ),
        "runtime_transition_enabled": bool(
            ADAPTIVE_RUNTIME_POLICY["production_transition_enabled"]),
    }
    adaptive_production = all(production_checks.values())
    fully_live_checks = {
        "adaptive_production": adaptive_production,
        "phase_fully_live": phase == fully_live_phase,
        "structure_ready": bool(state.get("structure_ready")),
        "momentum_ready": bool(state.get("momentum_ready")),
        "execution_ready": bool(state.get("execution_ready")),
        "fully_live_flag": bool(state.get("fully_live")),
        "snapshot_adaptive_live": snap.get("mode") == "adaptive_live",
        "snapshot_orders_enabled": snap.get("orders_enabled") is True,
        "runtime_live_execution_enabled": bool(
            ADAPTIVE_RUNTIME_POLICY["live_execution_enabled"]),
        "acceptance_criteria_defined": (
            STRATEGY_ACCEPTANCE_POLICY.get("status") == "DEFINED"
            and all(
                finite_or_none(value) is not None
                for value in (
                    STRATEGY_ACCEPTANCE_POLICY.get("criteria") or {}
                ).values()
            )
        ),
    }
    adaptive_live = all(fully_live_checks.values())
    return {
        "production_policy_version": LIVE_STRATEGY_POLICY["policy_version"],
        "candidate_policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
        "archived_policy_version": LEGACY_STRATEGY_POLICY["policy_version"],
        "phase": phase,
        "adaptive_production": adaptive_production,
        "policy_authority": (
            "PRODUCTION_FULLY_LIVE" if adaptive_live
            else "PRODUCTION_TRANSITION" if adaptive_production
            else "BLOCKED_POLICY_AUTHORITY"
        ),
        "execution_mode": (
            "AUTOMATIC_ENABLED" if adaptive_live else "MANUAL_GATED"
        ),
        "adaptive_live": adaptive_live,
        "orders_enabled": adaptive_live,
        "manual_gated_execution_enabled": bool(
            adaptive_production
            and ADAPTIVE_RUNTIME_POLICY["manual_gated_execution_enabled"]
        ),
        "authority_checks": production_checks,
        "failed_activation_checks": [
            name for name, passed in production_checks.items() if not passed
        ],
        "fully_live_checks": fully_live_checks,
        "failed_fully_live_checks": [
            name for name, passed in fully_live_checks.items() if not passed
        ],
        "strategy_acceptance": {
            **STRATEGY_ACCEPTANCE_POLICY,
            "m1_transition_blocked": bool(
                STRATEGY_ACCEPTANCE_POLICY.get("blocks_m1_transition", False)
            ),
            "fully_live_blocked": not fully_live_checks[
                "acceptance_criteria_defined"
            ],
        },
        "fallback_reason": (
            None if adaptive_production
            else "adaptive production transition contract incomplete; legacy fallback forbidden"
        ),
    }


def strategy_authority_context(snapshot: Mapping | None, migration_state: Mapping | None) -> str:
    """모든 ASK 공급자에 동일하게 주입할 짧은 권한 설명."""
    authority = resolve_strategy_authority(snapshot, migration_state)
    plan = (snapshot or {}).get("transition_plan") or build_structure_transition_plan(snapshot)
    return (
        f"생산={authority['production_policy_version']} | "
        f"후보={authority['candidate_policy_version']} | phase={authority['phase']} | "
        f"policy_authority={authority['policy_authority']} | "
        f"adaptive_live={authority['adaptive_live']} | "
        f"orders_enabled={authority['orders_enabled']} | "
        f"전환안={plan.get('state')}({plan.get('action_count', 0)}건) | "
        f"자금={((plan.get('funding') or {}).get('state'))} "
        f"부족=${float((plan.get('funding') or {}).get('cash_shortfall_pre_cost_usd') or 0):,.2f} | "
        "생산 정책 판단만 사용하며 정수 주문은 canonical plan과 사용자 승인을 별도 확인"
    )
