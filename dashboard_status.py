"""대시보드가 사용하는 읽기 전용 데이터 최신성 조회."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import sqlite3

from database import get_connection, kst_today


@dataclass(frozen=True)
class DashboardDataStatus:
    market_date: str | None
    period_snapshot_date: str | None
    portfolio_snapshot_date: str | None

    def expected_business_date(self, as_of: date | None = None) -> date:
        expected = as_of or kst_today()
        while expected.weekday() >= 5:
            expected -= timedelta(days=1)
        return expected

    def market_business_lag(self, as_of: date | None = None) -> int | None:
        """최신 시장 행이 기대 영업일보다 몇 영업일 뒤처졌는지 반환한다."""
        if not self.market_date:
            return None
        try:
            latest = date.fromisoformat(self.market_date)
        except ValueError:
            return None
        expected = self.expected_business_date(as_of)
        if latest >= expected:
            return 0
        lag = 0
        cursor = latest + timedelta(days=1)
        while cursor <= expected:
            if cursor.weekday() < 5:
                lag += 1
            cursor += timedelta(days=1)
        return lag

    def is_market_stale(self, as_of: date | None = None) -> bool:
        lag = self.market_business_lag(as_of)
        return lag is None or lag > 0


def read_dashboard_data_status(
    con: sqlite3.Connection | None = None,
) -> DashboardDataStatus:
    """SELECT 한 문장만으로 최신 수집·스냅샷 날짜를 조회한다."""
    own_connection = con is None
    con = con or get_connection()
    try:
        row = con.execute("""
            SELECT
                (SELECT MAX(date) FROM market_indicators
                 WHERE keyword='VIX' AND date<=?),
                (SELECT MAX(date) FROM period_snapshot WHERE date<=?),
                (SELECT MAX(date) FROM portfolio_daily_state WHERE date<=?)
        """, (kst_today().isoformat(),) * 3).fetchone()
        return DashboardDataStatus(
            market_date=row[0] if row else None,
            period_snapshot_date=row[1] if row else None,
            portfolio_snapshot_date=row[2] if row else None,
        )
    finally:
        if own_connection:
            con.close()
