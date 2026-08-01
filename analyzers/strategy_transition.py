"""adaptive_growth_v1 단계 전환의 읽기 전용 제어 계층.

전환안과 ASK 권한을 한 곳에서 계산한다. 이 모듈은 주문을 만들거나 DB 상태를
승격하지 않는다. 실제 매매와 생산 권한 변경은 별도 승인 절차의 책임이다.
"""

from __future__ import annotations

from datetime import date
from typing import Mapping

from config import ADAPTIVE_GROWTH_POLICY, LIVE_STRATEGY_POLICY
from numeric_utils import finite_or_none


PHASE_SEQUENCE = (
    "M0_DESIGN_SHADOW",
    "M1_TRANSITION_PLAN",
    "M2_STRUCTURE_READY",
    "M3_MOMENTUM_SHADOW",
    "M4_EXECUTION_READY",
    "FULLY_LIVE",
)

_OPERATIONAL_CHECKS = (
    "holdings_reconciled",
    "cash_reconciled",
    "settlement_reconciled",
    "accounting_denominator_valid",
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
    checks.update({name: bool(structure_checks.get(name)) for name in _OPERATIONAL_CHECKS})
    return {
        "ready_for_transition_plan": all(checks.values()),
        "checks": checks,
        "failed_checks": [name for name, passed in checks.items() if not passed],
        "structure_target_checks_deferred": [
            name for name, passed in structure_checks.items()
            if name not in _OPERATIONAL_CHECKS and not passed
        ],
        "automatic_phase_advance": False,
    }


def _state_aware_qqqm_transition_floor(snapshot: Mapping) -> float:
    """초기 8% 기준과 Orange/Red 상태 목표의 모순을 피하는 최소 전환선."""
    band = ((snapshot.get("bands") or {}).get("QQQM") or {})
    target = finite_or_none(band.get("target"))
    return min(0.08, max(0.0, float(target or 0.0)))


def build_structure_transition_plan(snapshot: Mapping | None) -> dict:
    """M1 검토용 구조 전환 초안. 주문 수량이나 실행 권한은 만들지 않는다."""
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
            "reason": reason,
        })

    qqqm_floor = _state_aware_qqqm_transition_floor(snap)
    if weights and total:
        cta = weights.get("CTA", 0.0)
        if cta > 0.05 + 1e-9:
            add_action("CTA", "REVIEW_TRIM", 0.05, "Legacy Sleeve 전환 상한 5%")
        qual = weights.get("QUAL", 0.0)
        if qual > 1e-9:
            add_action("QUAL", "REVIEW_EXIT", 0.0, "새 정책 생산 목표 0%")

        if weights.get("QQQM", 0.0) < qqqm_floor - 1e-9:
            add_action(
                "QQQM", "REVIEW_RAISE", qqqm_floor,
                "초기 8% 기준과 현재 상태 목표 중 낮은 값까지 구조 확보",
            )

        for ticker in ADAPTIVE_GROWTH_POLICY["permanent_core"]:
            band = bands.get(ticker) or {}
            floor = finite_or_none(band.get("hard_floor"))
            if floor is not None and weights.get(ticker, 0.0) < floor - 1e-9:
                add_action(
                    ticker, "REVIEW_RESTORE_FLOOR", float(floor),
                    "영구 코어 Hard Floor 복원")

        qld_cap = finite_or_none((snap.get("qld_effective_cap") or {}).get("cap"))
        if qld_cap is not None and weights.get("QLD", 0.0) > qld_cap + 1e-9:
            add_action("QLD", "REVIEW_TRIM_CAP", float(qld_cap), "현재 QLD 실효 Hard Cap")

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
    return {
        "state": state,
        "review_only": True,
        "orders_enabled": False,
        "orders": [],
        "as_of_date": snap.get("as_of_date"),
        "market_state": snap.get("market_state"),
        "evidence_readiness": evidence,
        "actions": actions,
        "action_count": len(actions),
        "qqqm_transition_floor_pct": round(qqqm_floor * 100.0, 4),
        "missing_inputs": evidence["failed_checks"],
        "next_step": (
            "현금·보유·결제 대사와 데이터 품질을 먼저 복구"
            if state == "BLOCKED_INPUT"
            else "사령관 검토 전에는 실행하지 않음"
        ),
    }


def resolve_strategy_authority(
    snapshot: Mapping | None,
    migration_state: Mapping | None,
) -> dict:
    """ASK/화면이 사용할 단일 생산 정책 권한을 fail-closed로 결정한다."""
    snap = snapshot or {}
    state = migration_state or {}
    phase = str(state.get("phase") or snap.get("migration_phase") or "M0_DESIGN_SHADOW")
    adaptive_checks = {
        "phase_fully_live": phase == "FULLY_LIVE",
        "structure_ready": bool(state.get("structure_ready")),
        "momentum_ready": bool(state.get("momentum_ready")),
        "execution_ready": bool(state.get("execution_ready")),
        "fully_live_flag": bool(state.get("fully_live")),
        "snapshot_adaptive_live": snap.get("mode") == "adaptive_live",
        "snapshot_orders_enabled": snap.get("orders_enabled") is True,
        "policy_version_match": snap.get("policy_version") == ADAPTIVE_GROWTH_POLICY["policy_version"],
    }
    adaptive_live = all(adaptive_checks.values())
    return {
        "production_policy_version": (
            ADAPTIVE_GROWTH_POLICY["policy_version"]
            if adaptive_live else LIVE_STRATEGY_POLICY["policy_version"]
        ),
        "candidate_policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
        "phase": phase,
        "adaptive_live": adaptive_live,
        "orders_enabled": adaptive_live,
        "authority_checks": adaptive_checks,
        "failed_activation_checks": [
            name for name, passed in adaptive_checks.items() if not passed
        ],
        "fallback_reason": None if adaptive_live else "adaptive activation contract incomplete",
    }


def strategy_authority_context(snapshot: Mapping | None, migration_state: Mapping | None) -> str:
    """모든 ASK 공급자에 동일하게 주입할 짧은 권한 설명."""
    authority = resolve_strategy_authority(snapshot, migration_state)
    plan = (snapshot or {}).get("transition_plan") or build_structure_transition_plan(snapshot)
    return (
        f"생산={authority['production_policy_version']} | "
        f"후보={authority['candidate_policy_version']} | phase={authority['phase']} | "
        f"adaptive_live={authority['adaptive_live']} | "
        f"orders_enabled={authority['orders_enabled']} | "
        f"전환안={plan.get('state')}({plan.get('action_count', 0)}건) | "
        "표시된 생산 정책만 실제 주문 판단에 사용"
    )
