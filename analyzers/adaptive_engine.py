"""``adaptive_growth_v2``의 결정론적 정책·전환 실행 엔진.

신전략의 밴드·신규자금·Hard Cap 매도금·위성·MDD 전술을 같은 스냅샷에서 계산해
화면과 ASK에 제공한다. 생산 판단 권위와 자동 주문 권한은 별도다.
"""

from __future__ import annotations

from copy import deepcopy
from math import sqrt
from typing import Any, Mapping, Sequence

from config import (
    ADAPTIVE_GROWTH_POLICY,
    ADAPTIVE_RUNTIME_POLICY,
    LIVE_STRATEGY_POLICY,
    MDD_LEVELS,
    SMART_ACCUMULATION,
)
from numeric_utils import finite_or_none
from strategy_registry import destination_asset_tickers, destination_strategic_tickers


_EPS = 1e-9
_CORE = tuple(ADAPTIVE_GROWTH_POLICY["permanent_core"])
_VARIABLE = tuple(ticker for ticker in destination_asset_tickers() if ticker not in _CORE)
_STRATEGIC = destination_strategic_tickers()


def _state(value: str | None) -> str:
    from analyzers.policy_adapter import normalize_market_state

    return normalize_market_state(value)


def _number(value: Any, default: float = 0.0) -> float:
    parsed = finite_or_none(value)
    return float(parsed) if parsed is not None else float(default)


def adaptive_runtime_contract(authority: Mapping | None = None) -> dict:
    """정책 플래그와 실행 엔진 권한을 분리한다.

    전환 실운용은 자동 주문 엔진을 열지 않고도 생산 판단을 허용한다. 정책 전환
    계약이 불완전하면 legacy로 폴백하지 않고 ``BLOCKED_POLICY_ENGINE``으로 닫는다.
    """
    auth = dict(authority or {})
    selected = str(
        auth.get("production_policy_version")
        or LIVE_STRATEGY_POLICY["policy_version"]
    )
    adaptive_selected = selected == ADAPTIVE_GROWTH_POLICY["policy_version"]
    production_ready = bool(auth.get("adaptive_production"))
    transition_enabled = bool(
        ADAPTIVE_RUNTIME_POLICY["production_transition_enabled"])
    live_enabled = bool(ADAPTIVE_RUNTIME_POLICY["live_execution_enabled"])
    if adaptive_selected and not production_ready:
        state = "BLOCKED_POLICY_ENGINE"
        reason = "adaptive 생산 전환 계약이 불완전하며 legacy 폴백은 금지됨"
    elif adaptive_selected and auth.get("adaptive_live") and live_enabled:
        state = "ADAPTIVE_LIVE_READY"
        reason = "adaptive 권한과 live 실행 엔진 잠금이 모두 열림"
    elif adaptive_selected and transition_enabled:
        state = "ADAPTIVE_TRANSITION_READY"
        reason = "adaptive가 생산 판단 권위이며 주문은 canonical plan·사용자 승인형"
    else:
        state = "BLOCKED_POLICY_ENGINE"
        reason = "지원하지 않는 생산 정책 또는 전환 실행 잠금 상태"
    return {
        "state": state,
        "selected_policy_version": selected,
        "shadow_engine_enabled": bool(ADAPTIVE_RUNTIME_POLICY["shadow_engine_enabled"]),
        "production_transition_enabled": transition_enabled,
        "manual_gated_execution_enabled": bool(
            ADAPTIVE_RUNTIME_POLICY["manual_gated_execution_enabled"]),
        "live_execution_enabled": live_enabled,
        "legacy_fallback_allowed": bool(
            ADAPTIVE_RUNTIME_POLICY["legacy_fallback_when_selected"]),
        "planner_version": ADAPTIVE_RUNTIME_POLICY["planner_version"],
        "reason": reason,
    }


def effective_bands(
    market_state: str,
    *,
    economic_quadrant: str | None = None,
    qld_effective_cap_pct: float | None = None,
    weights_pct: Mapping[str, float] | None = None,
    deep_buy_engaged: bool = False,
) -> dict[str, dict]:
    """상태 밴드에 동적 cap·위성 대체분·딥바이 교전 상한을 투영한다."""
    state = _state(market_state)
    bands = deepcopy(ADAPTIVE_GROWTH_POLICY["permanent_core"])
    bands.update(deepcopy(ADAPTIVE_GROWTH_POLICY["growth_by_state"][state]))

    # 교전은 사전배치 상한만 대체한다. 이후 전술 제한과 위성 차감은 보존한다.
    if deep_buy_engaged:
        for ticker, cap in ADAPTIVE_RUNTIME_POLICY["deep_buy"][
                "engaged_wartime_caps"].items():
            if ticker in bands:
                bands[ticker]["preposition_hard_cap"] = bands[ticker]["hard_cap"]
                bands[ticker]["hard_cap"] = float(cap)
                bands[ticker]["dynamic_cap_source"] = "deep_buy_engaged"

    raw_quadrant = str(economic_quadrant or "")
    quadrant = next(
        (name for name in ADAPTIVE_GROWTH_POLICY["dynamic_caps"]["quadrant"]
         if name.casefold() in raw_quadrant.casefold()),
        None,
    )
    if quadrant:
        for ticker, cap in ADAPTIVE_GROWTH_POLICY["dynamic_caps"]["quadrant"][quadrant].items():
            if ticker in bands:
                bands[ticker]["base_hard_cap"] = bands[ticker]["hard_cap"]
                bands[ticker]["hard_cap"] = float(cap)
                bands[ticker]["dynamic_cap_source"] = f"quadrant:{quadrant}"

    qld_cap = finite_or_none(qld_effective_cap_pct)
    if qld_cap is not None and "QLD" in bands:
        qld_band = bands["QLD"]
        qld_band["base_hard_cap"] = qld_band["hard_cap"]
        cap = min(float(qld_band["hard_cap"]), max(0.0, float(qld_cap) / 100.0))
        qld_band["hard_cap"] = cap
        qld_band["dynamic_cap_source"] = "effective_qld_cap"
        # 전술 상한이 평시 목표보다 낮으면 상한을 넘는 복원 예산을 만들지 않는다.
        for boundary in ("hard_floor", "soft_min", "target", "soft_max"):
            qld_band[boundary] = min(float(qld_band[boundary]), cap)

    # QQQM 밴드는 QQQM 단독이 아니라 QQQM+위성 성장 버킷의 계약이다.
    # 실행 계산에서는 위성이 이미 차지한 비중만큼 QQQM 경계를 낮춘다.
    if weights_pct is not None and "QQQM" in bands:
        satellite_pct = satellite_envelope(
            weights_pct, market_state=state)["total_weight_pct"]
        satellite_fraction = float(satellite_pct) / 100.0
        bucket_band = dict(bands["QQQM"])
        for key in ("hard_floor", "soft_min", "target", "soft_max", "hard_cap"):
            if key in bands["QQQM"]:
                bands["QQQM"][f"growth_bucket_{key}"] = bucket_band[key]
                bands["QQQM"][key] = max(
                    0.0, float(bucket_band[key]) - satellite_fraction)
        bands["QQQM"]["satellite_offset"] = satellite_fraction

    return bands


