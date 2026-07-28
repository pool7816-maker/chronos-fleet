"""장기채 하방 헤지 건강도(DHH) 연구 코어.

SPY와 EDV의 날짜 인덱스 조정 종가만 받아 최근 실현 관계를 계산한다.
DB·네트워크·Streamlit에 의존하지 않으며, Phase 33 승격 전까지 연구 전용이다.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd


PAIR_WINDOW = 126
CORR_WINDOW = 63
MIN_PAIRED_RETURNS = 100
MIN_DOWNSIDE_DAYS = 20
DOWNSIDE_QUANTILE = 0.25


def _unknown(
    reason: str,
    *,
    asof: str | None = None,
    paired_days: int = 0,
    downside_days: int = 0,
) -> dict[str, Any]:
    return {
        "available": False,
        "state": "UNKNOWN",
        "asof": asof,
        "paired_days": paired_days,
        "downside_days": downside_days,
        "corr_63": None,
        "downside_beta": None,
        "downside_hit_rate": None,
        "reason": reason,
        "research_only": True,
    }


def _as_price_series(values: Any) -> pd.Series | None:
    """날짜 인덱스 가격을 정규화한다. 값이 없는 입력은 None."""
    if values is None:
        return None
    if isinstance(values, pd.Series):
        series = values.copy()
    elif isinstance(values, Mapping):
        series = pd.Series(dict(values))
    else:
        return None
    if series.empty:
        return None

    index = pd.to_datetime(series.index, errors="coerce")
    numeric = pd.to_numeric(series, errors="coerce")
    series = pd.Series(numeric.to_numpy(), index=index)
    series = series[~series.index.isna()]
    if series.empty:
        return None

    # 중복 날짜는 마지막 관측 하나만 사용한다. 정렬 후에도 원래 입력에서 같은
    # 날짜의 마지막 값이 유지된다.
    series = series.groupby(level=0, sort=True).last()
    finite_positive = np.isfinite(series.to_numpy()) & (series.to_numpy() > 0)
    series = series[finite_positive]
    return series if not series.empty else None


def calculate_duration_hedge_health(
    spy_prices: Any,
    edv_prices: Any,
    *,
    pair_window: int = PAIR_WINDOW,
    corr_window: int = CORR_WINDOW,
    min_paired_returns: int = MIN_PAIRED_RETURNS,
    min_downside_days: int = MIN_DOWNSIDE_DAYS,
    downside_quantile: float = DOWNSIDE_QUANTILE,
) -> dict[str, Any]:
    """SPY 하방일의 EDV 실현 헤지 관계를 계산한다.

    입력은 날짜 인덱스 ``pandas.Series`` 또는 ``{date: price}`` 매핑이다.
    날짜 교집합만 사용하며 선행 채움은 하지 않는다.
    """
    spy = _as_price_series(spy_prices)
    edv = _as_price_series(edv_prices)
    if spy is None or edv is None:
        return _unknown("missing_series")

    prices = pd.concat({"SPY": spy, "EDV": edv}, axis=1, join="inner")
    prices = prices.dropna()
    if prices.empty:
        return _unknown("missing_series")
    asof = prices.index[-1].strftime("%Y-%m-%d")

    returns = prices.pct_change(fill_method=None).dropna()
    finite = np.isfinite(returns["SPY"].to_numpy())
    finite &= np.isfinite(returns["EDV"].to_numpy())
    returns = returns[finite]
    paired_days = len(returns)
    if paired_days < min_paired_returns:
        return _unknown(
            "insufficient_pairs", asof=asof, paired_days=paired_days,
        )

    window = returns.tail(pair_window)
    corr_tail = window.tail(corr_window)
    if len(corr_tail) < corr_window:
        return _unknown(
            "insufficient_pairs", asof=asof, paired_days=paired_days,
        )

    corr = float(corr_tail["SPY"].corr(corr_tail["EDV"]))
    if not np.isfinite(corr):
        return _unknown(
            "zero_variance", asof=asof, paired_days=paired_days,
        )

    cutoff = float(window["SPY"].quantile(downside_quantile))
    downside = window[(window["SPY"] <= cutoff) & (window["SPY"] < 0)]
    downside_days = len(downside)
    if downside_days < min_downside_days:
        return _unknown(
            "insufficient_downside",
            asof=asof,
            paired_days=paired_days,
            downside_days=downside_days,
        )

    spy_var = float(downside["SPY"].var())
    if not np.isfinite(spy_var) or spy_var <= 0:
        return _unknown(
            "zero_variance",
            asof=asof,
            paired_days=paired_days,
            downside_days=downside_days,
        )

    beta = float(downside["EDV"].cov(downside["SPY"]) / spy_var)
    hit_rate = float((downside["EDV"] > 0).mean())
    if not all(np.isfinite(x) for x in (beta, hit_rate)):
        return _unknown(
            "non_finite",
            asof=asof,
            paired_days=paired_days,
            downside_days=downside_days,
        )

    if corr <= -0.10 and beta <= -0.10 and hit_rate >= 0.55:
        state = "HEALTHY"
    elif corr >= 0.10 and beta >= 0.00 and hit_rate <= 0.45:
        state = "IMPAIRED"
    else:
        state = "MIXED"

    return {
        "available": True,
        "state": state,
        "asof": asof,
        "paired_days": paired_days,
        "downside_days": downside_days,
        "corr_63": round(corr, 4),
        "downside_beta": round(beta, 4),
        "downside_hit_rate": round(hit_rate, 4),
        "reason": None,
        "research_only": True,
    }
