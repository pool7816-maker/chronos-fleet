"""사용자 주문 비용·위험헌법의 검증과 유효값 합성."""

from __future__ import annotations

from typing import Any, Mapping

from config import ORDER_PLANNER, PORTFOLIO_RISK_POLICY
from numeric_utils import finite_or_none


COST_FIELDS = (
    "commission_bps",
    "minimum_commission_usd",
    "fx_spread_bps",
)
RISK_FIELDS = (
    "max_equity_beta",
    "max_gross_exposure",
    "max_portfolio_mdd_pct",
    "max_nasdaq_equivalent_pct",
    "min_krw_emergency_months",
    "annual_net_contribution_krw",
    "annual_withdrawal_krw",
)


def _number(value: Any) -> float | None:
    parsed = finite_or_none(value)
    return float(parsed) if parsed is not None else None


def default_user_constraints() -> dict:
    return {
        "found": False,
        "as_of_date": None,
        "execution_costs": {
            "costs_configured": bool(ORDER_PLANNER["costs_configured"]),
            **{key: float(ORDER_PLANNER[key]) for key in COST_FIELDS},
        },
        "risk_policy": {
            **dict(PORTFOLIO_RISK_POLICY),
            "observation_only": True,
        },
        "memo": "",
        "updated_at": None,
    }


def normalize_user_constraints(bundle: Mapping[str, Any] | None) -> dict:
    defaults = default_user_constraints()
    raw = dict(bundle or {})
    costs = dict(defaults["execution_costs"])
    costs.update(dict(raw.get("execution_costs") or {}))
    risks = dict(defaults["risk_policy"])
    risks.update(dict(raw.get("risk_policy") or {}))
    normalized = {
        "found": bool(raw.get("found")),
        "as_of_date": raw.get("as_of_date"),
        "execution_costs": {
            "costs_configured": bool(costs.get("costs_configured")),
            **{key: _number(costs.get(key)) for key in COST_FIELDS},
        },
        "risk_policy": {
            "observation_only": True,
            **{key: _number(risks.get(key)) for key in RISK_FIELDS},
        },
        "memo": str(raw.get("memo") or ""),
        "updated_at": raw.get("updated_at"),
    }
    validate_user_constraints(normalized)
    return normalized


def validate_user_constraints(bundle: Mapping[str, Any]) -> None:
    costs = bundle.get("execution_costs") or {}
    risks = bundle.get("risk_policy") or {}
    errors: list[str] = []
    ranges = {
        "commission_bps": (0.0, 500.0),
        "minimum_commission_usd": (0.0, 100.0),
        "fx_spread_bps": (0.0, 1000.0),
        "max_equity_beta": (0.01, 5.0),
        "max_gross_exposure": (0.01, 10.0),
        "max_portfolio_mdd_pct": (-100.0, -0.01),
        "max_nasdaq_equivalent_pct": (0.01, 300.0),
        "min_krw_emergency_months": (0.0, 120.0),
        "annual_net_contribution_krw": (0.0, 100_000_000_000.0),
        "annual_withdrawal_krw": (0.0, 100_000_000_000.0),
    }
    for key in COST_FIELDS:
        value = _number(costs.get(key))
        low, high = ranges[key]
        if value is None or not low <= value <= high:
            errors.append(f"{key} must be between {low:g} and {high:g}")
    for key in RISK_FIELDS:
        value = _number(risks.get(key))
        if value is None:
            continue
        low, high = ranges[key]
        if not low <= value <= high:
            errors.append(f"{key} must be between {low:g} and {high:g}")
    if errors:
        raise ValueError("; ".join(errors))


def constraint_readiness(bundle: Mapping[str, Any] | None) -> dict:
    normalized = normalize_user_constraints(bundle)
    costs = normalized["execution_costs"]
    risk = normalized["risk_policy"]
    missing_risk = [key for key in RISK_FIELDS if risk.get(key) is None]
    return {
        "costs_configured": bool(costs["costs_configured"]),
        "missing_risk_fields": missing_risk,
        "risk_policy_defined": not missing_risk,
        "ready_for_m1_review": bool(costs["costs_configured"] and not missing_risk),
        "automatic_phase_advance": False,
    }


def load_effective_user_constraints() -> dict:
    """저장값이 없으면 명시적 None/미확정 기본값을 반환한다."""
    try:
        from database import load_latest_user_investment_constraints

        stored = load_latest_user_investment_constraints()
    except Exception:
        stored = None
    return normalize_user_constraints(stored)


def estimate_commission_usd(notional_usd: float, costs: Mapping[str, Any]) -> float:
    if notional_usd <= 0:
        return 0.0
    proportional = (
        float(notional_usd) * float(costs.get("commission_bps") or 0.0) / 10_000.0
    )
    return max(float(costs.get("minimum_commission_usd") or 0.0), proportional)