def _weights(
    market_values_usd: Mapping[str, float] | None,
    *,
    cash_equiv_value_usd: float = 0.0,
) -> tuple[dict[str, float], float, list[str]]:
    values: dict[str, float] = {}
    issues: list[str] = []
    for ticker, raw in (market_values_usd or {}).items():
        value = finite_or_none(raw)
        key = str(ticker).upper()
        if value is None or value < 0:
            issues.append(f"INVALID_MARKET_VALUE:{key}")
        else:
            values[key] = float(value)
    cash = finite_or_none(cash_equiv_value_usd)
    if cash is None or cash < 0:
        issues.append("INVALID_CASH_EQUIV")
        cash = 0.0
    total = sum(values.values()) + float(cash)
    if total <= 0:
        issues.append("NON_POSITIVE_TOTAL")
        return {}, 0.0, issues
    weights = {ticker: value / total * 100.0 for ticker, value in values.items()}
    weights["CASH_EQUIV"] = float(cash) / total * 100.0
    return weights, total, issues


def satellite_envelope(
    weights_pct: Mapping[str, float] | None,
    *,
    total_value_usd: float | None = None,
    market_state: str = "Green",
    theme_by_ticker: Mapping[str, str] | None = None,
) -> dict:
    """위성 개별 2%·동일 테마 4%와 QQQM 통합 버킷을 검사한다.

    위성 자체의 총량 상한은 없다. 모든 위성은 QQQM을 1:1 대체하고 현재
    Green/Amber/Orange/Red의 QQQM 밴드를 함께 사용한다.
    """
    state = _state(market_state)
    weights = {str(k).upper(): max(0.0, _number(v)) for k, v in (weights_pct or {}).items()}
    rows = [
        {"ticker": ticker, "weight_pct": value}
        for ticker, value in weights.items() if ticker not in _STRATEGIC
    ]
    total = sum(row["weight_pct"] for row in rows)
    satellite_policy = ADAPTIVE_GROWTH_POLICY["satellite"]
    name_cap = float(ADAPTIVE_GROWTH_POLICY["satellite"]["default_name_cap"]) * 100.0
    violations = [
        {**row, "cap_pct": name_cap, "excess_pct": round(row["weight_pct"] - name_cap, 4)}
        for row in rows if row["weight_pct"] > name_cap + _EPS
    ]
    theme_weights: dict[str, float] = {}
    unclassified_tickers: list[str] = []
    for row in rows:
        theme = str((theme_by_ticker or {}).get(row["ticker"]) or "").strip()
        if theme:
            theme_weights[theme] = theme_weights.get(theme, 0.0) + row["weight_pct"]
        else:
            unclassified_tickers.append(row["ticker"])
    theme_cap = float(satellite_policy["same_theme_cap"]) * 100.0
    for theme, weight in theme_weights.items():
        if weight > theme_cap + _EPS:
            violations.append({
                "ticker": f"THEME:{theme}", "weight_pct": round(weight, 4),
                "cap_pct": theme_cap, "excess_pct": round(weight - theme_cap, 4),
            })
    portfolio_total = finite_or_none(total_value_usd)
    for row in violations:
        row["indicative_trim_usd"] = (
            round(max(0.0, row["excess_pct"]) / 100.0 * float(portfolio_total), 2)
            if portfolio_total is not None and portfolio_total > 0 else None)
    bucket = total + weights.get("QQQM", 0.0)
    bucket_band = ADAPTIVE_GROWTH_POLICY["growth_by_state"][state]["QQQM"]
    bucket_hard_floor = float(bucket_band["hard_floor"]) * 100.0
    bucket_soft_min = float(bucket_band["soft_min"]) * 100.0
    bucket_target = float(bucket_band["target"]) * 100.0
    bucket_soft_max = float(bucket_band["soft_max"]) * 100.0
    bucket_hard_cap = float(bucket_band["hard_cap"]) * 100.0
    bucket_state = (
        "ABOVE_HARD_CAP" if bucket > bucket_hard_cap + _EPS
        else "BELOW_HARD_FLOOR" if bucket < bucket_hard_floor - _EPS
        else "ABOVE_SOFT_MAX" if bucket > bucket_soft_max + _EPS
        else "BELOW_SOFT_MIN" if bucket < bucket_soft_min - _EPS
        else "WITHIN_SOFT"
    )
    evidence_complete = not unclassified_tickers
    return {
        "state": (
            "BREACH" if violations or bucket_state == "ABOVE_HARD_CAP"
            else "UNVERIFIED" if not evidence_complete
            else "WITHIN"
        ),
        "total_weight_pct": round(total, 4),
        "default_name_cap_pct": name_cap,
        "same_theme_cap_pct": theme_cap,
        "market_state": state,
        "included_in_growth_bucket": True,
        "growth_bucket_weight_pct": round(bucket, 4),
        "growth_bucket_state": bucket_state,
        "growth_bucket_band_pct": {
            "hard_floor": bucket_hard_floor,
            "soft_min": bucket_soft_min,
            "target": bucket_target,
            "soft_max": bucket_soft_max,
            "hard_cap": bucket_hard_cap,
        },
        "theme_evidence": "AVAILABLE" if evidence_complete else "INCOMPLETE",
        "unclassified_tickers": sorted(unclassified_tickers),
        "theme_weights_pct": {
            key: round(value, 4) for key, value in sorted(theme_weights.items())
        },
        "positions": rows,
        "violations": violations,
        "new_buys_allowed": bool(
            satellite_policy["new_buys_by_state"][state]
        ) and not violations and evidence_complete,
    }


def _relative_gap(current_pct: float, boundary_pct: float, target_pct: float) -> float:
    return max(0.0, boundary_pct - current_pct) / max(target_pct, _EPS)


def _zscore(values: Mapping[str, float]) -> dict[str, float]:
    if not values:
        return {}
    mean = sum(values.values()) / len(values)
    variance = sum((value - mean) ** 2 for value in values.values()) / len(values)
    std = sqrt(variance)
    if std <= _EPS:
        return {key: 0.0 for key in values}
    return {key: (value - mean) / std for key, value in values.items()}


