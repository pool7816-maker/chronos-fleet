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

from datetime import date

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
    if period == "올해":
        if frame.empty:
            return frame
        end = pd.Timestamp(frame.index.max())
        return frame.loc[pd.Timestamp(year=end.year, month=1, day=1):]
    if period not in PERIOD_WINDOWS:
        raise ValueError(f"unknown performance period: {period}")
    days = PERIOD_WINDOWS[period]
    return frame.tail(days) if days is not None else frame


def long_period_start(label: str, coverage_start: date, coverage_end: date) -> date:
    """거래원장 빠른 기간 선택을 실제 가용 범위 안의 시작일로 변환한다."""
    end = pd.Timestamp(coverage_end)
    candidates = {
        "전략 시작": pd.Timestamp("2025-11-01"),
        "올해": pd.Timestamp(year=end.year, month=1, day=1),
        "3개월": end - pd.DateOffset(months=3),
        "6개월": end - pd.DateOffset(months=6),
        "1년": end - pd.DateOffset(years=1),
        "전체 원장": pd.Timestamp(coverage_start),
    }
    if label not in candidates:
        raise ValueError(f"unknown long performance period: {label}")
    return max(pd.Timestamp(coverage_start), candidates[label]).date()


def load_fleet_returns(
    scope: str = "all",
    normalize: bool = True,
    con=None,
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

    own = con is None
    if own:
        con = get_connection()
    try:
        rows = con.execute(
            f"SELECT date, weight_pct, daily_ret_pct FROM portfolio_daily_state "
            f"WHERE {where} ORDER BY date ASC"
        ).fetchall()
    except Exception:
        if not own:
            raise
        return pd.Series(dtype=float, name="fleet")
    finally:
        if own:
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


def load_benchmark_returns(ticker: str, *, con=None) -> pd.Series:
    """portfolio_etf 종가 → 벤치마크 일별 수익률 (decimal).

    Args:
        ticker : "SPY" | "QQQ" 등 portfolio_etf 에 가격이 있는 티커.

    Returns:
        pd.Series (index=DatetimeIndex, name=ticker). 데이터 부족 시 빈 Series.
    """
    own = con is None
    if own:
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
        if own:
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


def load_trade_ledger() -> pd.DataFrame:
    """장기 성과 재구성용 거래원장. 자동 현금 leg도 보존하되 계산에서는 제외한다."""
    con = get_connection()
    try:
        return pd.read_sql_query(
            """
            SELECT rowid AS trade_id,date,ticker,action,quantity,price,
                   amount_krw,memo,leg_type
            FROM trades
            ORDER BY date ASC,rowid ASC
            """,
            con,
        )
    except Exception:
        return pd.DataFrame()
    finally:
        con.close()


def trade_ledger_coverage(trades: pd.DataFrame | None = None) -> dict:
    """거래원장과 사람에게 보여줄 거래의 실제 범위를 요약한다."""
    frame = trades if trades is not None else load_trade_ledger()
    if frame is None or frame.empty:
        return {
            "rows": 0, "visible_rows": 0, "start": None, "end": None,
        }
    dates = pd.to_datetime(frame["date"], errors="coerce").dropna()
    leg = frame.get("leg_type", pd.Series(index=frame.index, dtype=object))
    visible = leg.fillna("").ne("AUTO_CASH")
    return {
        "rows": int(len(frame)),
        "visible_rows": int(visible.sum()),
        "start": dates.min().date() if not dates.empty else None,
        "end": dates.max().date() if not dates.empty else None,
    }


def _asset_events(trades: pd.DataFrame) -> pd.DataFrame:
    if trades is None or trades.empty:
        return pd.DataFrame(columns=["date", "ticker", "action", "quantity"])
    events = trades.copy()
    events["date"] = pd.to_datetime(events["date"], errors="coerce").dt.normalize()
    events["ticker"] = events["ticker"].astype(str).str.upper()
    events["action"] = events["action"].astype(str).str.upper()
    events["quantity"] = pd.to_numeric(events["quantity"], errors="coerce")
    return events[
        events["date"].notna()
        & events["ticker"].ne("CASH")
        & events["action"].isin(["BUY", "SELL"])
        & events["quantity"].gt(0)
    ].sort_values(["date", "trade_id"] if "trade_id" in events else ["date"])


def initial_holdings(trades: pd.DataFrame, start_date: date | str) -> dict[str, float]:
    """성과 시작일 직전까지의 거래를 재생해 시작 보유량을 만든다."""
    start = pd.Timestamp(start_date).normalize()
    holdings: dict[str, float] = {}
    for row in _asset_events(trades).itertuples(index=False):
        if row.date >= start:
            break
        ticker = str(row.ticker)
        quantity = float(row.quantity)
        if row.action == "BUY":
            holdings[ticker] = holdings.get(ticker, 0.0) + quantity
        else:
            holdings[ticker] = max(0.0, holdings.get(ticker, 0.0) - quantity)
    return {ticker: qty for ticker, qty in holdings.items() if qty > 1e-12}


def required_price_tickers(trades: pd.DataFrame, start_date: date | str) -> list[str]:
    """시작 보유와 이후 거래에 실제 필요한 가격 티커만 반환한다."""
    start = pd.Timestamp(start_date).normalize()
    needed = set(initial_holdings(trades, start))
    later = _asset_events(trades)
    needed.update(later.loc[later["date"] >= start, "ticker"].tolist())
    return sorted(needed)


def calculate_trade_twr(
    trades: pd.DataFrame,
    prices: pd.DataFrame,
    start_date: date | str,
) -> dict:
    """거래원장을 재생한 투자자산 시간가중수익률 곡선.

    입출금은 보유량 변경일의 수익률에서 제거하며 미배치 현금·세금·수수료는
    포함하지 않는다. 휴일/한국 기준일 거래는 다음 미국 거래일에 매핑하고,
    상장 전 가격을 뒤에서 채우는 bfill은 사용하지 않는다.
    """
    start = pd.Timestamp(start_date).normalize()
    events = _asset_events(trades)
    holdings = initial_holdings(trades, start)
    needed = set(required_price_tickers(trades, start))
    if prices is None or prices.empty:
        return {"available": False, "reason": "price_data_empty", "curve": pd.Series(dtype=float)}

    frame = prices.copy()
    frame.index = pd.to_datetime(frame.index).tz_localize(None).normalize()
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    frame.columns = [str(col).upper() for col in frame.columns]
    for col in frame.columns:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame.loc[frame.index >= start].ffill()
    missing = sorted(ticker for ticker in needed if ticker not in frame or frame[ticker].dropna().empty)
    if frame.empty or missing:
        return {
            "available": False,
            "reason": "missing_prices" if missing else "price_data_empty",
            "missing_tickers": missing,
            "curve": pd.Series(dtype=float),
        }

    market_dates = frame.index
    mapped: dict[pd.Timestamp, list] = {}
    skipped_after_range = 0
    for row in events.loc[events["date"] >= start].itertuples(index=False):
        pos = market_dates.searchsorted(row.date, side="left")
        if pos >= len(market_dates):
            skipped_after_range += 1
            continue
        mapped.setdefault(market_dates[pos], []).append(row)

    nav = 100.0
    curve: dict[pd.Timestamp, float] = {}
    usable_return_days = 0
    incomplete_price_days = 0
    for idx, dt in enumerate(market_dates):
        if idx > 0 and holdings:
            prev = frame.iloc[idx - 1]
            current = frame.iloc[idx]
            active = [ticker for ticker, qty in holdings.items() if qty > 1e-12]
            complete = all(
                ticker in frame
                and pd.notna(prev.get(ticker)) and float(prev[ticker]) > 0
                and pd.notna(current.get(ticker)) and float(current[ticker]) > 0
                for ticker in active
            )
            if complete:
                previous_value = sum(holdings[t] * float(prev[t]) for t in active)
                current_value = sum(holdings[t] * float(current[t]) for t in active)
                if previous_value > 0:
                    nav *= current_value / previous_value
                    usable_return_days += 1
            else:
                incomplete_price_days += 1

        for row in mapped.get(dt, []):
            ticker = str(row.ticker)
            quantity = float(row.quantity)
            if row.action == "BUY":
                holdings[ticker] = holdings.get(ticker, 0.0) + quantity
            else:
                holdings[ticker] = max(0.0, holdings.get(ticker, 0.0) - quantity)
        if holdings:
            curve[dt] = nav

    series = pd.Series(curve, dtype=float, name="fleet")
    return {
        "available": len(series) >= 2,
        "reason": None if len(series) >= 2 else "insufficient_curve",
        "curve": series,
        "missing_tickers": [],
        "usable_return_days": usable_return_days,
        "incomplete_price_days": incomplete_price_days,
        "mapped_trade_count": sum(len(rows) for rows in mapped.values()),
        "skipped_after_range": skipped_after_range,
    }


def weighted_benchmark_curve(
    prices: pd.DataFrame,
    benchmark: dict,
    start_date: date | str,
) -> pd.Series:
    """벤치마크 구성종목을 시작일 100으로 정규화한 고정비중 비교선."""
    if prices is None or prices.empty:
        return pd.Series(dtype=float)
    start = pd.Timestamp(start_date).normalize()
    frame = prices.copy()
    frame.index = pd.to_datetime(frame.index).tz_localize(None).normalize()
    frame.columns = [str(col).upper() for col in frame.columns]
    weights = {
        str(ticker).upper(): float(weight)
        for ticker, weight in (benchmark.get("tickers") or {}).items()
        if float(weight) > 0
    }
    cols = [ticker for ticker in weights if ticker in frame and not frame[ticker].dropna().empty]
    if not cols:
        return pd.Series(dtype=float)
    data = frame.loc[frame.index >= start, cols].apply(pd.to_numeric, errors="coerce").ffill().dropna()
    if data.empty:
        return pd.Series(dtype=float)
    total = sum(weights[ticker] for ticker in cols)
    normalized = data.divide(data.iloc[0])
    curve = sum(normalized[ticker] * (weights[ticker] / total) for ticker in cols) * 100.0
    curve.name = str(benchmark.get("name") or "benchmark")
    return curve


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
