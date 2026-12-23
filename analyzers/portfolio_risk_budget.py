# ══════════════════════════════════════════════════════════════════════
# analyzers/portfolio_risk_budget.py — Phase 35 포트폴리오 위험예산 그림자
#
# 자본 비중 뒤에 숨은 실질 노출과 사령관 미결 정책을 한 장으로 묶는다.
# 전부 읽기/표시 전용이며 비중·밴드·자동 주문을 바꾸지 않는다.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

from datetime import date
from typing import Mapping, Sequence

from config import (
    ADAPTIVE_GROWTH_POLICY,
    AMMO_FLOOR,
    EXPOSURE_FACTORS,
    PORTFOLIO_RISK_POLICY,
    RULE_REVIEW_POLICY,
)
from numeric_utils import finite_or_none


def exposure_contributions(weights: dict[str, float]) -> list[dict]:
    """티커별 정적 팩터 기여. weights는 퍼센트 단위."""
    rows = []
    default = EXPOSURE_FACTORS["_DEFAULT"]
    for ticker, weight_pct in sorted(weights.items(), key=lambda x: -x[1]):
        weight = float(weight_pct) / 100.0
        factors = EXPOSURE_FACTORS.get(ticker, default)
        rows.append({
            "ticker": ticker,
            "weight_pct": round(float(weight_pct), 2),
            "equity_beta_contrib": round(weight * factors["beta"], 3),
            "gross_contrib": round(weight * factors["gross"], 3),
            "duration_contrib_yr": round(weight * factors["dur"], 2),
            "gold_contrib_pct": round(weight * factors["gold"] * 100.0, 2),
            "trend_contrib_pct": round(weight * factors["trend"] * 100.0, 2),
            "factor_source": "config" if ticker in EXPOSURE_FACTORS else "default",
        })
    return rows


def evaluate_policy(
    exposure: dict,
    policy: dict | None = None,
    risk_modes: dict | None = None,
) -> dict:
    """명시된 수치만 판정한다. None 정책을 임의 숫자로 보충하지 않는다."""
    policy = policy or PORTFOLIO_RISK_POLICY
    modes = dict(risk_modes or {})
    checks = []
    pairs = (
        ("max_equity_beta", "equity_beta", "max"),
        ("max_gross_exposure", "gross", "max"),
        ("max_portfolio_mdd_pct", "portfolio_mdd_pct", "min"),
        ("max_nasdaq_equivalent_pct", "nasdaq_equivalent_pct", "max"),
    )
    for policy_key, metric_key, direction in pairs:
        limit = finite_or_none(policy.get(policy_key))
        value = finite_or_none(exposure.get(metric_key))
        mode = str(modes.get(policy_key) or (
            "FIXED_LIMIT" if limit is not None else "UNSET"))
        if mode in {"OBSERVATION_ONLY", "TACTICAL_LADDER"}:
            checks.append({"policy": policy_key, "state": mode,
                           "value": value, "limit": None})
        elif limit is None:
            checks.append({"policy": policy_key, "state": "UNSET",
                           "value": value, "limit": None})
        elif value is None:
            checks.append({"policy": policy_key, "state": "UNAVAILABLE",
                           "value": None, "limit": limit})
        else:
            breached = value > limit if direction == "max" else value < limit
            checks.append({"policy": policy_key,
                           "state": "BREACH" if breached else "WITHIN",
                           "value": value, "limit": limit})
    all_fields = (
            "max_equity_beta", "max_gross_exposure", "max_portfolio_mdd_pct",
            "max_nasdaq_equivalent_pct",
            "min_krw_emergency_months", "annual_net_contribution_krw",
            "annual_withdrawal_krw",
        )
    missing = []
    for key in all_fields:
        mode = str(modes.get(key) or (
            "FIXED_LIMIT" if policy.get(key) is not None else "UNSET"))
        if mode == "UNSET":
            missing.append(key)
    return {
        "state": "NEEDS_COMMANDER_INPUT" if missing else "POLICY_DEFINED",
        "missing": missing,
        "checks": checks,
        "risk_modes": modes,
        "observation_only": bool(policy.get("observation_only", True)),
    }