def rank_momentum_shadow(
    metrics: Mapping[str, Mapping[str, float]] | None,
    *,
    history_business_days: int,
    virtual_months: int,
    no_lookahead_verified: bool,
    costs_included: bool,
    total_return_verified: bool,
) -> dict:
    """3/6/12개월 SGOV 초과 위험조정 모멘텀의 그림자 순위를 계산한다.

    QLD는 독립 후보에서 제외하고 QQQ 입력은 QQQM 나스닥 버킷으로 합친다.
    2위는 기존 관찰용 상관 페널티 계수와 역변동성 Z를 함께 공개하되, 최소
    증거 관문 전에는 실제 적립 후보로 승격하지 않는다.
    """
    normalized: dict[str, dict[str, float]] = {}
    issues = []
    for raw_ticker, raw_row in (metrics or {}).items():
        ticker = str(raw_ticker).upper()
        if ticker == "QLD":
            continue
        if ticker == "QQQ":
            ticker = "QQQM"
        row = dict(raw_row or {})
        required = ("ret_3m", "ret_6m", "ret_12m", "sgov_3m", "sgov_6m",
                    "sgov_12m", "vol_63d")
        parsed = {key: finite_or_none(row.get(key)) for key in required}
        if any(value is None for value in parsed.values()) or parsed["vol_63d"] <= 0:
            issues.append(f"INCOMPLETE_METRICS:{ticker}")
            continue
        normalized[ticker] = {key: float(value) for key, value in parsed.items()}
        normalized[ticker]["corr_60d"] = _number(row.get("corr_60d"))

    eligible = {}
    risk_adjusted = {3: {}, 6: {}, 12: {}}
    for ticker, row in normalized.items():
        excess = {
            3: row["ret_3m"] - row["sgov_3m"],
            6: row["ret_6m"] - row["sgov_6m"],
            12: row["ret_12m"] - row["sgov_12m"],
        }
        absolute_ok = sum(value > 0 for value in excess.values()) >= 2 and excess[12] >= 0
        if not absolute_ok:
            continue
        eligible[ticker] = excess
        for horizon in (3, 6, 12):
            risk_adjusted[horizon][ticker] = excess[horizon] / row["vol_63d"]

    z = {horizon: _zscore(values) for horizon, values in risk_adjusted.items()}
    scores = {
        ticker: 0.20 * z[3][ticker] + 0.35 * z[6][ticker] + 0.45 * z[12][ticker]
        for ticker in eligible
    }
    ranking = sorted(scores, key=lambda ticker: (-scores[ticker], ticker))
    first = ranking[0] if ranking else None
    second = None
    second_details = {}
    if first and len(ranking) > 1:
        inverse_vol = {
            ticker: 1.0 / normalized[ticker]["vol_63d"]
            for ticker in ranking if ticker != first
        }
        inv_z = _zscore(inverse_vol)
        penalty = float(SMART_ACCUMULATION["lambda_corr"])
        adjusted = {}
        for ticker in inverse_vol:
            corr = max(0.0, normalized[ticker].get("corr_60d", 0.0))
            adjusted[ticker] = scores[ticker] + inv_z[ticker] - penalty * corr
        second = max(adjusted, key=lambda ticker: (adjusted[ticker], ticker))
        second_details = {
            "adjusted_scores": adjusted,
            "formula": "base_score + Z(1/vol_63d) - lambda*max(0,corr_60d)",
            "lambda_corr": penalty,
        }

    evidence_checks = {
        "minimum_history_252bd": int(history_business_days) >= int(
            ADAPTIVE_GROWTH_POLICY["accumulation"]["minimum_history_bd"]),
        "minimum_virtual_months_12": int(virtual_months) >= int(
            ADAPTIVE_GROWTH_POLICY["accumulation"]["minimum_virtual_months"]),
        "no_lookahead_verified": bool(no_lookahead_verified),
        "costs_included": bool(costs_included),
        "distribution_adjusted_total_return": bool(total_return_verified),
        "eligible_candidates": bool(ranking),
    }
    evidence_ready = all(evidence_checks.values())
    return {
        "state": "EVIDENCE_READY" if evidence_ready else "SHADOW_ONLY",
        "review_only": True,
        "orders_enabled": False,
        "evidence_ready": evidence_ready,
        "evidence_checks": evidence_checks,
        "issues": issues,
        "scores": scores,
        "ranking": ranking,
        "rank1": first,
        "rank2": second,
        "allocation_fractions": {first: 0.21, second: 0.09}
        if first and second else ({first: 0.21} if first else {}),
        "second_selection": second_details,
    }


def _restore_allocations(
    *,
    budget_usd: float,
    weights_pct: Mapping[str, float],
    total_after_funding_usd: float,
    bands: Mapping[str, Mapping],
    current_values_usd: Mapping[str, float] | None = None,
    stages: Sequence[str] = ("hard_floor", "soft_min", "target"),
) -> tuple[list[dict], float]:
    """밴드 단계별 상대 미달률로 예산을 배치하는 water-fill 계산."""
    remaining = max(0.0, float(budget_usd))
    if current_values_usd is None:
        virtual_values = {
            ticker: max(0.0, _number(weights_pct.get(ticker))) / 100.0
            * total_after_funding_usd
            for ticker in bands if ticker != "CASH_EQUIV"
        }
    else:
        virtual_values = {
            ticker: max(0.0, _number(current_values_usd.get(ticker)))
            for ticker in bands if ticker != "CASH_EQUIV"
        }
    allocations: list[dict] = []
    for stage in stages:
        if remaining <= 0.005:
            break
        gaps = []
        for ticker, band in bands.items():
            if ticker == "CASH_EQUIV" or stage not in band:
                continue
            boundary = _number(band.get(stage))
            target = _number(band.get("target"))
            current = virtual_values.get(ticker, 0.0) / total_after_funding_usd
            room = max(0.0, boundary * total_after_funding_usd - virtual_values.get(ticker, 0.0))
            if room > 0.005:
                gaps.append((ticker, room, _relative_gap(current, boundary, target)))
        while gaps and remaining > 0.005:
            score_total = sum(max(score, _EPS) for _, _, score in gaps)
            spent = 0.0
            next_gaps = []
            for ticker, room, score in gaps:
                share = remaining * max(score, _EPS) / score_total
                amount = min(room, share)
                if amount > 0.005:
                    allocations.append({
                        "ticker": ticker, "stage": stage,
                        "amount_usd": round(amount, 2),
                        "relative_gap": round(score, 6),
                    })
                    virtual_values[ticker] = virtual_values.get(ticker, 0.0) + amount
                    spent += amount
                left = room - amount
                if left > 0.005:
                    next_gaps.append((ticker, left, score))
            if spent <= 0.005:
                break
            remaining -= spent
            gaps = next_gaps
    return allocations, max(0.0, remaining)


