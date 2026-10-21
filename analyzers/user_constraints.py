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

RISK_MODE_DEFAULTS = {
    "max_equity_beta": "UNSET",
    "max_gross_exposure": "UNSET",
    "max_portfolio_mdd_pct": "UNSET",
    "max_nasdaq_equivalent_pct": "UNSET",
    "min_krw_emergency_months": "UNSET",
    "annual_net_contribution_krw": "UNSET",
    "annual_withdrawal_krw": "UNSET",
}

RISK_MODE_OPTIONS = {
    "max_equity_beta": {"UNSET", "FIXED_LIMIT", "OBSERVATION_ONLY"},
    "max_gross_exposure": {"UNSET", "FIXED_LIMIT", "OBSERVATION_ONLY"},
    "max_portfolio_mdd_pct": {
        "UNSET", "FIXED_LIMIT", "OBSERVATION_ONLY", "TACTICAL_LADDER"},
    "max_nasdaq_equivalent_pct": {"UNSET", "FIXED_LIMIT", "OBSERVATION_ONLY"},
    "min_krw_emergency_months": {"UNSET", "INTERNAL_ACCOUNT", "EXTERNAL_RESERVE"},
    "annual_net_contribution_krw": {"UNSET", "FIXED_PLAN", "FLEXIBLE", "NONE_PLANNED"},
    "annual_withdrawal_krw": {"UNSET", "FIXED_PLAN", "FLEXIBLE", "NONE_PLANNED"},
}

_NUMERIC_REQUIRED_MODES = {"FIXED_LIMIT", "INTERNAL_ACCOUNT", "FIXED_PLAN"}

# Presentation labels are shared by the legacy PC panel and the common API.
COST_LABELS = {"commission_bps": "매매 수수료 (bp)", "minimum_commission_usd": "최소 수수료 (USD)", "fx_spread_bps": "환전 스프레드 (bp)"}
RISK_LABELS = {
    "max_equity_beta": "최대 주식 베타", "max_gross_exposure": "최대 총노출 (배)",
    "max_portfolio_mdd_pct": "허용 최대 낙폭 (%)", "max_nasdaq_equivalent_pct": "최대 나스닥 환산노출 (%)",
    "min_krw_emergency_months": "원화 비상자금 최소 개월", "annual_net_contribution_krw": "연간 신규 적립 예정액 (원)",
    "annual_withdrawal_krw": "연간 인출 예정액 (원)",
}
MODE_LABELS = {"UNSET": "미정", "FIXED_LIMIT": "고정 한도", "OBSERVATION_ONLY": "관찰 전용",
    "TACTICAL_LADDER": "MDD 전술 사다리 우선", "INTERNAL_ACCOUNT": "계좌 안에 확보", "EXTERNAL_RESERVE": "계좌 밖에 별도 확보",
    "FIXED_PLAN": "고정 계획", "FLEXIBLE": "유동적", "NONE_PLANNED": "없음"}
MODE_ORDER = tuple(MODE_LABELS)


NUMERIC_REQUIRED_MODES = frozenset(_NUMERIC_REQUIRED_MODES)
MODE_EMPTY_VALUES = {"EXTERNAL_RESERVE": 0.0, "NONE_PLANNED": 0.0}
VALUE_RANGES = {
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
        "risk_modes": dict(RISK_MODE_DEFAULTS),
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
    modes = dict(RISK_MODE_DEFAULTS)
    modes.update({
        str(key): str(value or "UNSET").strip().upper()
        for key, value in dict(raw.get("risk_modes") or {}).items()
        if key in RISK_MODE_DEFAULTS
    })
    # Phase 48 숫자 전용 저장행은 mode 필드가 없다. 기존에 명시 저장된 숫자는
    # 고정값으로 해석해 하위 호환하고, 새 UI에서 의미 mode를 다시 선택할 수 있다.
    if not raw.get("risk_modes"):
        for key in RISK_FIELDS:
            if _number(risks.get(key)) is None:
                continue
            if key in {"max_equity_beta", "max_gross_exposure",
                       "max_portfolio_mdd_pct", "max_nasdaq_equivalent_pct"}:
                modes[key] = "FIXED_LIMIT"
            elif key == "min_krw_emergency_months":
                modes[key] = "INTERNAL_ACCOUNT"
            else:
                modes[key] = "FIXED_PLAN"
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
        "risk_modes": modes,
        "memo": str(raw.get("memo") or ""),
        "updated_at": raw.get("updated_at"),
    }
    validate_user_constraints(normalized)
    return normalized


def validate_user_constraints(bundle: Mapping[str, Any]) -> None:
    costs = bundle.get("execution_costs") or {}
    risks = bundle.get("risk_policy") or {}
    modes = bundle.get("risk_modes") or {}
    errors: list[str] = []
    ranges = VALUE_RANGES
    for key in COST_FIELDS:
        value = _number(costs.get(key))
        low, high = ranges[key]
        if value is None or not low <= value <= high:
            errors.append(f"{key} must be between {low:g} and {high:g}")
    for key in RISK_FIELDS:
        value = _number(risks.get(key))
        mode = str(modes.get(key) or "UNSET").strip().upper()
        if mode not in RISK_MODE_OPTIONS[key]:
            errors.append(f"invalid risk mode for {key}: {mode}")
            continue
        if mode in _NUMERIC_REQUIRED_MODES and value is None:
            errors.append(f"{key} requires a numeric value in {mode} mode")
            continue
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
    modes = normalized["risk_modes"]
    missing_risk = [
        key for key in RISK_FIELDS
        if modes.get(key) == "UNSET"
        or (modes.get(key) in _NUMERIC_REQUIRED_MODES and risk.get(key) is None)
    ]
    return {
        "costs_configured": bool(costs["costs_configured"]),
        "missing_risk_fields": missing_risk,
        "risk_policy_defined": not missing_risk,
        "risk_modes": modes,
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
