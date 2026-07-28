"""Phase 33 장기채 하방 헤지 건강도(DHH) 독립 에피소드 백테스트.

DB 쓰기 0, 생산 연결 0. SPY -10% 하향 돌파 에피소드의 전일 정보만으로 DHH를
계산하고 이후 21거래일 EDV 성과를 평가한다.
"""

from __future__ import annotations

import sys
from typing import Any

import numpy as np
import pandas as pd

from analyzers.duration_hedge_health import calculate_duration_hedge_health


def _normalise_prices(values: pd.Series) -> pd.Series:
    out = pd.Series(
        pd.to_numeric(values, errors="coerce").to_numpy(),
        index=pd.to_datetime(values.index, errors="coerce"),
    )
    out = out[~out.index.isna()]
    out = out.groupby(level=0, sort=True).last()
    out = out[np.isfinite(out.to_numpy()) & (out.to_numpy() > 0)]
    return out


def build_stress_episodes(
    spy_prices: pd.Series,
    edv_prices: pd.Series,
    *,
    onset_drawdown: float = -0.10,
    rearm_drawdown: float = -0.05,
    rearm_days: int = 20,
    horizon: int = 21,
) -> list[dict[str, Any]]:
    """서로 재장전 구간이 분리된 SPY 스트레스 에피소드를 만든다."""
    spy = _normalise_prices(spy_prices)
    edv = _normalise_prices(edv_prices)
    # SPY 252일 고점은 EDV 상장일보다 앞선 SPY 이력도 써야 한다. 먼저 교집합을
    # 만들면 2008처럼 EDV 상장 초기의 유효 위기를 부당하게 누락한다.
    spy_drawdown = spy / spy.rolling(252).max() - 1
    prices = pd.concat({"SPY": spy, "EDV": edv}, axis=1, join="inner").dropna()
    if len(prices) < 2:
        return []

    drawdown = spy_drawdown.reindex(prices.index)
    armed = True
    recovery_run = 0
    episodes: list[dict[str, Any]] = []

    for i in range(1, len(prices)):
        dd = float(drawdown.iloc[i])
        prev_dd = float(drawdown.iloc[i - 1])
        if not np.isfinite(dd) or not np.isfinite(prev_dd):
            continue

        if not armed:
            recovery_run = recovery_run + 1 if dd > rearm_drawdown else 0
            if recovery_run >= rearm_days:
                armed = True
                recovery_run = 0
            continue

        if prev_dd > onset_drawdown and dd <= onset_drawdown:
            armed = False
            recovery_run = 0
            if i + horizon >= len(prices):
                continue

            # 반드시 시작일 전일까지의 정보만 전달한다.
            health = calculate_duration_hedge_health(
                prices["SPY"].iloc[:i],
                prices["EDV"].iloc[:i],
            )
            spy_fwd = float(prices["SPY"].iloc[i + horizon] / prices["SPY"].iloc[i] - 1)
            edv_fwd = float(prices["EDV"].iloc[i + horizon] / prices["EDV"].iloc[i] - 1)
            corr = health.get("corr_63")
            baseline = (
                "HEALTHY" if corr is not None and corr <= -0.10
                else "IMPAIRED" if corr is not None and corr >= 0.10
                else "MIXED"
            )
            episodes.append({
                "date": prices.index[i].strftime("%Y-%m-%d"),
                "drawdown": round(dd, 4),
                "state": health["state"],
                "available": health["available"],
                "reason": health["reason"],
                "baseline_state": baseline,
                "corr_63": corr,
                "downside_beta": health.get("downside_beta"),
                "downside_hit_rate": health.get("downside_hit_rate"),
                "spy_fwd_21": round(spy_fwd, 6),
                "edv_fwd_21": round(edv_fwd, 6),
                "hedge_success": spy_fwd < 0 and edv_fwd > 0,
            })
    return episodes


def _balanced_accuracy(rows: list[dict[str, Any]], field: str) -> float | None:
    classified = [r for r in rows if r[field] in ("HEALTHY", "IMPAIRED")]
    positives = [r for r in classified if r["hedge_success"]]
    negatives = [r for r in classified if not r["hedge_success"]]
    if not positives or not negatives:
        return None
    sensitivity = sum(r[field] == "HEALTHY" for r in positives) / len(positives)
    specificity = sum(r[field] == "IMPAIRED" for r in negatives) / len(negatives)
    return (sensitivity + specificity) / 2