def plan_contribution_shadow(
    *,
    market_state: str,
    market_values_usd: Mapping[str, float],
    cash_equiv_value_usd: float,
    contribution_usd: float,
    momentum_candidates: Sequence[str] | None = None,
    momentum_ready: bool = False,
    data_ready: bool = True,
    economic_quadrant: str | None = None,
    qld_effective_cap_pct: float | None = None,
    blocked_buy_tickers: Sequence[str] | None = None,
    contribution_park_fraction: float = 0.0,
    satellite_theme_by_ticker: Mapping[str, str] | None = None,
) -> dict:
    """신전략 상태별 신규자금 배치. 수량·주문 권한은 만들지 않는다."""
    state = _state(market_state)
    weights, total_before, issues = _weights(
        market_values_usd, cash_equiv_value_usd=cash_equiv_value_usd)
    contribution = finite_or_none(contribution_usd)
    if issues or contribution is None or contribution <= 0 or not data_ready:
        return {
            "state": "BLOCKED_INPUT" if issues or contribution is None else "BLOCKED_DATA",
            "review_only": True, "orders_enabled": False, "allocations": [],
            "issues": issues or (["INVALID_CONTRIBUTION"] if contribution is None else ["DATA_BLOCKED"]),
        }
    bands = effective_bands(
        state, economic_quadrant=economic_quadrant,
        qld_effective_cap_pct=qld_effective_cap_pct,
        weights_pct=weights)
    total_after = total_before + float(contribution)
    current_values = {
        str(ticker).upper(): max(0.0, _number(value))
        for ticker, value in market_values_usd.items()
    }
    current_values["CASH_EQUIV"] = max(0.0, float(cash_equiv_value_usd))
    blocked = {str(ticker).upper() for ticker in (blocked_buy_tickers or ())}
    park_fraction = min(1.0, max(0.0, _number(contribution_park_fraction)))
    allocatable_contribution = float(contribution) * (1.0 - park_fraction)
    forced_cash_budget = float(contribution) - allocatable_contribution
    hard_floor_breached = any(
        _number(current_values.get(ticker)) / total_after + _EPS
        < _number(band.get("hard_floor"))
        for ticker, band in bands.items()
        if ticker not in blocked and band.get("hard_floor") is not None
    )
    policy = ADAPTIVE_GROWTH_POLICY["accumulation"][state]
    allocation_mode = str(policy.get("mode") or "")
    if hard_floor_breached:
        restore_budget = allocatable_contribution
        momentum_budget = 0.0
        required_cash_budget = forced_cash_budget
        mode = "EMERGENCY_RESTORE"
    elif allocation_mode == "NORMAL":
        restore_budget = allocatable_contribution * _number(policy.get("restore"))
        momentum_budget = allocatable_contribution * _number(policy.get("momentum"))
        required_cash_budget = forced_cash_budget + (
            allocatable_contribution * _number(policy.get("cash_equiv")))
        mode = "NORMAL"
    elif allocation_mode == "DEFENSIVE":
        restore_budget = allocatable_contribution * _number(policy.get("hard_floor_restore_max"))
        momentum_budget = 0.0
        required_cash_budget = float(contribution) - restore_budget
        mode = "DEFENSIVE"
    elif allocation_mode == "RED_PREPOSITION":
        restore_budget = 0.0
        momentum_budget = 0.0
        required_cash_budget = float(contribution)
        mode = "RED_PREPOSITION"
    else:
        raise ValueError(f"unsupported accumulation mode: {allocation_mode!r}")

    allocations = []
    # 상태 현금 목표는 단순히 신규자금의 고정 비율만 파킹해서는 복원되지 않는다.
    # 하드플로어 위반이 없을 때 Soft Min까지는 일반 복원 예산보다 먼저 확보한다.
    cash_band = bands.get("CASH_EQUIV") or {}
    cash_soft_min = finite_or_none(cash_band.get("soft_min"))
    if not hard_floor_breached and cash_soft_min is not None and restore_budget > 0:
        cash_gap = max(
            0.0,
            float(cash_soft_min) * total_after - current_values["CASH_EQUIV"],
        )
        cash_restore = min(restore_budget, cash_gap)
        if cash_restore > 0.005:
            allocations.append({
                "ticker": "CASH_EQUIV", "stage": "CASH_SOFT_MIN",
                "amount_usd": round(cash_restore, 2), "relative_gap": None,
            })
            restore_budget -= cash_restore

    restore_stages = ("hard_floor",) if allocation_mode == "DEFENSIVE" and not hard_floor_breached else (
        "hard_floor", "soft_min", "target")
    restorable_bands = {
        ticker: band for ticker, band in bands.items() if ticker not in blocked
    }
    restore_rows, restore_left = _restore_allocations(
        budget_usd=restore_budget,
        weights_pct=weights,
        total_after_funding_usd=total_after,
        bands=restorable_bands,
        current_values_usd=current_values,
        stages=restore_stages,
    )
    allocations.extend(restore_rows)
    cash_budget = required_cash_budget + restore_left

    allowed_momentum = []
    if momentum_ready and not hard_floor_breached:
        for ticker in momentum_candidates or ():
            ticker = str(ticker).upper()
            band = bands.get(ticker) or {}
            soft_max = finite_or_none(band.get("soft_max"))
            if (ticker in bands and ticker not in blocked
                    and ticker != "CASH_EQUIV" and soft_max is not None):
                if _number(weights.get(ticker)) / 100.0 < float(soft_max) - _EPS:
                    allowed_momentum.append(ticker)
    if momentum_budget > 0 and allowed_momentum:
        split = (0.21, 0.09)
        for idx, ticker in enumerate(allowed_momentum[:2]):
            amount = float(contribution) * split[idx]
            allocations.append({
                "ticker": ticker, "stage": f"MOMENTUM_{idx + 1}",
                "amount_usd": round(amount, 2), "relative_gap": None,
            })
        used = sum(row["amount_usd"] for row in allocations if str(row["stage"]).startswith("MOMENTUM"))
        cash_budget += max(0.0, momentum_budget - used)
    else:
        cash_budget += momentum_budget

    if cash_budget > 0.005:
        allocations.append({
            "ticker": "CASH_EQUIV", "stage": "STATE_CASH",
            "amount_usd": round(cash_budget, 2), "relative_gap": None,
        })
    allocated = round(sum(float(row["amount_usd"]) for row in allocations), 2)
    return {
        "state": "SHADOW_READY",
        "review_only": True,
        "orders_enabled": False,
        "planner_version": ADAPTIVE_RUNTIME_POLICY["planner_version"],
        "market_state": state,
        "mode": mode,
        "contribution_usd": round(float(contribution), 2),
        "hard_floor_breached": hard_floor_breached,
        "momentum_ready": bool(momentum_ready),
        "momentum_applied": bool(momentum_ready and allowed_momentum and momentum_budget > 0),
        "strategy_controls": {
            "blocked_buy_tickers": sorted(blocked),
            "contribution_park_fraction": park_fraction,
            "forced_cash_usd": round(forced_cash_budget, 2),
        },
        "allocations": allocations,
        "allocated_usd": allocated,
        "unallocated_usd": round(max(0.0, float(contribution) - allocated), 2),
        "weights_before_pct": weights,
        "satellite": satellite_envelope(
            weights,
            market_state=state,
            theme_by_ticker=satellite_theme_by_ticker,
        ),
        "issues": [],
    }