def _target_weights() -> dict[str, float]:
    """현재 v2 Green 전략의 현금 제외 자본비중(%)."""
    from strategy_registry import production_weight_map_pct

    return {
        str(ticker).upper(): float(weight)
        for ticker, weight in production_weight_map_pct().items()
        if float(weight) > 0
    }


def _target_cash_pct() -> float:
    """현재 v2 Green CASH_EQUIV 목표(%)."""
    green = ADAPTIVE_GROWTH_POLICY["growth_by_state"]["Green"]
    return float(green["CASH_EQUIV"]["target"]) * 100.0


def build_risk_budget_snapshot(
    *,
    weights: dict[str, float],
    cash_pct: float = 0.0,
    asof: str | None = None,
    policy: dict | None = None,
    risk_modes: dict | None = None,
    satellite_tickers: Sequence[str] | None = None,
    satellite_nasdaq_beta: Mapping[str, float] | None = None,
) -> dict:
    from analyzers.exposure import compute_exposure

    current = compute_exposure(weights, cash_pct=cash_pct)
    target = compute_exposure(_target_weights(), cash_pct=_target_cash_pct())
    satellite_set = {
        str(ticker).upper() for ticker in (satellite_tickers or ())
    }
    beta_map = {
        str(ticker).upper(): float(value)
        for ticker, value in (satellite_nasdaq_beta or {}).items()
        if finite_or_none(value) is not None and float(value) >= 0
    }
    included_satellites = {
        ticker: round(float(weights.get(ticker) or 0.0) * beta_map[ticker], 4)
        for ticker in sorted(satellite_set)
        if ticker in beta_map and float(weights.get(ticker) or 0.0) > 0
    }
    missing_satellite_beta = sorted(
        ticker for ticker in satellite_set
        if float(weights.get(ticker) or 0.0) > 0 and ticker not in beta_map
    )
    current["nasdaq_equivalent_pct"] = round(
        float(weights.get("QLD") or 0.0) * 2.0
        + float(weights.get("QQQM") or 0.0)
        + float(weights.get("QQQ") or 0.0)
        + sum(included_satellites.values()),
        2,
    )
    current["nasdaq_equivalent_evidence"] = {
        "status": "INCOMPLETE" if missing_satellite_beta else "AVAILABLE",
        "satellite_method": "CONFIRMED_SATELLITE_POLICY_PROXY_1X",
        "coefficient_authority": "POLICY_PROXY_NOT_EMPIRICAL_BETA",
        "included_satellite_contributions_pct": included_satellites,
        "missing_satellite_beta_tickers": missing_satellite_beta,
        "model_may_fill_missing_beta": False,
    }
    target_weights = _target_weights()
    target["nasdaq_equivalent_pct"] = round(
        float(target_weights.get("QLD") or 0.0) * 2.0
        + float(target_weights.get("QQQM") or 0.0)
        + float(target_weights.get("QQQ") or 0.0),
        2,
    )
    comparisons = {}
    for key in ("equity_beta", "gross", "duration_yr",
                "gold_pct", "trend_pct", "cash_pct", "nasdaq_equivalent_pct"):
        cur = finite_or_none(current.get(key))
        base = finite_or_none(target.get(key))
        comparisons[key] = {
            "current": cur,
            "strategic_target": base,
            "difference": round(cur - base, 2)
            if cur is not None and base is not None else None,
        }
    ammo = finite_or_none(current.get("cash_pct"))
    return {
        "available": bool(current.get("available")),
        "asof": asof,
        "observation_only": True,
        "trade_linked": False,
        "exposure": current,
        "strategic_target_exposure": target,
        "comparisons": comparisons,
        "contributions": exposure_contributions(weights),
        "ammo_observation": {
            "cash_pct": ammo,
            "information_floor_pct": AMMO_FLOOR["min_pct"] * 100.0,
            "below_floor": ammo is not None
            and ammo < AMMO_FLOOR["min_pct"] * 100.0,
        },
        "policy": evaluate_policy(current, policy, risk_modes),
    }