def evaluate_episodes(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """설계서 §9 관문 계산에 필요한 요약을 반환한다."""
    total = len(rows)
    classified = [r for r in rows if r["state"] in ("HEALTHY", "IMPAIRED")]
    healthy = [r for r in rows if r["state"] == "HEALTHY"]
    impaired = [r for r in rows if r["state"] == "IMPAIRED"]

    def _mean_edv(group: list[dict[str, Any]]) -> float | None:
        if not group:
            return None
        return float(np.mean([r["edv_fwd_21"] for r in group]))

    healthy_mean = _mean_edv(healthy)
    impaired_mean = _mean_edv(impaired)
    spread = (
        healthy_mean - impaired_mean
        if healthy_mean is not None and impaired_mean is not None else None
    )
    return {
        "episodes": total,
        "classified": len(classified),
        "coverage": len(classified) / total if total else None,
        "healthy_n": len(healthy),
        "impaired_n": len(impaired),
        "healthy_edv_mean": healthy_mean,
        "impaired_edv_mean": impaired_mean,
        "edv_mean_spread": spread,
        "balanced_accuracy": _balanced_accuracy(rows, "state"),
        "baseline_balanced_accuracy": _balanced_accuracy(rows, "baseline_state"),
    }


def assess_gates(rows: list[dict[str, Any]]) -> dict[str, Any]:
    dev = [r for r in rows if r["date"] < "2020-01-01"]
    oos = [r for r in rows if r["date"] >= "2020-01-01"]
    dev_eval = evaluate_episodes(dev)
    oos_eval = evaluate_episodes(oos)

    ba = oos_eval["balanced_accuracy"]
    base_ba = oos_eval["baseline_balanced_accuracy"]
    gates = {
        "total_episodes>=8": len(rows) >= 8,
        "oos_episodes>=3": len(oos) >= 3,
        "coverage>=50%": (
            dev_eval["coverage"] is not None
            and oos_eval["coverage"] is not None
            and dev_eval["coverage"] >= 0.50
            and oos_eval["coverage"] >= 0.50
        ),
        "edv_spread>=5pp": (
            dev_eval["edv_mean_spread"] is not None
            and oos_eval["edv_mean_spread"] is not None
            and dev_eval["edv_mean_spread"] >= 0.05
            and oos_eval["edv_mean_spread"] >= 0.05
        ),
        "oos_balanced_accuracy>=0.60": ba is not None and ba >= 0.60,
        "increment_vs_corr>=0.05": (
            ba is not None and base_ba is not None and ba - base_ba >= 0.05
        ),
    }
    sample_sufficient = (
        gates["total_episodes>=8"] and gates["oos_episodes>=3"]
    )
    verdict = (
        "PASS" if all(gates.values())
        else "REJECT" if sample_sufficient
        else "INSUFFICIENT"
    )
    return {
        "development": dev_eval,
        "oos": oos_eval,
        "gates": gates,
        "verdict": verdict,
    }


def _fetch_adjusted_close(ticker: str) -> pd.Series:
    import yfinance as yf

    history = yf.Ticker(ticker).history(period="max", auto_adjust=True)
    if history.empty or "Close" not in history:
        raise RuntimeError(f"{ticker} 조정 종가 이력 없음")
    close = history["Close"].dropna()
    close.index = close.index.normalize().tz_localize(None)
    return close


def main() -> int:
    print("═" * 68)
    print("  Phase 33 DHH — 독립 스트레스 에피소드 OOS 반증")
    print("  생산 연결 0 / 임계값 사후 조정 금지")
    print("═" * 68)
    try:
        spy = _fetch_adjusted_close("SPY")
        edv = _fetch_adjusted_close("EDV")
    except Exception as exc:
        print(f"❌ 이력 수집 실패: {exc}")
        return 1

    common = spy.index.intersection(edv.index).sort_values()
    print(
        f"공통 조정종가: {common[0].date()}~{common[-1].date()} "
        f"({len(common)}거래일)"
    )
    rows = build_stress_episodes(spy, edv)
    if not rows:
        print("❌ 평가 가능한 독립 에피소드 없음")
        return 1

    frame = pd.DataFrame(rows)
    print(frame.to_string(index=False))
    result = assess_gates(rows)
    print("\n── 개발 구간 ──")
    print(result["development"])
    print("\n── OOS 구간 ──")
    print(result["oos"])
    print("\n── 승격 관문 ──")
    for name, passed in result["gates"].items():
        print(f"  {'✅' if passed else '❌'} {name}")
    print(f"\n최종: {result['verdict']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