def plan_hard_cap_sales_shadow(
    *,
    market_state: str,
    market_values_usd: Mapping[str, float],
    cash_equiv_value_usd: float,
    month_end_streaks: Mapping[str, int] | None = None,
    risk_override: bool = False,
    economic_quadrant: str | None = None,
    qld_effective_cap_pct: float | None = None,
    satellite_theme_by_ticker: Mapping[str, str] | None = None,
    risk_buys_blocked: bool = False,
    blocked_buy_tickers: Sequence[str] | None = None,
) -> dict:
    """동일 스냅샷에서 Hard Cap 지속성과 매도금 배치를 계산한다."""
    state = _state(market_state)
    weights, total, issues = _weights(
        market_values_usd, cash_equiv_value_usd=cash_equiv_value_usd)
    if issues:
        return {"state": "BLOCKED_INPUT", "review_only": True, "orders_enabled": False,
                "sales": [], "proceeds": {}, "issues": issues}
    bands = effective_bands(
        state, economic_quadrant=economic_quadrant,
        qld_effective_cap_pct=qld_effective_cap_pct,
        weights_pct=weights)
    raw_quadrant = str(economic_quadrant or "")
    inflation_active = any(
        name.casefold() in raw_quadrant.casefold()
        for name in ("Reflation", "Stagflation")
    )
    inflation_group = tuple(
        ADAPTIVE_GROWTH_POLICY["tactical_overrides"]["inflation_group"])
    inflation_group_pct = sum(_number(weights.get(ticker)) for ticker in inflation_group)
    inflation_group_cap_pct = (
        float(ADAPTIVE_GROWTH_POLICY["dynamic_caps"]["inflation_group_cap"]) * 100.0
        if inflation_active else None
    )
    group_constraints = [{
        "id": "INFLATION_GROUP",
        "tickers": list(inflation_group),
        "current_pct": round(inflation_group_pct, 4),
        "hard_cap_pct": inflation_group_cap_pct,
        "state": (
            "BREACH_REVIEW" if inflation_group_cap_pct is not None
            and inflation_group_pct > inflation_group_cap_pct + _EPS
            else "WITHIN" if inflation_group_cap_pct is not None else "INACTIVE"
        ),
        "indicative_trim_usd": (
            round((inflation_group_pct - inflation_group_cap_pct) / 100.0 * total, 2)
            if inflation_group_cap_pct is not None
            and inflation_group_pct > inflation_group_cap_pct + _EPS else 0.0
        ),
        "forced_target": False,
    }]
    persistence = ADAPTIVE_RUNTIME_POLICY["hard_cap_persistence"]
    state_policy = ADAPTIVE_GROWTH_POLICY["accumulation"][state]
    crisis_override = bool(state_policy.get("crisis_override"))
    streak_required = int(persistence["month_end_streak"])
    immediate_pp = float(persistence["immediate_excess_pct_points"])
    sales = []
    total_proceeds = 0.0
    for ticker, band in bands.items():
        if ticker == "CASH_EQUIV" or band.get("hard_cap") is None:
            continue
        current = _number(weights.get(ticker))
        cap = _number(band.get("hard_cap")) * 100.0
        if current <= cap + _EPS:
            continue
        excess = current - cap
        streak = int((month_end_streaks or {}).get(ticker, 0))
        execute_review = bool(
            risk_override or crisis_override
            or excess >= immediate_pp or streak >= streak_required)
        soft_max = finite_or_none(band.get("soft_max"))
        soft_max_pct = float(soft_max) * 100.0 if soft_max is not None else None
        target = min(soft_max_pct, cap) if soft_max_pct is not None else cap
        full_amount = max(0.0, current - target) / 100.0 * total if execute_review else 0.0
        installments = 2 if full_amount > total * 0.02 + _EPS else 1
        amount = full_amount / installments
        sales.append({
            "ticker": ticker,
            "action": "REVIEW_TRIM_TO_SOFT_MAX" if execute_review else "WATCH_NATURAL_DILUTION",
            "current_pct": round(current, 4), "hard_cap_pct": round(cap, 4),
            "soft_max_pct": round(soft_max_pct, 4) if soft_max_pct is not None else None,
            "review_target_pct": round(target, 4),
            "excess_pct_points": round(excess, 4),
            "month_end_streak": streak,
            "risk_or_crisis_override": bool(risk_override or crisis_override),
            "full_trim_usd": round(full_amount, 2),
            "installment_count": installments,
            "indicative_proceeds_usd": round(amount, 2),
        })
        total_proceeds += amount

    sales.sort(key=lambda row: (
        0 if row["risk_or_crisis_override"] else 1,
        -row["excess_pct_points"] / max(
            _number((bands.get(row["ticker"]) or {}).get("target")) * 100.0, _EPS),
        row["ticker"],
    ))

    restore_fraction = (0.0 if risk_buys_blocked
                        else _number(state_policy.get("hard_cap_restore_fraction")))
    restore_budget = total_proceeds * restore_fraction
    stages = tuple(state_policy.get("hard_cap_restore_stages") or ())
    blocked = {str(ticker).upper() for ticker in (blocked_buy_tickers or ())}
    restorable_bands = {ticker: band for ticker, band in bands.items() if ticker not in blocked}
    # QLD 초과분은 가능한 범위에서 QQQM 목표까지 먼저 받아 레버리지부터 낮춘다.
    qld_proceeds = sum(
        row["indicative_proceeds_usd"] for row in sales
        if row["ticker"] == "QLD" and row["action"] == "REVIEW_TRIM_TO_SOFT_MAX")
    priority_rows = []
    qqqm_priority = 0.0
    if qld_proceeds > 0 and restore_budget > 0 and "QQQM" in restorable_bands:
        qqqm_value = _number(market_values_usd.get("QQQM"))
        qqqm_boundary_name = (
            "target" if state == "Green"
            else "soft_min" if state == "Amber"
            else "hard_floor")
        qqqm_target = _number(bands["QQQM"].get(qqqm_boundary_name)) * total
        qqqm_priority = min(
            qld_proceeds, restore_budget, max(0.0, qqqm_target - qqqm_value))
        if qqqm_priority > 0.005:
            priority_rows.append({
                "ticker": "QQQM", "stage": "QLD_DELEVERAGE_PRIORITY",
                "amount_usd": round(qqqm_priority, 2), "relative_gap": None,
                "boundary": qqqm_boundary_name,
            })
    adjusted_weights = dict(weights)
    adjusted_values = {
        str(ticker).upper(): max(0.0, _number(value))
        for ticker, value in market_values_usd.items()
    }
    if qqqm_priority > 0 and total > 0:
        adjusted_weights["QQQM"] = _number(adjusted_weights.get("QQQM")) + (
            qqqm_priority / total * 100.0)
        adjusted_values["QQQM"] = _number(adjusted_values.get("QQQM")) + qqqm_priority
    restore_rows, restore_left = _restore_allocations(
        budget_usd=max(0.0, restore_budget - qqqm_priority),
        weights_pct=adjusted_weights,
        total_after_funding_usd=total,
        bands=restorable_bands,
        current_values_usd=adjusted_values,
        stages=stages,
    )
    cash_amount = total_proceeds - restore_budget + restore_left
    destinations = priority_rows + list(restore_rows)
    if cash_amount > 0.005:
        destinations.append({
            "ticker": "CASH_EQUIV", "stage": "SALE_PROCEEDS_CASH",
            "amount_usd": round(cash_amount, 2), "relative_gap": None,
        })
    return {
        "state": "REVIEW_ONLY" if sales else "NO_HARD_CAP_ACTION",
        "review_only": True,
        "orders_enabled": False,
        "market_state": state,
        "sales": sales,
        "total_indicative_proceeds_usd": round(total_proceeds, 2),
        "proceeds": {
            "restore_max_fraction": restore_fraction,
            "destinations": destinations,
            "momentum_applied": False,
        },
        "group_constraints": group_constraints,
        "satellite": satellite_envelope(
            weights,
            total_value_usd=total,
            market_state=state,
            theme_by_ticker=satellite_theme_by_ticker,
        ),
        "issues": [],
    }


