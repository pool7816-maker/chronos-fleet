# ══════════════════════════════════════════════════════════════════════
# analyzers/performance.py — Phase 15 함대 성과 리포트 데이터 계층
#
# portfolio_daily_state(일별 자산별 행)를 **포트폴리오 전체 일별 수익률**
# 시계열로 합성한다. QuantStats / 누적곡선 리포트의 입력원.
#
# 설계 원칙 (docs/PHASE15_PERF_REPORT_PLAN.md):
#   ① 티커 비의존 — 개별 종목이 아닌 Σ(weight×ret) 합성.
#      종목교체(QLD→SPXL)·위성 변경(NVDA→AMD) 되어도 코드 무수정.
#   ② scope(all/core/satellite) 는 is_satellite 플래그로 분리.
#   ③ 비거래일(전 자산 ret 결측/0) 제거.
#   ④ 가중치 합 ≠ 100 일 때 정규화 옵션 (현금·미배치분 대응).
#
# DB 읽기 전용 (쓰기 0). 외부 API 무관 → pytest 가능.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import pandas as pd

from database import get_connection


PERIOD_WINDOWS = {
    "전체": None,
    "1년": 252,
    "6개월": 126,
    "3개월": 63,
}


def available_periods(n_days: int) -> list[str]:
    """선택했을 때 실제로 전체와 달라지는 기간만 반환한다."""
    return [
        label for label, need in PERIOD_WINDOWS.items()
        if need is None or int(n_days) > need
    ]


def slice_period(frame: pd.DataFrame, period: str) -> pd.DataFrame:
    """거래일 기준 기간 창을 적용한다. 알 수 없는 기간은 명시적으로 거부한다."""
    if period not in PERIOD_WINDOWS:
        raise ValueError(f"unknown performance period: {period}")
    days = PERIOD_WINDOWS[period]
    return frame.tail(days) if days is not None else frame


def load_fleet_returns(
    scope: str = "all",
    normalize: bool = True,
) -> pd.Series:
    """포트폴리오 전체 일별 수익률 시계열 (decimal, 예: 0.012 = +1.2%).

    Args:
        scope     : "all" | "core"(is_satellite=0) | "satellite"(is_satellite=1)
        normalize : True면 그날 가중치 합으로 나눠 정규화 (Σweight≠100 대응).
                    False면 weight_pct 원본(현금 미배치분은 수익 0으로 희석).

    Returns:
        pd.Series (index=DatetimeIndex, name='fleet') — 비거래일 제거됨.
        데이터 없으면 빈 Series.
    """
    where = "daily_ret_pct IS NOT NULL AND weight_pct IS NOT NULL"
    if scope == "core":
        where += " AND is_satellite=0"
    elif scope == "satellite":
        where += " AND is_satellite=1"

    con = get_connection()
    try:
        rows = con.execute(
            f"SELECT date, weight_pct, daily_ret_pct FROM portfolio_daily_state "
            f"WHERE {where} ORDER BY date ASC"
        ).fetchall()
    except Exception:
        return pd.Series(dtype=float, name="fleet")
    finally:
        con.close()

    if not rows:
        return pd.Series(dtype=float, name="fleet")

    df = pd.DataFrame(rows, columns=["date", "weight_pct", "daily_ret_pct"])
    # weight×ret 가중합 (ret/weight 둘 다 % 단위 → ret만 decimal 변환)
    df["contrib"] = df["weight_pct"] * (df["daily_ret_pct"] / 100.0)

    grouped = df.groupby("date")
    weighted = grouped["contrib"].sum()        # Σ(weight × ret_decimal)
    weight_sum = grouped["weight_pct"].sum()    # Σ weight (정규화 분모)

    if normalize:
        # 0 division 방지: weight_sum==0 인 날은 0
        daily = weighted.divide(weight_sum.where(weight_sum != 0)).fillna(0.0)
    else:
        daily = weighted / 100.0   # weight_pct 가 % 라 추가 /100

    # 비거래일 제거: 전 자산 수익이 정확히 0 인 날(주말·휴장)
    # — 비거래일은 daily_ret_pct=0 으로 적재되므로 합도 0.
    daily = daily[daily != 0.0]

    daily.index = pd.to_datetime(daily.index)
    daily.name = "fleet"
    return daily.sort_index()


def load_benchmark_returns(ticker: str) -> pd.Series:
    """portfolio_etf 종가 → 벤치마크 일별 수익률 (decimal).

    Args:
        ticker : "SPY" | "QQQ" 등 portfolio_etf 에 가격이 있는 티커.

    Returns:
        pd.Series (index=DatetimeIndex, name=ticker). 데이터 부족 시 빈 Series.
    """
    con = get_connection()
    try:
        rows = con.execute(
            "SELECT date, price FROM portfolio_etf "
            "WHERE ticker=? AND price IS NOT NULL ORDER BY date ASC",
            (ticker,),
        ).fetchall()
    except Exception:
        return pd.Series(dtype=float, name=ticker)
    finally:
        con.close()

    if len(rows) < 2:
        return pd.Series(dtype=float, name=ticker)

    s = pd.Series(
        [r[1] for r in rows],
        index=pd.to_datetime([r[0] for r in rows]),
        name=ticker,
    ).sort_index()
    ret = s.pct_change().dropna()
    ret.name = ticker
    return ret


def align(fleet: pd.Series, *benchmarks: pd.Series) -> pd.DataFrame:
    """함대 + 벤치마크 수익률을 날짜 교집합으로 정렬한 DataFrame.

    함대 거래일 기준(left)으로 벤치마크를 맞춘다. 결측은 제거.
    """
    if fleet.empty:
        return pd.DataFrame()
    df = fleet.to_frame()
    for b in benchmarks:
        if b is not None and not b.empty:
            df = df.join(b, how="left")
    return df.dropna()


def cumulative(returns: pd.Series | pd.DataFrame, base: float = 100.0):
    """수익률 시계열 → 누적 성장 곡선 (시작 base). 곡선 비교용 (길이 무관)."""
    return base * (1.0 + returns).cumprod()


def enough(n_days: int, need: int) -> tuple[bool, str]:
    """데이터 길이 게이팅. (충족여부, 경고문)."""
    if n_days >= need:
        return True, ""
    return False, f"⚠️ {n_days}일 — 신뢰구간 부족 (목표 {need}일)"


# 지표별 최소 거래일 권장치 (docs/PHASE15 기준)
MIN_DAYS = {
    "curve": 2,        # 누적곡선·비교: 즉시
    "mdd": 21,         # MDD: ~1개월
    "volatility": 63,  # 롤링 변동성: ~3개월
    "sharpe": 126,     # Sharpe/Sortino/Calmar: ~6개월
    "regression": 252, # 알파/베타 회귀: ~1년
}
