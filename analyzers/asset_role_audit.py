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
    wealth = (1.0 + clean).cumprod()
    if (wealth <= 0).any():
        return {
            "n": len(clean), "cagr": None, "mdd": None,
            "cvar5": None, "calmar": None,
        }
    years = len(clean) / 252.0
    cagr = float(wealth.iloc[-1] ** (1.0 / years) - 1.0) if years > 0 else None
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