def plan_question_shadow(
    *,
    intent: Mapping | None,
    planning_context: Mapping,
    market_state: str,
    economic_quadrant: str | None = None,
    qld_effective_cap_pct: float | None = None,
    execution_plan: Mapping | None = None,
) -> dict:
    """ASK 주문·적립 질문에 목적지 전략의 별도 모의판정을 붙인다.

    생산 주문 계산과 의도적으로 분리한다. 정수 수량이나 executable 주문은 만들지
    않고, 동일 자금이 신전략 밴드에서 허용되는지와 적립 배치만 설명한다.
    """
    parsed_intent = dict(intent or {})
    kind = parsed_intent.get("kind")
    amount_krw = finite_or_none(parsed_intent.get("amount_krw"))
    context = dict(planning_context or {})
    data_quality = context.get("data_quality") or {}
    data_level = str(data_quality.get("level") or "unknown")
    data_ready = bool(context.get("actions_usable", False)) and data_level not in {
        "blocked", "hold_new_buys"
    }
    base = {
        "schema_version": "adaptive_question_shadow.v1",
        "policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
        "review_only": True,
        "orders_enabled": False,
        "kind": kind,
        "amount_krw": int(amount_krw) if amount_krw is not None else None,
    }
    if not kind:
        return {**base, "state": "NOT_APPLICABLE", "reason": "매매·적립 질문이 아님"}
    if not data_ready:
        return {
            **base, "state": "BLOCKED_DATA",
            "reason": data_quality.get("label") or "행동 데이터가 준비되지 않아 신전략 매수를 보류",
        }
    if kind in {"M1_TRANSITION", "FUNDING_SHORTFALL"}:
        plan = dict(execution_plan or {})
        if plan.get("kind") != "M1_TRANSITION":
            return {
                **base,
                "state": "BLOCKED_CALCULATOR_MISMATCH",
                "reason": "M1 질문이 M1_TRANSITION canonical plan으로 계산되지 않음",
                "required_plan_kind": "M1_TRANSITION",
            }
        return {
            **base,
            "state": plan.get("state") or "REVIEW_ONLY",
            "reason": "M1 전환은 전체 Hard Cap 우선순위와 선택 CTA 브리지를 함께 검토",
            "plan_kind": plan.get("kind"),
            "plan_scope": plan.get("scope"),
            "portfolio_transition_priorities": (
                plan.get("portfolio_transition_priorities") or {}),
            "integrated_growth_bucket": plan.get("integrated_growth_bucket") or {},
            "settled_cash_used": plan.get("settled_cash_used"),
            "settled_cash_used_usd": plan.get("settled_cash_used_usd"),
            "post_trade_cash_usd": plan.get("post_trade_cash_usd"),
            "orders_enabled": False,
        }
    if kind == "PAIRED_REBALANCE":
        source = str(parsed_intent.get("source_ticker") or "").upper()
        destination = str(parsed_intent.get("destination_ticker") or "").upper()
        plan = dict(execution_plan or {})
        if plan.get("kind") == "PAIRED_REBALANCE_COMPARISON":
            alternatives = []
            for raw in plan.get("alternatives") or []:
                item = dict(raw)
                assessment = dict(item.get("policy_assessment") or {})
                destination_assessment = dict(
                    assessment.get("destination") or {})
                alternatives.append({
                    "destination_ticker": item.get("destination_ticker"),
                    "state": item.get("state"),
                    "source_leg": destination_assessment.get("source_leg"),
                    "destination_leg": destination_assessment.get(
                        "destination_leg"),
                    "overall_transition_alignment": assessment.get(
                        "overall_transition_alignment"),
                    "orders_enabled": False,
                })
            return {
                **base,
                "state": "REVIEW_REQUIRED_ALTERNATIVE_COMPARISON",
                "reason": "동일 동결 입력의 목적지 대안 비교이며 선택·주문 권한 없음",
                "source_ticker": source,
                "alternatives": alternatives,
                "orders_enabled": False,
            }
        legacy_sleeve = ADAPTIVE_GROWTH_POLICY.get("legacy_sleeve") or {}
        destination_blocked = (
            destination in legacy_sleeve
            and (legacy_sleeve.get(destination) or {}).get("new_buys") is False
        )
        destination_policy = (
            (plan.get("policy_assessment") or {}).get("destination") or {})
        return {
            **base,
            "state": (
                "BLOCKED_DESTINATION_TICKER" if destination_blocked
                else "REVIEW_REQUIRED"),
            "reason": (
                f"{destination} 신규매수는 adaptive 목적지 전환과 비정렬"
                if destination_blocked else
                "두 다리 주문은 목적지 밴드·매도금 규칙을 함께 검토해야 함"
            ),
            "source_ticker": source,
            "destination_ticker": destination,
            "legs": [
                {
                    "action": "SELL_TO_WEIGHT",
                    "ticker": source,
                    "target_weight_pct": parsed_intent.get("target_weight_pct"),
                    "weight_after_pct": plan.get("source_weight_after_pct"),
                    "alignment": destination_policy.get("source_leg") or "REVIEW",
                },
                {
                    "action": "BUY_WITH_PROCEEDS",
                    "ticker": destination,
                    "weight_after_pct": plan.get("destination_weight_after_pct"),
                    "alignment": "DIVERGENT" if destination_blocked else "REVIEW",
                },
            ],
            "overall_transition_alignment": (
                "DIVERGENT" if destination_blocked else "REVIEW"),
        }
    fx = finite_or_none(context.get("fx_rate"))
    if amount_krw is None or amount_krw <= 0 or fx is None or fx <= 0:
        return {**base, "state": "NEEDS_INPUT", "reason": "유효한 원화 금액과 환율 필요"}

    from config import ORDER_PLANNER

    execution_costs = dict(ORDER_PLANNER)
    execution_costs.update(dict(context.get("execution_costs") or {}))
    fx_spread_bps = float(execution_costs.get("fx_spread_bps") or 0.0)
    effective_fx = float(fx) * (1.0 + fx_spread_bps / 10_000.0)
    requested_usd = float(amount_krw) / effective_fx
    raw_values = {
        str(ticker).upper(): max(0.0, _number(value))
        for ticker, value in (context.get("market_values") or {}).items()
    }
    cash_equiv = max(0.0, _number(context.get("cash_accounting_usd")))
    for cash_ticker in ("SGOV", "CASH_EQUIV"):
        cash_equiv += raw_values.pop(cash_ticker, 0.0)
    if kind == "CONTRIBUTION":
        controls = context.get("strategy_controls") or {}
        plan = plan_contribution_shadow(
            market_state=market_state,
            market_values_usd=raw_values,
            cash_equiv_value_usd=cash_equiv,
            contribution_usd=requested_usd,
            # 신 모멘텀의 별도 증거가 적립 시점에 준비되기 전에는 30%를 현금성으로 둔다.
            momentum_candidates=(),
            momentum_ready=False,
            data_ready=True,
            economic_quadrant=economic_quadrant,
            qld_effective_cap_pct=qld_effective_cap_pct,
            blocked_buy_tickers=controls.get("blocked_buy_tickers") or (),
            contribution_park_fraction=float(
                controls.get("contribution_park_pct") or 0.0),
            satellite_theme_by_ticker=context.get("satellite_theme_by_ticker") or {},
        )
        return {
            **base, **plan, "amount_krw": int(amount_krw),
            "spot_fx_rate": round(float(fx), 4),
            "effective_fx_rate": round(effective_fx, 4),
            "fx_spread_bps": round(fx_spread_bps, 4),
            "costs_configured": bool(execution_costs.get("costs_configured")),
            "net_contribution_usd": round(requested_usd, 2),
            "reason": "목적지 전략의 그림자 적립안이며 현재 생산 주문을 대체하지 않음",
        }

    action = str(parsed_intent.get("action") or "BUY").upper()
    ticker = str(parsed_intent.get("ticker") or "").upper()
    if action != "BUY":
        return {
            **base, "state": "REVIEW_REQUIRED", "ticker": ticker,
            "reason": "신전략 매도는 Hard Cap·세금 로트·매도금 목적지 검토가 필요",
        }
    if not ticker:
        return {**base, "state": "NEEDS_INPUT", "reason": "매수 티커 필요"}
    if ticker == "QUAL":
        return {
            **base, "state": "BLOCKED_DESTINATION_TICKER", "ticker": ticker,
            "reason": "QUAL은 목적지 전략의 독립 자산축이 아님",
        }

    weights, total_before, issues = _weights(
        raw_values, cash_equiv_value_usd=cash_equiv)
    if issues:
        return {**base, "state": "BLOCKED_INPUT", "ticker": ticker,
                "reason": "; ".join(issues)}
    bands = effective_bands(
        market_state, economic_quadrant=economic_quadrant,
        qld_effective_cap_pct=qld_effective_cap_pct,
        weights_pct=weights)
    funding = str(parsed_intent.get("funding_source") or "UNSPECIFIED")
    adds_capital = funding == "NEW_CONTRIBUTION"
    total_after = total_before + (requested_usd if adds_capital else 0.0)
    current_value = cash_equiv if ticker in {"SGOV", "CASH_EQUIV"} else raw_values.get(ticker, 0.0)
    post_weight = (current_value + requested_usd) / total_after * 100.0 if total_after > 0 else None
    current_weight = current_value / total_before * 100.0 if total_before > 0 else None
    theme_by_ticker = {
        str(key).upper(): str(value)
        for key, value in (context.get("satellite_theme_by_ticker") or {}).items()
        if str(value).strip()
    }
    satellite = satellite_envelope(
        weights, market_state=market_state, theme_by_ticker=theme_by_ticker)
    if ticker == "QQQM":
        current_weight += float(satellite["total_weight_pct"])
        post_weight += float(satellite["total_weight_pct"]) * total_before / total_after

    if ticker in {"SGOV", "CASH_EQUIV"}:
        state = "SHADOW_ALLOWED"
        reason = "현금성 자산 적립은 상태별 탄약 규칙에 맞춰 검토 가능"
        limits = {"classification": "CASH_EQUIV"}
    elif ticker in bands:
        band = bands[ticker]
        # QQQM 단일 주문은 통합 성장 버킷 현재값과 원래 버킷 경계를 비교한다.
        # 복원 엔진용으로 위성만큼 낮춘 QQQM 단독 경계를 여기서 재사용하면
        # 위성을 두 번 차감하게 된다.
        soft_key = "growth_bucket_soft_max" if ticker == "QQQM" else "soft_max"
        cap_key = "growth_bucket_hard_cap" if ticker == "QQQM" else "hard_cap"
        soft_max = _number(band.get(soft_key)) * 100.0
        hard_cap = _number(band.get(cap_key)) * 100.0
        if current_weight is not None and current_weight >= soft_max - _EPS:
            state, reason = "HOLD_SOFT_MAX", "현재 비중이 Soft Max 이상이라 신규 매수보다 다른 미달축을 우선"
        elif post_weight is not None and post_weight > hard_cap + _EPS:
            state, reason = "BLOCKED_HARD_CAP", "가상 매수 후 Hard Cap을 초과"
        else:
            state, reason = "SHADOW_ALLOWED", "Soft Max·Hard Cap 안에서 목적지 전략상 검토 가능"
        limits = {
            "classification": "PERMANENT_OR_VARIABLE",
            "soft_max_pct": soft_max,
            "hard_cap_pct": hard_cap,
        }
    else:
        name_cap = float(satellite["default_name_cap_pct"])
        theme_cap = float(satellite["same_theme_cap_pct"])
        target_theme = str(theme_by_ticker.get(ticker) or "").strip()
        scale = total_before / total_after if total_after > 0 else 1.0
        post_name = (raw_values.get(ticker, 0.0) + requested_usd) / total_after * 100.0
        post_weights = {
            key: value * scale for key, value in weights.items()
        }
        post_weights[ticker] = post_name
        post_satellite = satellite_envelope(
            post_weights, market_state=market_state,
            theme_by_ticker=theme_by_ticker)
        post_sat = float(post_satellite["total_weight_pct"])
        post_bucket = float(post_satellite["growth_bucket_weight_pct"])
        bucket_band = post_satellite["growth_bucket_band_pct"]
        theme_after = (
            float(post_satellite["theme_weights_pct"].get(target_theme, 0.0))
            if target_theme else None
        )
        state_buys_allowed = bool(
            ADAPTIVE_GROWTH_POLICY["satellite"]["new_buys_by_state"][
                _state(market_state)])
        if not state_buys_allowed:
            state, reason = "BLOCKED_SATELLITE_BUY", "현재 상태에서는 신규 위성 매수를 허용하지 않음"
        elif post_name > name_cap + _EPS:
            state, reason = "BLOCKED_SATELLITE_NAME_CAP", "가상 매수 후 위성 개별 2% Hard Cap 초과"
        elif not target_theme or post_satellite["theme_evidence"] != "AVAILABLE":
            state, reason = (
                "REVIEW_REQUIRED_THEME_CLASSIFICATION",
                "동일 테마 4%를 검증할 분류가 없어 신규 위성 매수 판정을 보류",
            )
        elif theme_after is not None and theme_after > theme_cap + _EPS:
            state, reason = "BLOCKED_SATELLITE_THEME_CAP", "가상 매수 후 동일 테마 4% Hard Cap 초과"
        elif post_bucket > float(bucket_band["hard_cap"]) + _EPS:
            state, reason = "BLOCKED_GROWTH_BUCKET_HARD_CAP", "가상 매수 후 QQQM+위성 통합 버킷 Hard Cap 초과"
        elif float(satellite["growth_bucket_weight_pct"]) >= float(bucket_band["soft_max"]) - _EPS:
            state, reason = "HOLD_GROWTH_BUCKET_SOFT_MAX", "통합 성장 버킷이 Soft Max 이상이라 신규 위험 확대보다 다른 미달축을 우선"
        else:
            state, reason = "REVIEW_SATELLITE", "포트폴리오 한도는 통과했으며 기업 평가는 별도 시스템에서 확인 필요"
        limits = {
            "classification": "SATELLITE",
            "name_cap_pct": name_cap,
            "same_theme_cap_pct": theme_cap,
            "concentration_group": target_theme or None,
            "theme_after_pct": round(theme_after, 4) if theme_after is not None else None,
            "post_satellite_pct": round(post_sat, 4),
            "post_growth_bucket_pct": round(post_bucket, 4),
            "growth_bucket_band_pct": bucket_band,
        }
    return {
        **base,
        "state": state,
        "reason": reason,
        "ticker": ticker,
        "funding_source": funding,
        "requested_usd": round(requested_usd, 2),
        "spot_fx_rate": round(float(fx), 4),
        "effective_fx_rate": round(effective_fx, 4),
        "fx_spread_bps": round(fx_spread_bps, 4),
        "costs_configured": bool(execution_costs.get("costs_configured")),
        "weight_before_pct": round(current_weight, 4) if current_weight is not None else None,
        "weight_after_pct": round(post_weight, 4) if post_weight is not None else None,
        "limits": limits,
    }


