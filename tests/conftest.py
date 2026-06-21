# ══════════════════════════════════════════════════════════════════════
# tests/conftest.py — Phase 14-④ 테스트 공통 픽스처
#
# temp_db: 임시 SQLite 를 만들고 database.DB_PATH / regime.DB_PATH 를
#          그쪽으로 돌린 뒤 init 한다. 실제 G드라이브 DB 는 절대 건드리지 않음.
#          (regime.py 는 import 시점에 DB_PATH 를 자체 전역으로 복사하므로
#           두 모듈 모두 패치해야 한다.)
# ══════════════════════════════════════════════════════════════════════

import os
import sys
import sqlite3
from datetime import date, timedelta

import pytest

# 레포 루트를 import 경로에 보장
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 실제 오늘 기준 (_calc_mdd_52w 의 date('now','-365 days') 필터와 정렬 보장)
_BASE = date.today()


def _dates_desc(n: int) -> list[str]:
    """최신 영업일(주말 제외)부터 과거로 n개 날짜 (newest first).

    v2026.06.12: _count_settled_days 등이 주말 행을 제외하므로
    영업일만 시딩해야 '3일 안착' 시드가 요일과 무관하게 결정적이다.
    """
    out: list[str] = []
    d = _BASE
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return out


class DBHelper:
    """temp_db 시딩 헬퍼."""

    def __init__(self, path: str):
        self.path = path

    def conn(self):
        return sqlite3.connect(self.path)

    # ── market_indicators ───────────────────────────────
    def add_indicator(self, keyword: str, value, date_str: str | None = None):
        date_str = date_str or _BASE.isoformat()
        with self.conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO market_indicators(date,keyword,value) "
                "VALUES(?,?,?)", (date_str, keyword, value),
            )

    def add_series(self, keyword: str, values_newest_first: list):
        """values[0] 이 최신. _count_settled_days / _get 용."""
        ds = _dates_desc(len(values_newest_first))
        with self.conn() as c:
            for d, v in zip(ds, values_newest_first):
                c.execute(
                    "INSERT OR REPLACE INTO market_indicators(date,keyword,value) "
                    "VALUES(?,?,?)", (d, keyword, v),
                )

    # ── portfolio_etf ───────────────────────────────────
    def add_etf_prices(self, ticker: str, prices_chrono: list):
        """prices[0]=가장 과거 … prices[-1]=현재. _calc_mdd_52w 용."""
        n = len(prices_chrono)
        with self.conn() as c:
            for i, p in enumerate(prices_chrono):
                d = (_BASE - timedelta(days=(n - 1 - i))).isoformat()
                c.execute(
                    "INSERT OR REPLACE INTO portfolio_etf(date,ticker,price) "
                    "VALUES(?,?,?)", (d, ticker, p),
                )

    def set_qqq_mdd(self, mdd_pct: float = 0.0):
        """portfolio_etf 에 오늘자 QQQ mdd_52w(% 단위) 적재.
        _calc_qqq_mdd 의 yfinance 실호출 폴백을 차단 (hermetic 보장)."""
        with self.conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO portfolio_etf(date,ticker,price,mdd_52w) "
                "VALUES(?,?,?,?)", (_BASE.isoformat(), "QQQ", 100.0, mdd_pct),
            )

    def add_etf_ret1m(self, mapping: dict, date_str: str | None = None):
        """{ticker: ret_1m} 를 한 날짜에 적재. _compute_accumulation_split 용."""
        date_str = date_str or _BASE.isoformat()
        with self.conn() as c:
            for t, r in mapping.items():
                c.execute(
                    "INSERT OR REPLACE INTO portfolio_etf(date,ticker,ret_1m,price) "
                    "VALUES(?,?,?,?)", (date_str, t, r, 100.0),
                )

    # ── hysteresis_state ────────────────────────────────
    def set_hysteresis(self, indicator: str, state: str = "ACTIVE",
                        triggered_days_ago: int = 0):
        """§4-3 등 상태형 룰 시딩. 격발일(triggered_at) + 오늘자 상태 행."""
        d_trig = (_BASE - timedelta(days=triggered_days_ago)).isoformat()
        with self.conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO hysteresis_state"
                "(date,indicator,state,triggered_at) VALUES(?,?,?,?)",
                (d_trig, indicator, state, d_trig),
            )
            if triggered_days_ago > 0:
                # 오늘자 최신 행 (triggered_at NULL — 전환일에만 기록되는 실제 동작 재현)
                c.execute(
                    "INSERT OR REPLACE INTO hysteresis_state"
                    "(date,indicator,state,triggered_at) VALUES(?,?,?,NULL)",
                    (_BASE.isoformat(), indicator, state),
                )

    # ── portfolio_holdings ──────────────────────────────
    def set_holdings(self, mapping: dict, date_str: str | None = None):
        date_str = date_str or _BASE.isoformat()
        with self.conn() as c:
            for t, w in mapping.items():
                c.execute(
                    "INSERT OR REPLACE INTO portfolio_holdings(date,ticker,weight_pct) "
                    "VALUES(?,?,?)", (date_str, t, w),
                )

    # ── portfolio_daily_state ───────────────────────────
    def add_daily_state(self, date_str: str, rows: list[dict]):
        """일별 함대 상태 시딩. rows: [{ticker, weight_pct, daily_ret_pct,
        is_satellite, market_value_usd}, ...]. performance.py 테스트용."""
        with self.conn() as c:
            for r in rows:
                c.execute(
                    "INSERT OR REPLACE INTO portfolio_daily_state"
                    "(date,ticker,weight_pct,daily_ret_pct,is_satellite,market_value_usd)"
                    " VALUES(?,?,?,?,?,?)",
                    (date_str, r["ticker"], r.get("weight_pct"),
                     r.get("daily_ret_pct"), r.get("is_satellite", 0),
                     r.get("market_value_usd")),
                )

    def count(self, table: str) -> int:
        with self.conn() as c:
            return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """격리된 임시 DB. 실제 DB 보호."""
    db_file = str(tmp_path / "chronos_test.db")

    import database
    monkeypatch.setattr(database, "DB_PATH", db_file)
    # regime 은 import 시점 DB_PATH 를 캐시 → 함께 패치
    from analyzers import regime
    monkeypatch.setattr(regime, "DB_PATH", db_file)

    database.init_db()          # init_db 내부에서 init_new_tables + 마이그까지 수행
    database.init_new_tables()  # 멱등 (이중 안전)

    return DBHelper(db_file)


def snap_rows(holdings: dict, price: float = 100.0):
    """{ticker: weight_pct} → (daily_rows, holding_rows). S2 정합 행(current_price>0)."""
    daily = [{"ticker": t, "weight_pct": w, "current_price": price,
              "market_value_usd": round(w * 10.0, 2), "shares": 1.0,
              "target_weight_pct": w, "is_satellite": 0}
             for t, w in holdings.items()]
    hold = [{"ticker": t, "weight_pct": w} for t, w in holdings.items()]
    return daily, hold
