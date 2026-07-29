# ══════════════════════════════════════════════════════════════════════
# tests/test_market_staleness.py — 시장 지표 소스 종가일 stale 점검 (순수 함수)
#
# yfinance 가 갱신 안 된 과거 종가를 반복 반환(예: ^MOVE 고정)하는 것을 소스
# 인덱스 날짜로 직접 적발 — DB 날짜는 today 로 신선해 보이나 값이 동결되는 케이스.
# ══════════════════════════════════════════════════════════════════════

from datetime import date

import pandas as pd

from collectors.yahoo import (
    _business_days_lag,
    _latest_price_daily,
    MARKET_STALE_BDAYS,
)


def test_normal_us_kst_lag_not_flagged():
    # US 종가 → KST 1영업일 지연은 정상(경고 안 함)
    assert _business_days_lag(date(2026, 6, 24), date(2026, 6, 25)) == 1
    assert _business_days_lag(date(2026, 6, 24), date(2026, 6, 25)) <= MARKET_STALE_BDAYS


def test_same_or_future_asof_is_zero():
    assert _business_days_lag(date(2026, 6, 25), date(2026, 6, 25)) == 0
    assert _business_days_lag(date(2026, 6, 26), date(2026, 6, 25)) == 0


def test_weekend_skipped():
    # 금(6/19) ~ 다음 금(6/26) = 영업일 5
    assert _business_days_lag(date(2026, 6, 19), date(2026, 6, 26)) == 5


def test_frozen_source_flagged():
    # MOVE 동결: 소스 종가일 6/18 고정, 수집 6/25(목) → 임계 초과 경고
    assert _business_days_lag(date(2026, 6, 18), date(2026, 6, 25)) > MARKET_STALE_BDAYS


def test_threshold_boundary_not_flagged():
    # 정확히 3영업일(화 6/22 ~ 금 6/25)은 경고 안 함(> 만 경고)
    assert _business_days_lag(date(2026, 6, 22), date(2026, 6, 25)) == MARKET_STALE_BDAYS


def test_single_fresh_close_keeps_price_without_daily_return():
    closes = pd.Series(
        [76.09380340576172],
        index=pd.to_datetime(["2026-07-28"]),
    )
    price, daily = _latest_price_daily(closes)
    assert price == 76.0938
    assert daily is None


def test_two_closes_compute_daily_return():
    closes = pd.Series(
        [75.0, 76.5],
        index=pd.to_datetime(["2026-07-27", "2026-07-28"]),
    )
    price, daily = _latest_price_daily(closes)
    assert price == 76.5
    assert daily == 0.02