def adaptive_mdd_directive(
    *,
    qqq_mdd: float | None,
    market_state: str,
    gear_state: str | None = None,
    sma20_confirmed: bool = False,
    sma60_confirmed: bool = False,
    risk_buys_blocked: bool = False,
    qld_buys_blocked: bool = False,
    data_ready: bool = True,
) -> dict:
    """신전략의 QQQM 선발대→QLD 본대 MDD 지시를 그림자로 계산한다."""
    state = _state(market_state)
    mdd = finite_or_none(qqq_mdd)
    cfg = ADAPTIVE_RUNTIME_POLICY["deep_buy"]
    if mdd is None or not data_ready:
        return {"state": "BLOCKED_DATA", "active": False, "actions": [],
                "orders_enabled": False}
    if mdd <= MDD_LEVELS["level3"]:
        level = "LEVEL3"
    elif mdd <= MDD_LEVELS["level2"]:
        level = "LEVEL2"
    elif mdd <= MDD_LEVELS["level_alert"]:
        level = "ALERT"
    elif mdd <= MDD_LEVELS["level1"]:
        level = "LEVEL1"
    else:
        return {"state": "PEACETIME", "active": False, "level": None,
                "actions": [], "orders_enabled": False}

    actions = []
    if level == "ALERT":
        actions.append({"action": "WATCH", "ticker": "CASH_EQUIV", "funding_fraction": 0.0,
                        "reason": "-15% 경보는 신규 교전 없이 위기 알파와 다음 단계를 관찰"})
    else:
        fraction = float(cfg["scout_fraction"])
        gear = str(gear_state or "standby").casefold()
        if risk_buys_blocked:
            actions.append({
                "action": "HOLD", "ticker": "CASH_EQUIV", "funding_fraction": 0.0,
                "reason": f"{level}이지만 상위 위기·데이터 전술이 위험매수를 차단",
            })
        elif gear != "standby" and qld_buys_blocked:
            actions.append({
                "action": "HOLD", "ticker": "CASH_EQUIV", "funding_fraction": 0.0,
                "reason": f"{level}이지만 SKEW·컷로스·상태 전술이 QLD 본대 매수를 차단",
            })
        elif gear == "standby":
            actions.append({
                "action": "REVIEW_BUY", "ticker": cfg["scout_ticker"],
                "funding_fraction": fraction,
                "tranche": "SCOUT",
                "reason": f"{level} QQQM 1배수 선발대; 실제 현금·Crisis·데이터 재검증 필요",
            })
        elif gear == "scout_qqq" and sma20_confirmed:
            actions.append({
                "action": "REVIEW_BUY", "ticker": cfg["main_ticker"],
                "funding_fraction": float(cfg["main1_fraction_after_sma20"]),
                "tranche": "MAIN1",
                "reason": "QQQM 선발대 이후 SMA20 확인; QLD 본대 1차와 교전 상한 재검증",
            })
        elif gear == "main_qqq" and sma60_confirmed:
            actions.append({
                "action": "REVIEW_BUY", "ticker": cfg["main_ticker"],
                "funding_fraction": float(cfg["main2_fraction_after_sma60"]),
                "tranche": "MAIN2",
                "reason": "QLD 본대 1차 이후 SMA60 확인; 잔여 본대와 교전 상한 재검증",
            })
        elif gear == "main_qld":
            actions.append({
                "action": "HOLD", "ticker": "CASH_EQUIV", "funding_fraction": 0.0,
                "reason": "현재 MDD 사이클의 선발대·본대 교전 완료; 추가 추격 금지",
            })
        else:
            actions.append({
                "action": "HOLD", "ticker": "CASH_EQUIV", "funding_fraction": 0.0,
                "reason": f"{level} 선발대 이후 추세 확인 전 QLD 본대 보류",
            })
    return {
        "state": "SHADOW_ACTIVE",
        "active": True,
        "level": level,
        "qqq_mdd": float(mdd),
        "market_state": state,
        "immediate_level3_all_in": bool(cfg["level3_immediate_all_in"]),
        "tranche_plan": {
            "SCOUT": float(cfg["scout_fraction"]),
            "MAIN1": float(cfg["main1_fraction_after_sma20"]),
            "MAIN2": float(cfg["main2_fraction_after_sma60"]),
        },
        "initial_capital_denominator_fixed": bool(
            cfg["initial_capital_denominator_fixed"]),
        "engaged_wartime_caps_pct": {
            ticker: float(cap) * 100.0
            for ticker, cap in cfg["engaged_wartime_caps"].items()
        },
        "actions": actions,
        "review_only": True,
        "orders_enabled": False,
    }


