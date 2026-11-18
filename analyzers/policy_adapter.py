"""adaptive_growth_v2 정책 어댑터.

기존 레짐·위기·데이터 엔진의 출력을 현재 adaptive 생산 정책의 목표에 투영한다.
정책 판단 권위와 주문 권한은 분리하며 이 모듈은 실제 주문을 만들지 않는다.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import date
from typing import Mapping

from config import (
    ADAPTIVE_GROWTH_POLICY,
    ADAPTIVE_RUNTIME_POLICY,
    LIVE_STRATEGY_POLICY,
    STRATEGY_MIGRATION_POLICY,
)
from numeric_utils import finite_or_none
from strategy_registry import destination_strategic_tickers


VALID_STATES = tuple(ADAPTIVE_GROWTH_POLICY["growth_by_state"])
_EPS = 1e-9


def normalize_market_state(value: str | None) -> str:
    """기존 Annex D 표기를 adaptive 정책의 4상태로 정규화한다."""
    raw = str(value or "").strip().casefold()
    aliases = {state.casefold(): state for state in VALID_STATES}
    legacy_aliases = {"yellow": "Amber", "yellow_deep": "Orange"}
    aliases.update({
        alias: target for alias, target in legacy_aliases.items()
        if target in VALID_STATES
    })
    if raw not in aliases:
        raise ValueError(f"unknown adaptive market state: {value!r}")
    return aliases[raw]


def market_state_from_regime(regime_result: Mapping | None) -> str:
    """현재 run_regime 반환 계약(`annex_d_4tier.tier`)에서 상태를 추출한다."""
    tier = ((regime_result or {}).get("annex_d_4tier") or {}).get("tier")
    return normalize_market_state(tier)


def adaptive_bubble_cap(bubble_result: Mapping | None) -> float | None:
    """기존 거품 판정의 단계명만 재사용하고 새 정책의 캡으로 다시 매핑한다."""
    tier = str((bubble_result or {}).get("tier") or "").strip()
    cap = ADAPTIVE_GROWTH_POLICY["dynamic_caps"]["bubble_qld"].get(tier)
    return float(cap) if cap is not None else None


def validate_adaptive_policy(policy: Mapping | None = None) -> list[str]:
    """정책 상수의 합계·밴드·주문 차단 불변식을 검증한다."""
    p = policy or ADAPTIVE_GROWTH_POLICY
    issues: list[str] = []
    if p.get("mode") not in {"adaptive_shadow", "adaptive_transition_live", "adaptive_live"}:
        issues.append("unsupported adaptive policy mode")
    if p.get("orders_enabled") is not False:
        issues.append("orders_enabled must remain false until fully-live promotion")
    phase_codes = tuple(
        str(item.get("code")) for item in STRATEGY_MIGRATION_POLICY["phases"]
    )
    if len(phase_codes) != len(set(phase_codes)):
        issues.append("migration phase codes must be unique")
    if p.get("migration_phase") not in phase_codes:
        issues.append("adaptive migration_phase is not registered")
    if STRATEGY_MIGRATION_POLICY["default_phase"] not in phase_codes:
        issues.append("default migration phase is not registered")
    if STRATEGY_MIGRATION_POLICY["fully_live_phase"] not in phase_codes:
        issues.append("fully-live migration phase is not registered")
    aliases = STRATEGY_MIGRATION_POLICY.get("aliases") or {}
    if any(target not in phase_codes for target in aliases.values()):
        issues.append("migration phase alias targets must be registered")

    core = p.get("permanent_core") or {}
    states = tuple((p.get("growth_by_state") or {}).keys())
    if not states:
        issues.append("growth_by_state must not be empty")
    core_total = sum(float(v.get("target", 0.0)) for v in core.values())
    if abs(core_total - 0.50) > _EPS:
        issues.append(f"permanent core targets must total 0.50 (got {core_total})")

    for state in states:
        block = (p.get("growth_by_state") or {}).get(state)
        if not block:
            issues.append(f"missing growth state: {state}")
            continue
        growth_total = sum(float(v.get("target", 0.0)) for v in block.values())
        if abs(growth_total - 0.50) > _EPS:
            issues.append(f"{state} state targets must total 0.50 (got {growth_total})")

    for ticker, band in core.items():
        ordered = [band.get(k) for k in (
            "hard_floor", "soft_min", "target", "soft_max", "hard_cap")]
        if any(finite_or_none(v) is None for v in ordered):
            issues.append(f"{ticker} has incomplete band")
        elif ordered != sorted(ordered):
            issues.append(f"{ticker} band is not monotonic")
    for state in states:
        for ticker in ("QLD", "QQQM"):
            band = ((p.get("growth_by_state") or {}).get(state) or {}).get(ticker) or {}
            ordered = [band.get(k) for k in (
                "hard_floor", "soft_min", "target", "soft_max", "hard_cap")]
            if any(finite_or_none(v) is None for v in ordered):
                issues.append(f"{state}.{ticker} has incomplete band")
            elif ordered != sorted(ordered):
                issues.append(f"{state}.{ticker} band is not monotonic")
    satellite = p.get("satellite") or {}
    buy_flags = satellite.get("new_buys_by_state") or {}
    accumulation = p.get("accumulation") or {}
    allowed_modes = {"NORMAL", "DEFENSIVE", "RED_PREPOSITION"}
    for state in states:
        if state not in buy_flags:
            issues.append(f"missing satellite buy flag for {state}")
        state_policy = accumulation.get(state) or {}
        mode = state_policy.get("mode")
        if mode not in allowed_modes:
            issues.append(f"missing or invalid accumulation mode for {state}")
        if "hard_cap_restore_fraction" not in state_policy:
            issues.append(f"missing hard-cap restore fraction for {state}")
        if "hard_cap_restore_stages" not in state_policy:
            issues.append(f"missing hard-cap restore stages for {state}")
        if "crisis_override" not in state_policy:
            issues.append(f"missing crisis override flag for {state}")
        if mode == "RED_PREPOSITION" and buy_flags.get(state) is not False:
            issues.append(f"{state} satellite new buys must remain disabled")
    deep_buy = p.get("tactical_overrides") or {}
    if deep_buy.get("skew", {}).get("sma20_tightening") is not False:
        issues.append("adaptive SKEW must not retain legacy SMA20 tightening")
    return issues


def cash_equiv_values(
    market_values_usd: Mapping[str, float] | None = None,
    *,
    cash_usd: float = 0.0,
    cash_krw: float = 0.0,
    usd_krw: float | None = None,
    settled_cash_available_usd: float | None = None,
) -> dict:
    """SGOV+USD현금+KRW현금을 하나의 전략 자산으로 합산한다.

    결제 완료 여부는 전략 비중을 바꾸지 않고 실행 가능액에만 반영한다.
    목적별 SGOV 가상 하위계정은 만들지 않는다.
    """
    values = market_values_usd or {}
    raw_sgov = values.get("SGOV", 0.0)
    parsed_sgov = finite_or_none(raw_sgov)
    parsed_usd = finite_or_none(cash_usd)
    parsed_krw = finite_or_none(cash_krw)
    sgov = float(parsed_sgov or 0.0)
    usd_cash = float(parsed_usd or 0.0)
    krw_cash = float(parsed_krw or 0.0)
    fx = finite_or_none(usd_krw)
    issues = []
    if parsed_sgov is None:
        issues.append("INVALID_SGOV_VALUE")
    if parsed_usd is None:
        issues.append("INVALID_USD_CASH")
    if parsed_krw is None:
        issues.append("INVALID_KRW_CASH")
    if sgov < 0:
        issues.append("NEGATIVE_SGOV_VALUE")
    if usd_cash < 0:
        issues.append("NEGATIVE_USD_CASH")
    if krw_cash < 0:
        issues.append("NEGATIVE_KRW_CASH")
    if krw_cash and (fx is None or fx <= 0):
        issues.append("MISSING_OR_INVALID_FX")
    krw_in_usd = (krw_cash / fx) if krw_cash and fx and fx > 0 else 0.0
    total = sgov + usd_cash + krw_in_usd
    settled = finite_or_none(settled_cash_available_usd)
    settlement_status = "UNVERIFIED" if settled is None else "VERIFIED"
    if settled is None and settled_cash_available_usd is not None:
        issues.append("INVALID_SETTLED_CASH")
        settlement_status = "INVALID"
    if settled is not None and settled < 0:
        issues.append("NEGATIVE_SETTLED_CASH")
        settlement_status = "INVALID"
    if (settled is not None and settled >= 0
            and settled > usd_cash + krw_in_usd + 0.01):
        issues.append("SETTLED_EXCEEDS_CASH")
        settlement_status = "INVALID"
    valid = not issues and total >= 0
    if total < 0:
        issues.append("NEGATIVE_CASH_EQUIV_TOTAL")
        valid = False
    return {
        "sgov_value_usd": round(sgov, 2),
        "cash_value_usd": round(usd_cash + krw_in_usd, 2),
        "cash_equiv_value_usd": round(total, 2) if valid else None,
        "settled_cash_available_usd": (
            round(settled, 2) if settled is not None else None
        ),
        "settlement_status": settlement_status,
        "krw_conversion_status": (
            "NOT_NEEDED" if krw_cash == 0 else ("OK" if fx and fx > 0 else "BLOCKED_FX")
        ),
        "valid": valid,
        "issues": issues,
    }


def portfolio_weights_on_total(
    market_values_usd: Mapping[str, float] | None,
    *,
    cash_usd: float = 0.0,
    cash_krw: float = 0.0,
    usd_krw: float | None = None,
) -> dict:
    """현금을 포함한 동일 분모로 자산 비중을 다시 계산한다."""
    values = {}
    issues = []
    for ticker, value in (market_values_usd or {}).items():
        parsed = finite_or_none(value)
        key = str(ticker).upper()
        if parsed is None:
            issues.append(f"INVALID_MARKET_VALUE:{key}")
        else:
            values[key] = float(parsed)
    cash = cash_equiv_values(
        {}, cash_usd=cash_usd, cash_krw=cash_krw, usd_krw=usd_krw)
    if not cash["valid"]:
        return {"valid": False, "weights_pct": {}, "total_value_usd": None,
                "issues": issues + cash["issues"]}
    total = sum(values.values()) + float(cash["cash_value_usd"])
    issues.extend(
        f"NEGATIVE_MARKET_VALUE:{ticker}"
        for ticker, value in values.items() if value < 0)
    if total <= 0:
        issues.append("NON_POSITIVE_TOTAL_VALUE")
    if issues:
        return {"valid": False, "weights_pct": {}, "total_value_usd": None,
                "issues": issues}
    return {
        "valid": True,
        "weights_pct": {
            ticker: value / total * 100.0 for ticker, value in values.items()},
        "total_value_usd": total,
        "issues": [],
    }


def adaptive_cutloss_signal(regime_result: Mapping | None) -> Mapping:
    """생산 신호를 우선한다. 예전 입력만 보관된 판정의 호환 경로를 쓴다."""
    result = regime_result or {}
    if "adaptive_cutloss" not in result:
        return result.get("cutloss") or {}
    signal = result["adaptive_cutloss"]
    if isinstance(signal, Mapping) and signal.get("status") in (
        "ok", "unknown", "cutloss_1", "cutloss_2"
    ):
        return signal
    return {"status": "unknown", "evidence_status": "UNAVAILABLE",
            "label": "QQQ 추세 확인 대기 · QLD 신규매수 보류"}


def legacy_qld_caps(regime_result: Mapping | None, weights_pct: Mapping | None) -> dict:
    """기존 신호를 목적지 v2 QLD 상한 의미로 재해석한다.

    생산 ``legacy_v5``의 숫자를 그대로 복사하지 않는다. 같은 탐지 상태만
    재사용하고, 목적지 전술의 컷로스·모래시계 상한을 적용한다.
    """
    result = regime_result or {}
    caps: dict[str, float | None] = {
        "bubble": adaptive_bubble_cap(result.get("bubble_layer1")),
        "cutloss": None,
        "hourglass": None,
        "vix_move": None,
        "wartime": None,
    }
    tactical = ADAPTIVE_GROWTH_POLICY["tactical_overrides"]
    cutloss = adaptive_cutloss_signal(result)
    cutloss_status = str(cutloss.get("status") or "")
    if cutloss_status in tactical["cutloss_qld_caps"]:
        caps["cutloss"] = float(tactical["cutloss_qld_caps"][cutloss_status])

    hourglass = result.get("hourglass") or {}
    if hourglass.get("active"):
        caps["hourglass"] = float(tactical["hourglass_qld_cap"])

    joint = result.get("vix_move_joint") or {}
    current = finite_or_none((weights_pct or {}).get("QLD"))
    if joint.get("active") and current is not None:
        parsed_reduction = finite_or_none(joint.get("qld_reduce"))
        reduction = min(1.0, max(0.0, parsed_reduction if parsed_reduction is not None
                                 else float(tactical["vix_move_reduce_fraction"])))
        caps["vix_move"] = max(0.0, current / 100.0 * (1.0 - reduction))

    if finite_or_none(result.get("priority")) in (0.0, 1.0, 2.0):
        wartime_targets = [
            finite_or_none(item.get("target_pct"))
            for item in (result.get("action_items") or [])
            if isinstance(item, Mapping)
            and str(item.get("action") or "").upper() == "SELL"
            and str(item.get("ticker") or "").upper() == "QLD"
            and not ("adaptive_cutloss" in result
                     and item.get("rule_id") in {"QLD_CUTLOSS_1", "QLD_CUTLOSS_2"})
        ]
        wartime_targets = [value for value in wartime_targets if value is not None]
        if wartime_targets:
            caps["wartime"] = max(0.0, min(wartime_targets) / 100.0)
    return caps


def policy_bands(market_state: str | None) -> dict[str, dict]:
    state = normalize_market_state(market_state)
    out = deepcopy(ADAPTIVE_GROWTH_POLICY["permanent_core"])
    out.update(deepcopy(ADAPTIVE_GROWTH_POLICY["growth_by_state"][state]))
    return out


def effective_qld_cap(
    market_state: str | None,
    *,
    bubble_cap: float | None = None,
    cutloss_cap: float | None = None,
    hourglass_cap: float | None = None,
    vix_move_cap: float | None = None,
    wartime_cap: float | None = None,
    deep_buy_engaged: bool = False,
) -> dict:
    """상태·거품·컷로스·모래시계·VIX+MOVE·전시 캡의 최솟값을 반환한다."""
    state = normalize_market_state(market_state)
    base = float(ADAPTIVE_GROWTH_POLICY["growth_by_state"][state]["QLD"]["hard_cap"])
    candidates = ({"deep_buy_engaged": float(ADAPTIVE_RUNTIME_POLICY[
        "deep_buy"]["engaged_wartime_caps"]["QLD"])} if deep_buy_engaged
        else {"state": base})
    for name, value in (
        ("bubble", bubble_cap), ("cutloss", cutloss_cap),
        ("hourglass", hourglass_cap), ("vix_move", vix_move_cap),
        ("wartime", wartime_cap),
    ):
        parsed = finite_or_none(value)
        if parsed is not None and parsed >= 0:
            candidates[name] = float(parsed)
    controlling = min(candidates, key=candidates.get)
    return {
        "cap": candidates[controlling],
        "controlling_rule": controlling,
        "candidates": candidates,
    }


def assess_structure_readiness(
    weights_pct: Mapping[str, float] | None,
    market_state: str | None,
    *,
    cash_equiv_weight_pct: float | None = None,
    holdings_reconciled: bool = False,
    cash_reconciled: bool = False,
    settlement_reconciled: bool = False,
    qld_effective_cap: float | None = None,
    accounting_valid: bool = True,
    satellite_theme_by_ticker: Mapping[str, str] | None = None,
) -> dict:
    """M2 STRUCTURE_READY 후보 조건을 계산한다(자동 단계 승격은 하지 않음)."""
    weights = {
        str(k).upper(): float(finite_or_none(v) or 0.0) / 100.0
        for k, v in (weights_pct or {}).items()
    }
    state = normalize_market_state(market_state)
    bands = policy_bands(state)
    qld_cap = qld_effective_cap
    if qld_cap is None:
        qld_cap = bands["QLD"]["hard_cap"]
    cash_weight = max(0.0, float(finite_or_none(cash_equiv_weight_pct) or 0.0) / 100.0)
    strategic = destination_strategic_tickers()
    satellite_weight = sum(v for t, v in weights.items() if t not in strategic)
    satellite_positions = {
        ticker: value for ticker, value in weights.items() if ticker not in strategic
    }
    theme_map = {
        str(ticker).upper(): str(theme).strip()
        for ticker, theme in (satellite_theme_by_ticker or {}).items()
        if str(theme).strip()
    }
    name_cap = float(ADAPTIVE_GROWTH_POLICY["satellite"]["default_name_cap"])
    theme_cap = float(ADAPTIVE_GROWTH_POLICY["satellite"]["same_theme_cap"])
    theme_weights: dict[str, float] = {}
    for ticker, value in satellite_positions.items():
        theme = theme_map.get(ticker)
        if theme:
            theme_weights[theme] = theme_weights.get(theme, 0.0) + value
    theme_evidence_complete = all(ticker in theme_map for ticker in satellite_positions)

    # 초기 구조 기준 8%가 Orange(7.5%)/Red(5%) 상태 목표보다 높아지는
    # 모순을 막는다. 상태 목표가 더 낮으면 그 목표가 전환 최소선이다.
    growth_bucket_weight = weights.get("QQQM", 0.0) + satellite_weight
    qqqm_transition_floor = min(0.08, float(bands["QQQM"]["target"]))
    checks: dict[str, bool] = {
        "growth_bucket_at_or_above_state_transition_floor": (
            growth_bucket_weight >= qqqm_transition_floor - _EPS
        ),
        "qld_within_effective_hard_cap": weights.get("QLD", 0.0) <= float(qld_cap) + _EPS,
        "qual_zero": weights.get("QUAL", 0.0) <= _EPS,
        "growth_bucket_within_state_hard_cap": (
            growth_bucket_weight <= float(bands["QQQM"]["hard_cap"]) + _EPS
        ),
        "satellites_within_name_cap": all(
            value <= name_cap + _EPS for value in satellite_positions.values()
        ),
        "satellite_theme_limits_verified": (
            theme_evidence_complete
            and all(value <= theme_cap + _EPS for value in theme_weights.values())
        ),
        "cash_equiv_target_met": (
            cash_weight
            >= ADAPTIVE_GROWTH_POLICY["growth_by_state"][state]["CASH_EQUIV"]["target"]
            - _EPS
        ),
        "holdings_reconciled": bool(holdings_reconciled),
        "cash_reconciled": bool(cash_reconciled),
        "settlement_reconciled": bool(settlement_reconciled),
        "accounting_denominator_valid": bool(accounting_valid),
    }
    for ticker, band in ADAPTIVE_GROWTH_POLICY["permanent_core"].items():
        checks[f"{ticker.lower()}_above_hard_floor"] = (
            weights.get(ticker, 0.0) >= band["hard_floor"] - _EPS
        )
        checks[f"{ticker.lower()}_within_hard_cap"] = (
            weights.get(ticker, 0.0) <= band["hard_cap"] + _EPS
        )
    # 이전 감사 레코드가 참조하는 별칭은 유지하되 실제 판정은 모든 코어 캡을 검사한다.
    checks["cta_within_destination_hard_cap"] = checks["cta_within_hard_cap"]
    return {
        "market_state": state,
        "ready_now": all(checks.values()),
        "checks": checks,
        "failed_checks": [name for name, ok in checks.items() if not ok],
        "satellite_weight_pct": round(satellite_weight * 100.0, 4),
        "growth_bucket_weight_pct": round(growth_bucket_weight * 100.0, 4),
        "satellite_name_cap_pct": round(name_cap * 100.0, 4),
        "satellite_same_theme_cap_pct": round(theme_cap * 100.0, 4),
        "satellite_theme_evidence": (
            "AVAILABLE" if theme_evidence_complete else "INCOMPLETE"),
        "unclassified_satellite_tickers": sorted(
            ticker for ticker in satellite_positions if ticker not in theme_map),
        "cash_equiv_weight_pct": round(cash_weight * 100.0, 4),
        "qld_effective_hard_cap_pct": round(float(qld_cap) * 100.0, 4),
        "qqqm_transition_floor_pct": round(qqqm_transition_floor * 100.0, 4),
        "automatic_phase_advance": False,
    }


def build_shadow_policy_snapshot(
    *,
    as_of_date: str | None = None,
    market_state: str | None = None,
    weights_pct: Mapping[str, float] | None = None,
    cash_equiv_weight_pct: float | None = None,
    data_quality_level: str | None = None,
    holdings_reconciled: bool = False,
    cash_reconciled: bool = False,
    settlement_reconciled: bool = False,
    qld_caps: Mapping[str, float | None] | None = None,
    accounting_valid: bool = True,
    total_value_usd: float | None = None,
    market_values_usd: Mapping[str, float] | None = None,
    settled_cash_available_usd: float | None = None,
    cash_equiv_details: Mapping | None = None,
    cash_reconciliation_status: Mapping | None = None,
    satellite_theme_by_ticker: Mapping[str, str] | None = None,
    adaptive_cutloss: Mapping | None = None,
) -> dict:
    """현재 정책 스냅샷. 실제 주문 권한은 의도적으로 항상 비어 있다."""
    issues = validate_adaptive_policy()
    if issues:
        raise ValueError("invalid adaptive policy: " + "; ".join(issues))
    state = normalize_market_state(market_state)
    caps = dict(qld_caps or {})
    qld_cap = effective_qld_cap(
        state,
        bubble_cap=caps.get("bubble"),
        cutloss_cap=caps.get("cutloss"),
        hourglass_cap=caps.get("hourglass"),
        vix_move_cap=caps.get("vix_move"),
        wartime_cap=caps.get("wartime"),
    )
    readiness = assess_structure_readiness(
        weights_pct,
        state,
        cash_equiv_weight_pct=cash_equiv_weight_pct,
        holdings_reconciled=holdings_reconciled,
        cash_reconciled=cash_reconciled,
        settlement_reconciled=settlement_reconciled,
        qld_effective_cap=qld_cap["cap"],
        accounting_valid=accounting_valid,
        satellite_theme_by_ticker=satellite_theme_by_ticker,
    )
    snapshot = {
        "as_of_date": as_of_date or date.today().isoformat(),
        "live_policy_version": LIVE_STRATEGY_POLICY["policy_version"],
        "policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
        "policy_revision": ADAPTIVE_GROWTH_POLICY.get("policy_revision"),
        "mode": ADAPTIVE_GROWTH_POLICY["mode"],
        "migration_phase": ADAPTIVE_GROWTH_POLICY["migration_phase"],
        "market_state": state,
        "data_quality_level": data_quality_level or "unknown",
        "source_sha256": ADAPTIVE_GROWTH_POLICY["source_sha256"],
        "bands": policy_bands(state),
        "qld_effective_cap": qld_cap,
        "accumulation_policy": deepcopy(
            ADAPTIVE_GROWTH_POLICY["accumulation"][state]
        ),
        "cash_equiv_policy": deepcopy(ADAPTIVE_GROWTH_POLICY["cash_equiv"]),
        "structure_readiness": readiness,
        "portfolio_accounting": {
            "valid": bool(accounting_valid),
            "total_value_usd": finite_or_none(total_value_usd),
            "weights_pct": {
                str(key).upper(): float(value)
                for key, value in (weights_pct or {}).items()
                if finite_or_none(value) is not None
            },
            "market_values_usd": {
                str(key).upper(): float(value)
                for key, value in (market_values_usd or {}).items()
                if finite_or_none(value) is not None
            },
            "settled_cash_available_usd": finite_or_none(
                settled_cash_available_usd),
            "sgov_value_usd": finite_or_none(
                (cash_equiv_details or {}).get("sgov_value_usd")),
            "cash_value_usd": finite_or_none(
                (cash_equiv_details or {}).get("cash_value_usd")),
            "cash_equiv_value_usd": finite_or_none(
                (cash_equiv_details or {}).get("cash_equiv_value_usd")),
            "cash_reconciliation": dict(cash_reconciliation_status or {}),
        },
        "orders_enabled": False,
        "orders": [],
        "promotion_required": True,
    }
    if adaptive_cutloss is not None:
        snapshot["adaptive_cutloss"] = deepcopy(dict(adaptive_cutloss))
    from analyzers.strategy_transition import build_structure_transition_plan
    snapshot["transition_plan"] = build_structure_transition_plan(snapshot)
    return snapshot
