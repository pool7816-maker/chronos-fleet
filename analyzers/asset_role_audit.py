"""Phase 34 자산 역할 감사(ARA) 공통 연구 엔진.

날짜 인덱스 조정 종가만 입력받는 순수 계산 모듈이다. DB·네트워크·Streamlit에
의존하지 않으며 생산 승격 전까지 모든 결과는 ``research_only=True``다.
"""

from __future__ import annotations

from collections.abc import Mapping
from hashlib import sha256
from typing import Any

import numpy as np
import pandas as pd


FIDELITY_MIN_DAYS = 504
LONG_ROLE_MIN_DAYS = 756
OOS_MIN_DAYS = 252
DEV_FRACTION = 0.70
ROLLING_CORR_DAYS = 252
TRAILING_THREE_YEAR_DAYS = 756


def normalize_price_series(values: Any, name: str | None = None) -> pd.Series:
    """날짜 인덱스 가격을 정렬·중복 제거·유한 양수 필터링한다."""
    if values is None:
        return pd.Series(dtype=float, name=name)
    if isinstance(values, pd.Series):
        series = values.copy()
    elif isinstance(values, Mapping):
        series = pd.Series(dict(values))
    else:
        return pd.Series(dtype=float, name=name)
    if series.empty:
        return pd.Series(dtype=float, name=name or series.name)

    index = pd.DatetimeIndex(pd.to_datetime(series.index, errors="coerce"))
    if index.tz is not None:
        index = index.tz_localize(None)
    index = index.normalize()
    numeric = pd.to_numeric(series, errors="coerce")
    series = pd.Series(numeric.to_numpy(), index=index, name=name or series.name)
    series = series[~series.index.isna()]
    series = series.groupby(level=0, sort=True).last()
    finite_positive = np.isfinite(series.to_numpy()) & (series.to_numpy() > 0)
    return series[finite_positive].astype(float)


def align_prices(series_by_ticker: Mapping[str, Any]) -> pd.DataFrame:
    """모든 계열의 실제 날짜 교집합만 반환한다. 선행 채움은 하지 않는다."""
    normalized = {
        ticker: normalize_price_series(values, ticker)
        for ticker, values in series_by_ticker.items()
    }
    if not normalized or any(series.empty for series in normalized.values()):
        return pd.DataFrame(columns=list(normalized))
    frame = pd.concat(normalized, axis=1, join="inner").dropna()
    if frame.empty:
        return frame
    finite = np.isfinite(frame.to_numpy()).all(axis=1)
    positive = (frame.to_numpy() > 0).all(axis=1)
    return frame.loc[finite & positive].sort_index()


def adjusted_returns(prices: pd.DataFrame) -> pd.DataFrame:
    """조정 종가 프레임을 단순 일간 수익률로 변환한다."""
    if prices.empty or len(prices) < 2:
        return pd.DataFrame(columns=prices.columns)
    returns = prices.pct_change(fill_method=None).dropna(how="any")
    finite = np.isfinite(returns.to_numpy()).all(axis=1)
    return returns.loc[finite]


def series_manifest(values: Any, ticker: str) -> dict[str, Any]:
    """정규화 가격의 재현용 범위와 SHA-256을 반환한다."""
    series = normalize_price_series(values, ticker)
    if series.empty:
        return {
            "ticker": ticker,
            "start": None,
            "end": None,
            "rows": 0,
            "sha256": None,
        }
    payload = "".join(
        f"{idx.strftime('%Y-%m-%d')},{float(value):.12g}\n"
        for idx, value in series.items()
    ).encode("utf-8")
    return {
        "ticker": ticker,
        "start": series.index[0].strftime("%Y-%m-%d"),
        "end": series.index[-1].strftime("%Y-%m-%d"),
        "rows": len(series),
        "sha256": sha256(payload).hexdigest(),
    }