def build_adaptive_shadow_decision(
    *,
    authority: Mapping | None,
    market_state: str,
    market_values_usd: Mapping[str, float],
    cash_equiv_value_usd: float,
    qqq_mdd: float | None,
    gear_state: str | None = None,
    economic_quadrant: str | None = None,
    qld_effective_cap_pct: float | None = None,
    month_end_streaks: Mapping[str, int] | None = None,
    risk_override: bool = False,
    sma20_confirmed: bool = False,
    sma60_confirmed: bool = False,
    risk_buys_blocked: bool = False,
    blocked_buy_tickers: Sequence[str] | None = None,
    contribution_park_fraction: float = 0.0,
    satellite_theme_by_ticker: Mapping[str, str] | None = None,
) -> dict:
    """화면·DecisionPacket용 신전략 생산 판단을 한 번에 만든다."""
    weights, total, issues = _weights(
        market_values_usd, cash_equiv_value_usd=cash_equiv_value_usd)
    runtime = adaptive_runtime_contract(authority)
    return {
        "schema_version": "adaptive_policy_decision.v2",
        "policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
        "runtime": runtime,
        "review_only": not bool((authority or {}).get("adaptive_production")),
        "policy_authority": (
            "PRODUCTION" if (authority or {}).get("adaptive_production")
            else "BLOCKED_POLICY_AUTHORITY"
        ),
        "orders_enabled": False,
        "accounting": {"valid": not issues, "total_value_usd": total,
                       "weights_pct": weights, "issues": issues},
        "satellite": satellite_envelope(
            weights,
            total_value_usd=total,
            market_state=market_state,
            theme_by_ticker=satellite_theme_by_ticker,
        ),
        "hard_cap_plan": plan_hard_cap_sales_shadow(
            market_state=market_state,
            market_values_usd=market_values_usd,
            cash_equiv_value_usd=cash_equiv_value_usd,
            month_end_streaks=month_end_streaks,
            risk_override=risk_override,
            economic_quadrant=economic_quadrant,
            qld_effective_cap_pct=qld_effective_cap_pct,
            satellite_theme_by_ticker=satellite_theme_by_ticker,
            risk_buys_blocked=risk_buys_blocked,
            blocked_buy_tickers=blocked_buy_tickers,
        ) if not issues else {"state": "BLOCKED_INPUT", "sales": []},
        "mdd_directive": adaptive_mdd_directive(
            qqq_mdd=qqq_mdd, market_state=market_state,
            gear_state=gear_state,
            sma20_confirmed=sma20_confirmed,
            sma60_confirmed=sma60_confirmed,
            risk_buys_blocked=risk_buys_blocked,
            qld_buys_blocked="QLD" in {
                str(ticker).upper() for ticker in (blocked_buy_tickers or ())
            },
            data_ready=not issues),
        "strategy_controls": {
            "blocked_buy_tickers": sorted({
                str(ticker).upper() for ticker in (blocked_buy_tickers or ())
            }),
            "contribution_park_fraction": min(
                1.0, max(0.0, _number(contribution_park_fraction))),
        },
        "tactical_overrides": deepcopy(
            ADAPTIVE_GROWTH_POLICY["tactical_overrides"]),
        "factor_rotation_enabled": bool(
            ADAPTIVE_RUNTIME_POLICY["factor_rotation_enabled"]),
    }
