"""채권-주식 동행성과 듀레이션 스트레스를 분리하는 Phase 61 연구 엔진.

Campbell·Pflueger·Viceira의 공식 재현식(주식 수익률에 대한 10년 국채
수익률의 90관측 회귀)을 따른다. 결과는 RESEARCH_SHADOW이며 주문 권위가 없다.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Mapping

import numpy as np
import pandas as pd

from config import BOND_COMOVEMENT_POLICY
from numeric_utils import finite_or_none


METRIC_KEYS = {
    "ready": "BOND_REGIME_DATA_READY",
    "nominal_now": "BOND_BETA_NOMINAL_90D",
    "inflation_now": "BOND_BETA_INFLATION_90D",
    "real_now": "BOND_BETA_REAL_90D",
    "real_direct_now": "BOND_BETA_REAL_DIRECT_90D",
    "nominal_structural": "BOND_BETA_NOMINAL_3Y",
    "inflation_structural": "BOND_BETA_INFLATION_3Y",
    "real_structural": "BOND_BETA_REAL_3Y",
    "real_direct_structural": "BOND_BETA_REAL_DIRECT_3Y",
    "real_yield_change_63d": "BOND_REAL_YIELD_CHG_63D",
    "tlt_1m_pct": "BOND_TLT_1M_PCT",
    "common_observations": "BOND_BETA_COMMON_OBSERVATIONS",
    "completed_quarters": "BOND_BETA_COMPLETED_QUARTERS",
    "reconciliation_gap": "BOND_BETA_REAL_RECONCILIATION_GAP",
}


def _series(values: Any, name: str) -> pd.Series:
    if isinstance(values, pd.Series):
        out = values.copy()
    else:
        out = pd.Series(dict(values or {}), dtype="float64")
    out.index = pd.to_datetime(out.index, errors="coerce").tz_localize(None).normalize()
    out = pd.to_numeric(out, errors="coerce")
    out = out[~out.index.isna() & np.isfinite(out)].sort_index()
    out = out[~out.index.duplicated(keep="last")]
    out.name = name
    return out.astype(float)


def observations_to_series(observations: list[tuple[str, float]], name: str) -> pd.Series:
    """FRED 최신순 관측을 날짜순 Series로 바꾼다. 결측을 채우지 않는다."""
    return _series({d: v for d, v in observations}, name)


def _ols_beta_hc1(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    design = np.column_stack([np.ones(len(x)), x])
    coef, _, rank, _ = np.linalg.lstsq(design, y, rcond=None)
    if rank < 2:
        raise ValueError("singular regression window")
    residual = y - design @ coef
    inv = np.linalg.inv(design.T @ design)
    meat = design.T @ (design * np.square(residual)[:, None])
    # Stata regress, robust와 같은 HC1 finite-sample correction.
    cov = (len(x) / (len(x) - 2)) * inv @ meat @ inv
    beta, se = float(coef[1]), float(np.sqrt(max(0.0, cov[1, 1])))
    if not np.isfinite(beta) or not np.isfinite(se):
        raise ValueError("non-finite regression result")
    return beta, se


def rolling_bond_stock_beta(
    stock_prices: pd.Series,
    yield_levels_pct: pd.Series,
    *,
    window: int | None = None,
    duration_years: float | None = None,
) -> pd.DataFrame:
    """공통 관측일만 사용해 90관측 rolling beta와 HC1 표준오차를 계산한다."""
    policy = BOND_COMOVEMENT_POLICY
    window = int(window or policy["rolling_window_observations"])
    duration = float(duration_years or policy["duration_years"])
    stock = _series(stock_prices, "stock_price")
    yields = _series(yield_levels_pct, "yield")
    joined = pd.concat([stock, yields], axis=1, join="inner").dropna()
    # FRED 휴일 결측을 전일 값으로 채우지 않는다. 정확히 공통 관측만 사용한다.
    joined["stock_return_pct"] = joined["stock_price"].pct_change(fill_method=None) * 100.0
    joined["bond_return_pct"] = -duration * joined["yield"].diff()
    pair = joined[["stock_return_pct", "bond_return_pct"]].dropna()
    rows: list[dict[str, float | int | pd.Timestamp]] = []
    for end in range(window, len(pair) + 1):
        sample = pair.iloc[end - window:end]
        beta, se = _ols_beta_hc1(
            sample["stock_return_pct"].to_numpy(),
            sample["bond_return_pct"].to_numpy(),
        )
        rows.append({"date": sample.index[-1], "beta": beta, "robust_se": se, "n": window})
    if not rows:
        return pd.DataFrame(columns=["beta", "robust_se", "n"])
    return pd.DataFrame(rows).set_index("date")


def structural_beta(
    rolling: pd.DataFrame,
    *,
    as_of: str | date | pd.Timestamp | None = None,
    quarters: int | None = None,
    minimum_quarters: int | None = None,
) -> dict[str, Any]:
    """완료 분기 말 beta의 후행 평균. 현재 미완료 분기는 nowcast로만 쓴다."""
    policy = BOND_COMOVEMENT_POLICY
    quarters = int(quarters or policy["structural_quarters"])
    minimum = int(minimum_quarters or policy["minimum_structural_quarters"])
    if rolling.empty:
        return {"value": None, "quarter_count": 0, "quarter_values": {}}
    cutoff = pd.Timestamp(as_of or rolling.index.max()).normalize()
    current_period = cutoff.to_period("Q")
    values = rolling.loc[rolling.index <= cutoff, "beta"].dropna()
    values = values[values.index.to_period("Q") < current_period]
    qend = values.groupby(values.index.to_period("Q")).last().tail(quarters)
    if len(qend) < minimum:
        return {
            "value": None,
            "quarter_count": int(len(qend)),
            "quarter_values": {str(k): float(v) for k, v in qend.items()},
        }
    return {
        "value": float(qend.mean()),
        "quarter_count": int(len(qend)),
        "quarter_values": {str(k): float(v) for k, v in qend.items()},
    }


def _duration_stress(real_yield_change_63d: float | None, move: float | None,
                     tlt_1m_pct: float | None) -> str:
    p = BOND_COMOVEMENT_POLICY["duration_stress"]
    real = finite_or_none(real_yield_change_63d)
    mv = finite_or_none(move)
    tlt = finite_or_none(tlt_1m_pct)
    severe = (
        (real is not None and real >= p["real_yield_change_63d_severe_pp"])
        or (mv is not None and mv >= p["move_severe"] and tlt is not None and tlt < 0)
    )
    caution = (
        severe
        or (real is not None and real >= p["real_yield_change_63d_caution_pp"])
        or (mv is not None and mv >= p["move_caution"])
        or (tlt is not None and tlt <= p["tlt_1m_loss_caution_pct"])
    )
    return "SEVERE" if severe else "CAUTION" if caution else "NORMAL"


def classify_bond_regime(metrics: Mapping[str, Any], *, move: float | None = None,
                         tlt_1m_pct: float | None = None) -> dict[str, Any]:
    """동행성 유형과 실제 듀레이션 스트레스를 분리해 연구 상태를 만든다."""
    policy = BOND_COMOVEMENT_POLICY
    if finite_or_none(metrics.get("ready")) != 1.0:
        return _blocked("수집 성공 표지가 없거나 최신 채권 동행성 계산이 실패했습니다.")
    nominal = finite_or_none(metrics.get("nominal_structural"))
    real = finite_or_none(metrics.get("real_structural"))
    inflation = finite_or_none(metrics.get("inflation_structural"))
    now = finite_or_none(metrics.get("nominal_now"))
    if None in (nominal, real, inflation, now):
        return _blocked("완료 분기 구조 beta 또는 90일 nowcast가 부족합니다.")

    defensive = float(policy["beta_defensive_max"])
    risky = float(policy["beta_risky_min"])
    component = float(policy["component_risky_min"])
    if nominal <= defensive:
        comovement = "DEFENSIVE_CONFIRMED"
    elif nominal >= risky and real >= component and inflation >= component:
        comovement = "FULLY_IMPAIRED"
    elif nominal >= risky and real >= component:
        comovement = "REAL_RATE_IMPAIRED"
    elif nominal >= risky and inflation >= component:
        comovement = "INFLATION_IMPAIRED"
    else:
        comovement = "MIXED_TRANSITION"

    conflict = (
        (nominal <= defensive and now >= policy["nowcast_conflict_buffer"])
        or (nominal >= risky and now <= -policy["nowcast_conflict_buffer"])
    )
    stress = _duration_stress(
        finite_or_none(metrics.get("real_yield_change_63d")),
        move,
        tlt_1m_pct if tlt_1m_pct is not None else metrics.get("tlt_1m_pct"),
    )
    if conflict:
        state = "BASE_MIXED"
    elif comovement in {"FULLY_IMPAIRED", "INFLATION_IMPAIRED"}:
        state = "DEFENSE_IMPAIRED"
    elif comovement == "REAL_RATE_IMPAIRED" or stress in {"CAUTION", "SEVERE"}:
        state = "DURATION_STRESS"
    elif comovement == "DEFENSIVE_CONFIRMED" and stress == "NORMAL":
        state = "DEFENSE_AVAILABLE"
    else:
        state = "BASE_MIXED"

    labels = {
        "DEFENSE_AVAILABLE": "채권 방어 가능",
        "BASE_MIXED": "혼합·전환 관찰",
        "DURATION_STRESS": "실질금리·듀레이션 압박",
        "DEFENSE_IMPAIRED": "채권 방어 무력화",
    }
    return {
        "schema_version": "bond_defense_regime.v1",
        "policy_version": policy["policy_version"],
        "authority": policy["authority"],
        "orders_enabled": False,
        "state": state,
        "label": labels[state],
        "comovement_state": comovement,
        "duration_stress": stress,
        "structural_nowcast_conflict": conflict,
        "metrics": dict(metrics),
        "research_targets": dict(policy["research_targets"][state]),
        "explanation": (
            "주식-채권 동행성은 헤지 역할, 실질금리·MOVE는 채권 자체 가격 위험을 "
            "나타냅니다. 이 결과는 연구용이며 실제 밴드나 주문을 변경하지 않습니다."
        ),
    }


def _blocked(reason: str) -> dict[str, Any]:
    policy = BOND_COMOVEMENT_POLICY
    return {
        "schema_version": "bond_defense_regime.v1",
        "policy_version": policy["policy_version"],
        "authority": policy["authority"],
        "orders_enabled": False,
        "state": "BLOCKED_DATA",
        "label": "채권 역할 판정 보류",
        "reason": reason,
        "research_targets": {},
    }


def compute_bond_comovement_metrics(
    stock_prices: pd.Series,
    nominal_yields: pd.Series,
    real_yields: pd.Series,
    inflation_expectations: pd.Series,
    *,
    as_of: str | date | pd.Timestamp | None = None,
) -> dict[str, Any]:
    """수집기가 저장할 정량 지표와 관측일을 계산한다."""
    p = BOND_COMOVEMENT_POLICY
    stock = _series(stock_prices, "stock")
    nominal = _series(nominal_yields, "nominal")
    real_direct = _series(real_yields, "real")
    inflation = _series(inflation_expectations, "inflation")
    if min(map(len, (stock, nominal, real_direct, inflation))) < p["minimum_window_observations"] + 1:
        raise ValueError("채권 동행성 계산에 필요한 공통 이력이 부족합니다")

    nom_roll = rolling_bond_stock_beta(stock, nominal)
    inf_roll = rolling_bond_stock_beta(stock, inflation)
    real_roll = rolling_bond_stock_beta(stock, real_direct)
    if min(map(len, (nom_roll, inf_roll, real_roll))) < 1:
        raise ValueError("90관측 rolling beta를 계산할 수 없습니다")
    common_asof = min(nom_roll.index.max(), inf_roll.index.max(), real_roll.index.max())
    cutoff = pd.Timestamp(as_of).normalize() if as_of is not None else common_asof
    cutoff = min(cutoff, common_asof)
    nom_now = float(nom_roll.loc[:cutoff, "beta"].iloc[-1])
    inf_now = float(inf_roll.loc[:cutoff, "beta"].iloc[-1])
    direct_now = float(real_roll.loc[:cutoff, "beta"].iloc[-1])
    # 공식 그림의 실질 구성요소 정의: 명목 beta - 기대인플레 beta.
    real_now = nom_now - inf_now
    nom_struct = structural_beta(nom_roll, as_of=cutoff)
    inf_struct = structural_beta(inf_roll, as_of=cutoff)
    direct_struct = structural_beta(real_roll, as_of=cutoff)
    if nom_struct["value"] is None or inf_struct["value"] is None:
        raise ValueError("완료 분기 구조 beta가 최소 분기 수에 미달합니다")
    real_struct = float(nom_struct["value"] - inf_struct["value"])
    real_series = real_direct.loc[:cutoff]
    real_change = (
        float(real_series.iloc[-1] - real_series.iloc[-64])
        if len(real_series) >= 64 else None
    )
    common_dates = stock.index.intersection(nominal.index).intersection(
        real_direct.index).intersection(inflation.index)
    return {
        "ready": 1.0,
        "as_of": cutoff.date().isoformat(),
        "nominal_now": nom_now,
        "inflation_now": inf_now,
        "real_now": real_now,
        "real_direct_now": direct_now,
        "nominal_structural": float(nom_struct["value"]),
        "inflation_structural": float(inf_struct["value"]),
        "real_structural": real_struct,
        "real_direct_structural": finite_or_none(direct_struct["value"]),
        "real_yield_change_63d": real_change,
        "common_observations": float(len(common_dates)),
        "completed_quarters": float(min(
            nom_struct["quarter_count"], inf_struct["quarter_count"])),
        "reconciliation_gap": direct_now - real_now,
    }


def metrics_to_indicator_rows(collection_date: str, metrics: Mapping[str, Any]) -> list[tuple[str, str, float]]:
    rows = []
    for field, keyword in METRIC_KEYS.items():
        value = finite_or_none(metrics.get(field))
        if value is not None:
            rows.append((collection_date, keyword, float(value)))
    return rows


def load_current_bond_defense_overlay() -> dict[str, Any]:
    """최신 DB 지표만 읽어 화면·DecisionPacket 공통 연구 판정을 만든다."""
    from database import get_connection, kst_today

    today_iso = kst_today().isoformat()
    con = get_connection()
    try:
        row = con.execute(
            "SELECT MAX(date) FROM market_indicators WHERE keyword=? AND date<=?",
            (METRIC_KEYS["ready"], today_iso),
        ).fetchone()
        metric_date = row[0] if row else None
        if not metric_date:
            return _blocked("채권 동행성 수집 이력이 없습니다. 전체 수집을 실행하세요.")
        values = dict(con.execute(
            "SELECT keyword,value FROM market_indicators WHERE date=? AND keyword IN ("
            + ",".join("?" for _ in METRIC_KEYS) + ")",
            (metric_date, *METRIC_KEYS.values()),
        ).fetchall())
        meta_row = con.execute(
            "SELECT observation_date FROM indicator_meta WHERE date=? AND keyword=?",
            (metric_date, METRIC_KEYS["ready"]),
        ).fetchone()
        metrics = {
            field: finite_or_none(values.get(keyword))
            for field, keyword in METRIC_KEYS.items()
        }
        move_row = con.execute(
            "SELECT value FROM market_indicators WHERE keyword='MOVE' AND value IS NOT NULL "
            "AND date<=? ORDER BY date DESC LIMIT 1",
            (today_iso,),
        ).fetchone()
        tlt_row = con.execute(
            "SELECT ret_1m FROM portfolio_etf WHERE ticker='TLT' AND ret_1m IS NOT NULL "
            "AND date<=? AND (price_asof IS NULL OR price_asof<=?) "
            "ORDER BY date DESC LIMIT 1",
            (today_iso, today_iso),
        ).fetchone()
    finally:
        con.close()
    result = classify_bond_regime(
        metrics,
        move=move_row[0] if move_row else None,
        tlt_1m_pct=(
            metrics.get("tlt_1m_pct")
            if metrics.get("tlt_1m_pct") is not None
            else tlt_row[0] if tlt_row else None
        ),
    )
    result["as_of_date"] = str(meta_row[0] if meta_row and meta_row[0] else metric_date)
    result["collected_on"] = str(metric_date)
    result["move"] = finite_or_none(move_row[0]) if move_row else None
    result["tlt_1m_pct"] = (
        finite_or_none(metrics.get("tlt_1m_pct"))
        if metrics.get("tlt_1m_pct") is not None
        else finite_or_none(tlt_row[0]) if tlt_row else None
    )
    return result