def load_current_risk_budget() -> dict:
    from analyzers.exposure import _load_cash_usd
    from database import (
        load_authoritative_portfolio_snapshot,
        load_satellite_asset_metadata,
    )
    from strategy_registry import destination_strategic_tickers

    auth = load_authoritative_portfolio_snapshot()
    if not auth.get("found") or not auth.get("daily_rows"):
        return {"available": False, "reason": "권위 포트폴리오 스냅샷 없음"}
    rows = auth["daily_rows"]
    market_values = {
        str(r["ticker"]): float(r["market_value_usd"])
        for r in rows
        if finite_or_none(r.get("market_value_usd")) is not None
    }
    raw_cash = _load_cash_usd()
    if raw_cash is None:
        return {
            "available": False,
            "asof": auth.get("date"),
            "reason": "현금 원장 조회 오류 — 정상 0달러와 구분",
            "cash_status": "UNAVAILABLE",
        }
    cash_usd = float(raw_cash)
    total = sum(market_values.values()) + cash_usd
    if total <= 0:
        return {"available": False, "reason": "순자산 평가액 0 이하"}
    weights = {ticker: value / total * 100.0
               for ticker, value in market_values.items()}
    cash_pct = cash_usd / total * 100.0
    strategic = destination_strategic_tickers()
    satellite_tickers = sorted(
        ticker for ticker, weight in weights.items()
        if ticker not in strategic and weight > 1e-9
    )
    satellite_beta = {}
    for row in load_satellite_asset_metadata():
        ticker = str(row.get("ticker") or "").upper()
        if (
            ticker in satellite_tickers
            and row.get("classification_status") == "CONFIRMED"
            and bool(row.get("concentration_group"))
        ):
            # 위성은 QQQM을 1:1 대체하는 생산 정책이므로, 분류가 확인된 위성만
            # 1배 정책 프록시로 포함한다. 이는 실측 회귀 beta가 아니다.
            satellite_beta[ticker] = 1.0
    try:
        from analyzers.user_constraints import load_effective_user_constraints

        constraints = load_effective_user_constraints()
    except Exception:
        constraints = {"risk_policy": PORTFOLIO_RISK_POLICY, "as_of_date": None}
    result = build_risk_budget_snapshot(
        weights=weights,
        cash_pct=cash_pct,
        asof=auth.get("date"),
        policy=constraints["risk_policy"],
        risk_modes=constraints.get("risk_modes"),
        satellite_tickers=satellite_tickers,
        satellite_nasdaq_beta=satellite_beta,
    )
    result["user_constraints_as_of"] = constraints.get("as_of_date")
    return result


def rule_review_readiness(summary: dict, *, shadow_observations: int,
                          asof: str | None = None) -> dict:
    """룰 유지/강등/폐기 심사 가능 여부. 자동 결론은 내리지 않는다."""
    min_obs = int(RULE_REVIEW_POLICY["min_shadow_observations"])
    min_eps = int(RULE_REVIEW_POLICY["min_measured_episodes"])
    rules = []
    for row in summary.get("rules", []) if summary.get("available") else []:
        measured = int(row.get("measured") or 0)
        ready = shadow_observations >= min_obs and measured >= min_eps
        rules.append({
            "rule_id": row.get("rule_id"),
            "label": row.get("label"),
            "shadow_observations": shadow_observations,
            "measured_episodes": measured,
            "state": "REVIEW_READY" if ready else "NOT_READY",
            "decision": None,
        })
    return {
        "asof": asof or date.today().isoformat(),
        "min_shadow_observations": min_obs,
        "min_measured_episodes": min_eps,
        "automatic_rule_retirement": False,
        "rules": rules,
    }