def chronological_split(
    values: pd.DataFrame,
    dev_fraction: float = DEV_FRACTION,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """시간순 개발/OOS 분할. 1일 반올림 잔여는 개발 구간에 둔다."""
    if values.empty:
        return values.copy(), values.copy()
    cut = int(np.ceil(len(values) * dev_fraction))
    cut = min(max(cut, 1), len(values))
    return values.iloc[:cut].copy(), values.iloc[cut:].copy()


def linear_exposure(y: pd.Series, x: pd.Series) -> dict[str, float | None]:
    """절편을 포함한 단일 요인 OLS 요약."""
    pair = pd.concat({"y": y, "x": x}, axis=1, join="inner").dropna()
    if len(pair) < 2:
        return {"n": len(pair), "alpha_daily": None, "beta": None, "corr": None}
    x_var = float(pair["x"].var())
    if not np.isfinite(x_var) or x_var <= 0:
        return {"n": len(pair), "alpha_daily": None, "beta": None, "corr": None}
    beta = float(pair["y"].cov(pair["x"]) / x_var)
    alpha = float(pair["y"].mean() - beta * pair["x"].mean())
    corr = float(pair["y"].corr(pair["x"]))
    if not all(np.isfinite(v) for v in (beta, alpha, corr)):
        return {"n": len(pair), "alpha_daily": None, "beta": None, "corr": None}
    return {"n": len(pair), "alpha_daily": alpha, "beta": beta, "corr": corr}


def non_overlapping_up_capture(
    qld_returns: pd.Series,
    qqq_returns: pd.Series,
    block_days: int = 63,
) -> dict[str, Any]:
    """비중첩 블록 중 QQQ 누적수익이 양수인 구간의 QLD 참여배수."""
    pair = pd.concat(
        {"QLD": qld_returns, "QQQ": qqq_returns},
        axis=1,
        join="inner",
    ).dropna()
    captures: list[float] = []
    blocks = len(pair) // block_days
    for block in range(blocks):
        window = pair.iloc[block * block_days:(block + 1) * block_days]
        qqq_total = float((1.0 + window["QQQ"]).prod() - 1.0)
        if qqq_total <= 0:
            continue
        qld_total = float((1.0 + window["QLD"]).prod() - 1.0)
        capture = qld_total / qqq_total
        if np.isfinite(capture):
            captures.append(capture)
    return {
        "blocks_total": blocks,
        "blocks_up": len(captures),
        "median": float(np.median(captures)) if captures else None,
        "values": captures,
    }


def performance_metrics(returns: pd.Series) -> dict[str, float | int | None]:
    """ARA 공식 반사실 지표(CAGR/MDD/CVaR5/Calmar)."""
    clean = pd.to_numeric(returns, errors="coerce")
    clean = clean[np.isfinite(clean.to_numpy())]
    if clean.empty:
        return {
            "n": 0, "cagr": None, "mdd": None,
            "cvar5": None, "calmar": None,
        }
    compounded = (1.0 + clean).cumprod()
    if (compounded <= 0).any():
        return {
            "n": len(clean), "cagr": None, "mdd": None,
            "cvar5": None, "calmar": None,
        }
    years = len(clean) / 252.0
    cagr = (
        float(compounded.iloc[-1] ** (1.0 / years) - 1.0)
        if years > 0 else None
    )
    wealth = pd.Series(
        np.concatenate(([1.0], compounded.to_numpy())),
        dtype=float,
    )
    drawdown = wealth / wealth.cummax() - 1.0
    mdd = float(drawdown.min())
    cutoff = float(clean.quantile(0.05))
    tail = clean[clean <= cutoff]
    cvar5 = float(tail.mean()) if not tail.empty else None
    calmar = (
        float(cagr / abs(mdd))
        if cagr is not None and mdd < 0 else None
    )
    return {
        "n": len(clean),
        "cagr": cagr,
        "mdd": mdd,
        "cvar5": cvar5,
        "calmar": calmar,
    }


def monthly_rebalanced_returns(
    prices_by_ticker: Mapping[str, Any],
    weights: Mapping[str, float],
) -> pd.Series:
    """고정 목표비중을 매월 첫 거래일에 복원하는 포트폴리오 수익률."""
    active = {ticker: float(weight) for ticker, weight in weights.items()
              if float(weight) > 0}
    if not active or any(weight < 0 for weight in active.values()):
        return pd.Series(dtype=float, name="portfolio")
    total_weight = sum(active.values())
    if not np.isfinite(total_weight) or total_weight <= 0:
        return pd.Series(dtype=float, name="portfolio")
    targets = {ticker: weight / total_weight for ticker, weight in active.items()}

    prices = align_prices({
        ticker: prices_by_ticker.get(ticker) for ticker in active
    })
    returns = adjusted_returns(prices)
    if returns.empty:
        return pd.Series(dtype=float, name="portfolio")

    current = pd.Series(targets, dtype=float)
    output: list[float] = []
    previous_period = None
    for date, row in returns.iterrows():
        period = (date.year, date.month)
        if previous_period is None or period != previous_period:
            current = pd.Series(targets, dtype=float)
        portfolio_return = float((current * row[current.index]).sum())
        output.append(portfolio_return)
        denominator = 1.0 + portfolio_return
        if denominator <= 0 or not np.isfinite(denominator):
            return pd.Series(dtype=float, name="portfolio")
        current = current * (1.0 + row[current.index]) / denominator
        previous_period = period
    return pd.Series(output, index=returns.index, name="portfolio")


def counterfactual_delta(
    base_returns: pd.Series,
    alternative_returns: pd.Series,
) -> dict[str, Any]:
    """공통 날짜에서 base−alternative 공식 지표 차이."""
    pair = pd.concat(
        {"base": base_returns, "alternative": alternative_returns},
        axis=1,
        join="inner",
    ).dropna()
    base = performance_metrics(pair["base"])
    alternative = performance_metrics(pair["alternative"])

    def _delta(key: str) -> float | None:
        left, right = base[key], alternative[key]
        if left is None or right is None:
            return None
        return float(left - right)

    return {
        "n": len(pair),
        "base": base,
        "alternative": alternative,
        "delta_cagr": _delta("cagr"),
        "delta_mdd": _delta("mdd"),
        "delta_cvar5": _delta("cvar5"),
        "delta_calmar": _delta("calmar"),
    }


def _qld_segment_metrics(returns: pd.DataFrame) -> dict[str, Any]:
    exposure = linear_exposure(returns["QLD"], returns["QQQ"])
    capture = non_overlapping_up_capture(returns["QLD"], returns["QQQ"])
    beta = exposure["beta"]
    corr_target = exposure["corr"]
    residual = returns["QLD"] - 2.0 * returns["QQQ"]
    tracking_residual_annual = float(residual.mean() * 252.0)
    qld_perf = performance_metrics(returns["QLD"])
    qqq_perf = performance_metrics(returns["QQQ"])
    mdd_ratio = (
        abs(float(qld_perf["mdd"])) / abs(float(qqq_perf["mdd"]))
        if qld_perf["mdd"] is not None and qqq_perf["mdd"] not in (None, 0)
        else None
    )
    checks = {
        "beta_1.90_2.10": beta is not None and 1.90 <= beta <= 2.10,
        "corr>=0.99": corr_target is not None and corr_target >= 0.99,
        "up_capture>=1.50": (
            capture["median"] is not None and capture["median"] >= 1.50
        ),
    }
    return {
        "n": len(returns),
        "start": returns.index[0].strftime("%Y-%m-%d") if len(returns) else None,
        "end": returns.index[-1].strftime("%Y-%m-%d") if len(returns) else None,
        "daily_beta": beta,
        "corr_to_2x_qqq": corr_target,
        "up_capture_63d_median": capture["median"],
        "up_blocks": capture["blocks_up"],
        "blocks_total": capture["blocks_total"],
        "tracking_residual_annual": tracking_residual_annual,
        "tracking_residual_is_diagnostic": True,
        "qld_mdd": qld_perf["mdd"],
        "qqq_mdd": qqq_perf["mdd"],
        "mdd_ratio": mdd_ratio,
        "checks": checks,
        "passed": all(checks.values()),
    }


def qld_role_audit(
    qld_prices: Any,
    qqq_prices: Any,
    *,
    fleet_prices: Mapping[str, Any] | None = None,
    target_weights: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Phase 34 §7.1 사전등록 기준으로 QLD 역할을 감사한다."""
    prices = align_prices({"QLD": qld_prices, "QQQ": qqq_prices})
    returns = adjusted_returns(prices)
    if len(returns) < FIDELITY_MIN_DAYS:
        return {
            "ticker": "QLD",
            "strategy_version": "daily_2x_nasdaq100_v2",
            "asof": prices.index[-1].strftime("%Y-%m-%d") if len(prices) else None,
            "evidence_quality": "INSUFFICIENT",
            "role_fidelity": "INSUFFICIENT",
            "marginal_utility": None,
            "redundant": None,
            "final_state": "INSUFFICIENT",
            "reasons": [f"paired_returns={len(returns)} < {FIDELITY_MIN_DAYS}"],
            "metrics": {},
            "guardrails": {},
            "research_only": True,
        }

    dev, oos = chronological_split(returns)
    enough_for_final = len(dev) >= FIDELITY_MIN_DAYS and len(oos) >= OOS_MIN_DAYS
    full_metrics = _qld_segment_metrics(returns)
    dev_metrics = _qld_segment_metrics(dev)
    oos_metrics = _qld_segment_metrics(oos) if len(oos) else {}

    reasons: list[str] = []
    if not enough_for_final:
        evidence = "PRELIMINARY"
        fidelity = "PRELIMINARY"
        final_state = "PRELIMINARY"
        reasons.append(
            f"dev={len(dev)}, oos={len(oos)}; "
            f"need dev>={FIDELITY_MIN_DAYS}, oos>={OOS_MIN_DAYS}"
        )
    else:
        evidence = "SUFFICIENT"
        dev_pass = bool(dev_metrics["passed"])
        oos_pass = bool(oos_metrics["passed"])
        if dev_pass and oos_pass:
            fidelity, final_state = "PASS", "ROLE_OK"
        elif not dev_pass and not oos_pass:
            fidelity, final_state = "FAIL", "ROLE_FAIL"
        else:
            fidelity, final_state = "WATCH", "WATCH"
        for segment_name, segment in (("development", dev_metrics), ("oos", oos_metrics)):
            failed = [name for name, passed in segment["checks"].items() if not passed]
            if failed:
                reasons.append(f"{segment_name} failed: {', '.join(failed)}")

    marginal: dict[str, Any] | None = None
    if fleet_prices is not None and target_weights is not None:
        base_weights = {
            ticker: float(weight) for ticker, weight in target_weights.items()
            if float(weight) > 0
        }
        qld_weight = base_weights.get("QLD", 0.0)
        if qld_weight > 0 and "QQQ" in fleet_prices and "SGOV" in fleet_prices:
            qqq_weights = dict(base_weights)
            qqq_weights.pop("QLD", None)
            qqq_weights["QQQ"] = qqq_weights.get("QQQ", 0.0) + qld_weight
            cash_weights = dict(base_weights)
            cash_weights.pop("QLD", None)
            cash_weights["SGOV"] = cash_weights.get("SGOV", 0.0) + qld_weight
            base_returns = monthly_rebalanced_returns(fleet_prices, base_weights)
            qqq_returns = monthly_rebalanced_returns(fleet_prices, qqq_weights)
            cash_returns = monthly_rebalanced_returns(fleet_prices, cash_weights)
            common_n = min(len(base_returns), len(qqq_returns), len(cash_returns))
            marginal = {
                "evidence_quality": (
                    "SUFFICIENT" if common_n >= LONG_ROLE_MIN_DAYS
                    else "PRELIMINARY" if common_n >= FIDELITY_MIN_DAYS
                    else "INSUFFICIENT"
                ),
                "base_vs_qqq": counterfactual_delta(base_returns, qqq_returns),
                "base_vs_sgov": counterfactual_delta(base_returns, cash_returns),
            }
            qqq_delta = marginal["base_vs_qqq"]
            marginal["interpretation"] = (
                "RETURN_UP_RISK_WORSE"
                if qqq_delta["delta_cagr"] is not None
                and qqq_delta["delta_cagr"] > 0
                and any(
                    qqq_delta[key] is not None and qqq_delta[key] < 0
                    for key in ("delta_mdd", "delta_cvar5", "delta_calmar")
                )
                else "NO_SINGLE_DIRECTION"
            )

    return {
        "ticker": "QLD",
        "strategy_version": "daily_2x_nasdaq100_v2",
        "asof": prices.index[-1].strftime("%Y-%m-%d"),
        "evidence_quality": evidence,
        "role_fidelity": fidelity,
        "marginal_utility": marginal,
        "redundant": None,
        "final_state": final_state,
        "reasons": reasons,
        "metrics": {
            "full": full_metrics,
            "development": dev_metrics,
            "oos": oos_metrics,
        },
        "guardrails": {
            "tracking_residual_is_diagnostic": True,
            "embedded_financing_not_observed": True,
            "mdd_is_diagnostic_not_failure": True,
        },
        "research_only": True,
    }


def rolling_correlation_summary(
    left_returns: pd.Series,
    right_returns: pd.Series,
    window: int = ROLLING_CORR_DAYS,
) -> dict[str, Any]:
    """공통 일간 수익률의 고정 창 rolling 상관 요약."""
    pair = pd.concat(
        {"left": left_returns, "right": right_returns},
        axis=1,
        join="inner",
    ).dropna()
    if len(pair) < window:
        return {"n": len(pair), "windows": 0, "median": None}
    rolling = pair["left"].rolling(window).corr(pair["right"]).dropna()
    finite = rolling[np.isfinite(rolling.to_numpy())]
    return {
        "n": len(pair),
        "windows": len(finite),
        "median": float(finite.median()) if len(finite) else None,
    }


def trailing_cagr_excess(
    asset_returns: pd.Series,
    cash_returns: pd.Series,
    days: int = TRAILING_THREE_YEAR_DAYS,
) -> dict[str, Any]:
    """최근 고정 거래일의 자산 CAGR−현금 CAGR."""
    pair = pd.concat(
        {"asset": asset_returns, "cash": cash_returns},
        axis=1,
        join="inner",
    ).dropna()
    if len(pair) < days:
        return {
            "n": len(pair),
            "days": days,
            "asset_cagr": None,
            "cash_cagr": None,
            "excess_cagr": None,
            "evidence_quality": "INSUFFICIENT",
        }
    tail = pair.iloc[-days:]
    asset = performance_metrics(tail["asset"])
    cash = performance_metrics(tail["cash"])
    excess = (
        float(asset["cagr"] - cash["cagr"])
        if asset["cagr"] is not None and cash["cagr"] is not None
        else None
    )
    return {
        "n": len(pair),
        "days": days,
        "start": tail.index[0].strftime("%Y-%m-%d"),
        "end": tail.index[-1].strftime("%Y-%m-%d"),
        "asset_cagr": asset["cagr"],
        "cash_cagr": cash["cagr"],
        "excess_cagr": excess,
        "evidence_quality": "SUFFICIENT" if excess is not None else "INSUFFICIENT",
    }


def spy_drawdown_episodes(
    spy_prices: Any,
    threshold: float = -0.10,
) -> list[dict[str, Any]]:
    """SPY 전고점부터 회복까지의 독립 drawdown 사이클을 만든다."""
    prices = normalize_price_series(spy_prices, "SPY")
    if len(prices) < 2 or not (-1.0 < threshold < 0.0):
        return []

    peak_date = prices.index[0]
    peak_value = float(prices.iloc[0])
    active: dict[str, Any] | None = None
    episodes: list[dict[str, Any]] = []

    for date, raw_value in prices.iloc[1:].items():
        value = float(raw_value)
        if active is None:
            if value >= peak_value:
                peak_date, peak_value = date, value
                continue
            drawdown = value / peak_value - 1.0
            if drawdown <= threshold:
                active = {
                    "start": peak_date,
                    "threshold_date": date,
                    "trough_date": date,
                    "peak_value": peak_value,
                    "trough_value": value,
                }
            continue

        if value < active["trough_value"]:
            active["trough_value"] = value
            active["trough_date"] = date
        if value >= active["peak_value"]:
            episodes.append({
                "start": active["start"],
                "threshold_date": active["threshold_date"],
                "trough_date": active["trough_date"],
                "recovery_date": date,
                "spy_drawdown": (
                    active["trough_value"] / active["peak_value"] - 1.0
                ),
            })
            peak_date, peak_value = date, value
            active = None

    if active is not None:
        episodes.append({
            "start": active["start"],
            "threshold_date": active["threshold_date"],
            "trough_date": active["trough_date"],
            "recovery_date": None,
            "spy_drawdown": active["trough_value"] / active["peak_value"] - 1.0,
        })
    return episodes


def trend_crisis_participation(
    asset_prices: Any,
    episodes: list[dict[str, Any]],
) -> dict[str, Any]:
    """ETF가 온전히 관측되는 SPY peak-to-trough 에피소드 성과."""
    prices = normalize_price_series(asset_prices)
    measured: list[dict[str, Any]] = []
    excluded = 0
    for episode in episodes:
        start = episode["start"]
        trough = episode["trough_date"]
        if start not in prices.index or trough not in prices.index:
            excluded += 1
            continue
        asset_return = float(prices.loc[trough] / prices.loc[start] - 1.0)
        measured.append({
            "start": start.strftime("%Y-%m-%d"),
            "trough_date": trough.strftime("%Y-%m-%d"),
            "spy_drawdown": float(episode["spy_drawdown"]),
            "asset_return": asset_return,
            "positive": asset_return > 0.0,
        })
    positive = sum(row["positive"] for row in measured)
    success_rate = positive / len(measured) if measured else None
    if len(measured) < 4:
        state = "INSUFFICIENT"
    else:
        state = "PASS" if success_rate is not None and success_rate >= 0.50 else "FAIL"
    return {
        "episodes_total": len(episodes),
        "episodes_measured": len(measured),
        "episodes_excluded": excluded,
        "positive_episodes": positive,
        "success_rate": success_rate,
        "state": state,
        "details": measured,
    }


def _monthly_rebalanced_from_returns(
    returns: pd.DataFrame,
    weights: Mapping[str, float],
) -> pd.Series:
    active = {
        ticker: float(weight)
        for ticker, weight in weights.items()
        if float(weight) > 0 and ticker in returns.columns
    }
    total = sum(active.values())
    if returns.empty or not active or not np.isfinite(total) or total <= 0:
        return pd.Series(dtype=float, name="portfolio")
    targets = pd.Series(
        {ticker: weight / total for ticker, weight in active.items()},
        dtype=float,
    )
    clean = returns.loc[:, targets.index].dropna()
    if clean.empty:
        return pd.Series(dtype=float, name="portfolio")

    current = targets.copy()
    previous_period = None
    output: list[float] = []
    for date, row in clean.iterrows():
        period = (date.year, date.month)
        if previous_period is None or period != previous_period:
            current = targets.copy()
        portfolio_return = float((current * row).sum())
        denominator = 1.0 + portfolio_return
        if denominator <= 0 or not np.isfinite(denominator):
            return pd.Series(dtype=float, name="portfolio")
        output.append(portfolio_return)
        current = current * (1.0 + row) / denominator
        previous_period = period
    return pd.Series(output, index=clean.index, name="portfolio")


def _trend_redundancy_segment(returns: pd.DataFrame) -> dict[str, Any]:
    corr = rolling_correlation_summary(returns["KMLM"], returns["CTA"])
    mix = _monthly_rebalanced_from_returns(
        returns,
        {"KMLM": 0.5, "CTA": 0.5},
    )
    kmlm_perf = performance_metrics(returns["KMLM"])
    cta_perf = performance_metrics(returns["CTA"])
    mix_perf = performance_metrics(mix)
    kmlm_vol = float(returns["KMLM"].std() * np.sqrt(252.0))
    cta_vol = float(returns["CTA"].std() * np.sqrt(252.0))
    mix_vol = float(mix.std() * np.sqrt(252.0))
    vol_improvement = min(kmlm_vol, cta_vol) - mix_vol
    best_single_cvar = max(
        float(kmlm_perf["cvar5"]),
        float(cta_perf["cvar5"]),
    )
    cvar_improvement = float(mix_perf["cvar5"]) - best_single_cvar
    checks = {
        "corr_median>=0.70": (
            corr["median"] is not None and corr["median"] >= 0.70
        ),
        "vol_improvement<0.50pp": vol_improvement < 0.005,
        "cvar5_improvement<0.05pp": cvar_improvement < 0.0005,
    }
    return {
        "n": len(returns),
        "start": returns.index[0].strftime("%Y-%m-%d"),
        "end": returns.index[-1].strftime("%Y-%m-%d"),
        "rolling_corr": corr,
        "annualized_volatility": {
            "KMLM": kmlm_vol,
            "CTA": cta_vol,
            "mix_50_50": mix_vol,
            "improvement_vs_best_single": vol_improvement,
        },
        "cvar5": {
            "KMLM": kmlm_perf["cvar5"],
            "CTA": cta_perf["cvar5"],
            "mix_50_50": mix_perf["cvar5"],
            "improvement_vs_best_single": cvar_improvement,
        },
        "performance": {
            "KMLM": kmlm_perf,
            "CTA": cta_perf,
            "mix_50_50": mix_perf,
        },
        "checks": checks,
        "redundant": all(checks.values()),
    }


def _trend_asset_metrics(
    ticker: str,
    asset_prices: Any,
    spy_prices: Any,
    agg_prices: Any,
    tlt_prices: Any,
    bil_prices: Any,
    episodes: list[dict[str, Any]],
) -> dict[str, Any]:
    correlations: dict[str, Any] = {}
    for benchmark, values in (
        ("SPY", spy_prices),
        ("AGG", agg_prices),
        ("TLT", tlt_prices),
    ):
        pair = adjusted_returns(align_prices({
            ticker: asset_prices,
            benchmark: values,
        }))
        correlations[benchmark] = rolling_correlation_summary(
            pair[ticker],
            pair[benchmark],
        )
    cash_pair = adjusted_returns(align_prices({
        ticker: asset_prices,
        "BIL": bil_prices,
    }))
    excess = trailing_cagr_excess(cash_pair[ticker], cash_pair["BIL"])
    low_corr_checks = {
        f"{benchmark}_corr_median<=0.30": (
            summary["median"] is not None and summary["median"] <= 0.30
        )
        for benchmark, summary in correlations.items()
    }
    excess_check = (
        excess["excess_cagr"] is not None and excess["excess_cagr"] > 0.0
    )
    diversification_checks = {
        **low_corr_checks,
        "BIL_3y_excess>0": excess_check,
    }
    crisis = trend_crisis_participation(asset_prices, episodes)
    if excess["evidence_quality"] == "INSUFFICIENT":
        diversification_state = "INSUFFICIENT"
    else:
        diversification_state = (
            "PASS" if all(diversification_checks.values()) else "FAIL"
        )
    if crisis["state"] == "INSUFFICIENT":
        final_state = (
            "PRELIMINARY"
            if diversification_state != "FAIL"
            else "WATCH"
        )
    elif diversification_state == "PASS" and crisis["state"] == "PASS":
        final_state = "ROLE_OK"
    elif diversification_state == "FAIL" and crisis["state"] == "FAIL":
        final_state = "ROLE_FAIL"
    else:
        final_state = "WATCH"
    return {
        "ticker": ticker,
        "correlations": correlations,
        "three_year_excess_vs_bil": excess,
        "diversification_checks": diversification_checks,
        "diversification_state": diversification_state,
        "crisis_role": crisis,
        "final_state": final_state,
    }


def trend_sleeve_audit(
    kmlm_prices: Any,
    cta_prices: Any,
    spy_prices: Any,
    agg_prices: Any,
    tlt_prices: Any,
    bil_prices: Any,
    *,
    fleet_prices: Mapping[str, Any] | None = None,
    target_weights: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Phase 34 §7.5 KMLM·CTA 역할과 중복성을 감사한다."""
    common_prices = align_prices({"KMLM": kmlm_prices, "CTA": cta_prices})
    common_returns = adjusted_returns(common_prices)
    episodes = spy_drawdown_episodes(spy_prices)
    assets = {
        "KMLM": _trend_asset_metrics(
            "KMLM", kmlm_prices, spy_prices, agg_prices, tlt_prices,
            bil_prices, episodes,
        ),
        "CTA": _trend_asset_metrics(
            "CTA", cta_prices, spy_prices, agg_prices, tlt_prices,
            bil_prices, episodes,
        ),
    }

    if len(common_returns) < FIDELITY_MIN_DAYS:
        redundancy = {
            "evidence_quality": "INSUFFICIENT",
            "redundant": None,
            "state": "INSUFFICIENT",
            "reasons": [
                f"common_returns={len(common_returns)} < {FIDELITY_MIN_DAYS}"
            ],
        }
    else:
        dev, oos = chronological_split(common_returns)
        enough = len(dev) >= FIDELITY_MIN_DAYS and len(oos) >= OOS_MIN_DAYS
        full_metrics = _trend_redundancy_segment(common_returns)
        dev_metrics = _trend_redundancy_segment(dev)
        oos_metrics = _trend_redundancy_segment(oos) if len(oos) else None
        if enough:
            is_redundant = bool(
                dev_metrics["redundant"]
                and oos_metrics
                and oos_metrics["redundant"]
            )
            redundancy = {
                "evidence_quality": "SUFFICIENT",
                "redundant": is_redundant,
                "state": "REDUNDANT" if is_redundant else "NOT_REDUNDANT",
                "metrics": {
                    "full": full_metrics,
                    "development": dev_metrics,
                    "oos": oos_metrics,
                },
                "reasons": [],
            }
        else:
            redundancy = {
                "evidence_quality": "PRELIMINARY",
                "redundant": None,
                "state": "PRELIMINARY",
                "metrics": {
                    "full": full_metrics,
                    "development": dev_metrics,
                    "oos": oos_metrics,
                },
                "reasons": [
                    f"dev={len(dev)}, oos={len(oos)}; "
                    f"need dev>={FIDELITY_MIN_DAYS}, oos>={OOS_MIN_DAYS}"
                ],
            }

    fleet_counterfactual: dict[str, Any] | None = None
    if fleet_prices is not None and target_weights is not None:
        base_weights = {
            ticker: float(weight)
            for ticker, weight in target_weights.items()
            if float(weight) > 0
        }
        kmlm_weight = base_weights.get("KMLM", 0.0)
        cta_weight = base_weights.get("CTA", 0.0)
        if (
            kmlm_weight > 0
            and cta_weight > 0
            and "SGOV" in fleet_prices
        ):
            variants = {}
            kmlm_only = dict(base_weights)
            kmlm_only["KMLM"] = kmlm_weight + cta_weight
            kmlm_only.pop("CTA", None)
            variants["KMLM_20"] = kmlm_only
            cta_only = dict(base_weights)
            cta_only["CTA"] = kmlm_weight + cta_weight
            cta_only.pop("KMLM", None)
            variants["CTA_20"] = cta_only
            cash = dict(base_weights)
            cash.pop("KMLM", None)
            cash.pop("CTA", None)
            cash["SGOV"] = cash.get("SGOV", 0.0) + kmlm_weight + cta_weight
            variants["SGOV_20"] = cash

            base_returns = monthly_rebalanced_returns(
                fleet_prices,
                base_weights,
            )
            deltas = {}
            for label, weights in variants.items():
                alternative = monthly_rebalanced_returns(fleet_prices, weights)
                deltas[label] = counterfactual_delta(base_returns, alternative)
            common_n = min(delta["n"] for delta in deltas.values())
            fleet_counterfactual = {
                "evidence_quality": (
                    "SUFFICIENT" if common_n >= LONG_ROLE_MIN_DAYS
                    else "PRELIMINARY" if common_n >= FIDELITY_MIN_DAYS
                    else "INSUFFICIENT"
                ),
                "base": "KMLM_10+CTA_10",
                "comparisons": deltas,
            }

    return {
        "pair": "KMLM+CTA",
        "strategy_version": "managed_futures_pair_v1",
        "asof": (
            common_prices.index[-1].strftime("%Y-%m-%d")
            if len(common_prices) else None
        ),
        "common_returns": len(common_returns),
        "assets": assets,
        "redundancy": redundancy,
        "fleet_counterfactual": fleet_counterfactual,
        "research_only": True,
    }


def rolling_annualized_volatility(
    returns: pd.Series,
    window: int = 21,
) -> dict[str, Any]:
    """고정 창 일간 표준편차를 252일 기준으로 연환산한다."""
    clean = pd.to_numeric(returns, errors="coerce")
    clean = clean[np.isfinite(clean.to_numpy())]
    if len(clean) < window:
        return {
            "n": len(clean),
            "window": window,
            "windows": 0,
            "p95": None,
            "median": None,
            "maximum": None,
        }
    values = clean.rolling(window).std().dropna() * np.sqrt(252.0)
    return {
        "n": len(clean),
        "window": window,
        "windows": len(values),
        "p95": float(values.quantile(0.95)),
        "median": float(values.median()),
        "maximum": float(values.max()),
    }


def rolling_max_drawdown_summary(
    returns: pd.Series,
    window: int = 63,
) -> dict[str, Any]:
    """각 고정 창 내부 최대낙폭 중 최악값을 반환한다."""
    clean = pd.to_numeric(returns, errors="coerce")
    clean = clean[np.isfinite(clean.to_numpy())]
    if len(clean) < window:
        return {
            "n": len(clean),
            "window": window,
            "windows": 0,
            "worst": None,
            "median": None,
        }
    drawdowns: list[float] = []
    for end in range(window, len(clean) + 1):
        block = clean.iloc[end - window:end]
        compounded = (1.0 + block).cumprod()
        wealth = pd.Series(
            np.concatenate(([1.0], compounded.to_numpy())),
            dtype=float,
        )
        drawdown = wealth / wealth.cummax() - 1.0
        drawdowns.append(float(drawdown.min()))
    return {
        "n": len(clean),
        "window": window,
        "windows": len(drawdowns),
        "worst": float(min(drawdowns)),
        "median": float(np.median(drawdowns)),
    }


def _sgov_segment_metrics(returns: pd.DataFrame) -> dict[str, Any]:
    volatility = rolling_annualized_volatility(returns["SGOV"])
    drawdown = rolling_max_drawdown_summary(returns["SGOV"])
    tracking_difference = float(
        (returns["SGOV"] - returns["BIL"]).mean() * 252.0
    )
    checks = {
        "volatility_21d_p95<=1.0pct": (
            volatility["p95"] is not None and volatility["p95"] <= 0.01
        ),
        "drawdown_63d_worst>=-0.30pct": (
            drawdown["worst"] is not None and drawdown["worst"] >= -0.003
        ),
        "tracking_vs_BIL>=-0.25pct": tracking_difference >= -0.0025,
    }
    return {
        "n": len(returns),
        "start": returns.index[0].strftime("%Y-%m-%d"),
        "end": returns.index[-1].strftime("%Y-%m-%d"),
        "volatility_21d": volatility,
        "drawdown_63d": drawdown,
        "tracking_difference_annual": tracking_difference,
        "performance": performance_metrics(returns["SGOV"]),
        "checks": checks,
        "passed": all(checks.values()),
    }


def sgov_role_audit(
    sgov_prices: Any,
    bil_prices: Any,
) -> dict[str, Any]:
    """Phase 34 §7.8 SGOV 자본보존·유동성 기준선 역할 감사."""
    prices = align_prices({"SGOV": sgov_prices, "BIL": bil_prices})
    returns = adjusted_returns(prices)
    base = {
        "ticker": "SGOV",
        "strategy_version": "zero_to_three_month_treasury_v1",
        "asof": prices.index[-1].strftime("%Y-%m-%d") if len(prices) else None,
        "research_only": True,
    }
    if len(returns) < FIDELITY_MIN_DAYS:
        return {
            **base,
            "evidence_quality": "INSUFFICIENT",
            "role_fidelity": "INSUFFICIENT",
            "final_state": "INSUFFICIENT",
            "reasons": [f"paired_returns={len(returns)} < {FIDELITY_MIN_DAYS}"],
            "metrics": {},
            "guardrails": {
                "adjusted_prices_required": True,
                "intraday_liquidity_not_inferred": True,
                "fx_risk_out_of_scope": True,
            },
        }

    dev, oos = chronological_split(returns)
    enough = len(dev) >= FIDELITY_MIN_DAYS and len(oos) >= OOS_MIN_DAYS
    full_metrics = _sgov_segment_metrics(returns)
    dev_metrics = _sgov_segment_metrics(dev)
    oos_metrics = _sgov_segment_metrics(oos) if len(oos) else None
    reasons: list[str] = []
    if not enough:
        evidence = "PRELIMINARY"
        fidelity = "PRELIMINARY"
        final_state = "PRELIMINARY"
        reasons.append(
            f"dev={len(dev)}, oos={len(oos)}; "
            f"need dev>={FIDELITY_MIN_DAYS}, oos>={OOS_MIN_DAYS}"
        )
    else:
        evidence = "SUFFICIENT"
        dev_pass = bool(dev_metrics["passed"])
        oos_pass = bool(oos_metrics and oos_metrics["passed"])
        if dev_pass and oos_pass:
            fidelity, final_state = "PASS", "ROLE_OK"
        elif not dev_pass and not oos_pass:
            fidelity, final_state = "FAIL", "ROLE_FAIL"
        else:
            fidelity, final_state = "WATCH", "WATCH"
        for segment_name, segment in (
            ("development", dev_metrics),
            ("oos", oos_metrics),
        ):
            if not segment:
                continue
            failed = [
                name
                for name, passed in segment["checks"].items()
                if not passed
            ]
            if failed:
                reasons.append(f"{segment_name} failed: {', '.join(failed)}")

    return {
        **base,
        "evidence_quality": evidence,
        "role_fidelity": fidelity,
        "final_state": final_state,
        "reasons": reasons,
        "metrics": {
            "full": full_metrics,
            "development": dev_metrics,
            "oos": oos_metrics,
        },
        "guardrails": {
            "adjusted_prices_required": True,
            "intraday_liquidity_not_inferred": True,
            "fx_risk_out_of_scope": True,
        },
    }
