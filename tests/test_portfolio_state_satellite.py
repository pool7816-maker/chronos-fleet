# ══════════════════════════════════════════════════════════════════════
# tests/test_portfolio_state_satellite.py — Phase 15 (가)
# 위성 종목 가격이 portfolio_etf 에 저장되어 익일 daily_ret 계산이
# 가능한지 검증. yfinance 는 monkeypatch (외부 API 무관, 티커 비의존).
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta
from analyzers import portfolio_state as ps


def _seed_trade(db, date_str, ticker, qty, price, action="BUY"):
    with db.conn() as c:
        c.execute(
            "INSERT INTO trades(date, action, ticker, quantity, price) "
            "VALUES(?,?,?,?,?)", (date_str, action, ticker, qty, price),
        )


def test_satellite_price_saved_to_portfolio_etf(temp_db, monkeypatch):
    """위성(config 미존재 티커) 현재가가 portfolio_etf 에 저장돼야 한다."""
    import database
    monkeypatch.setattr(ps, "get_connection", database.get_connection)
    # 위성 AMD (config 코어 아님) 가짜 가격 주입
    monkeypatch.setattr(ps, "_get_yfinance_price", lambda t: (200.0, "2026-05-08"))

    _seed_trade(db=temp_db, date_str="2026-05-08", ticker="AMD", qty=10, price=180.0)

    ps.auto_snapshot_portfolio_state(target_date="2026-05-08", verbose=False)

    with temp_db.conn() as c:
        row = c.execute(
            "SELECT price FROM portfolio_etf WHERE ticker='AMD' AND date='2026-05-08'"
        ).fetchone()
    assert row is not None, "위성 AMD 가격이 portfolio_etf 에 저장되지 않음"
    assert abs(row[0] - 200.0) < 1e-6


def test_satellite_nan_price_skipped(temp_db, monkeypatch):
    """v2026.06.16: yfinance nan 위성 가격 → None 처리되어 portfolio_etf 에
    nan 저장 안 됨 (GOOGL/ISRG/NVDA 가 nan 으로 들어가던 회귀)."""
    import database
    monkeypatch.setattr(ps, "get_connection", database.get_connection)
    # nan 반환 위성
    monkeypatch.setattr(ps, "_get_yfinance_price", lambda t: (None, None))  # nan→None 후 동작
    _seed_trade(db=temp_db, date_str="2026-05-08", ticker="NVDA", qty=10, price=200.0)
    ps.auto_snapshot_portfolio_state(target_date="2026-05-08", verbose=False)
    with temp_db.conn() as c:
        row = c.execute(
            "SELECT price FROM portfolio_etf WHERE ticker='NVDA' AND date='2026-05-08'"
        ).fetchone()
    # nan/None 가격은 저장 안 됨 (skip)
    assert row is None


def test_auto_snapshot_persists_holdings(temp_db, monkeypatch):
    """v2026.06.13: auto_snapshot 이 portfolio_holdings 도 저장 — regime 의
    holdings 입력이 UI(04_trades) 비의존으로 매일 자동 갱신되어야 한다."""
    import database
    monkeypatch.setattr(ps, "get_connection", database.get_connection)
    # 코어 QLD + 가격 (portfolio_etf 에 오늘자 가격 시딩)
    _seed_trade(db=temp_db, date_str="2026-05-08", ticker="QLD", qty=100, price=90.0)
    with temp_db.conn() as c:
        c.execute("INSERT OR REPLACE INTO portfolio_etf(date,ticker,price) "
                  "VALUES('2026-05-08','QLD',90.0)")

    ps.auto_snapshot_portfolio_state(target_date="2026-05-08", verbose=False)

    with temp_db.conn() as c:
        row = c.execute(
            "SELECT weight_pct, memo FROM portfolio_holdings "
            "WHERE ticker='QLD' AND date='2026-05-08'").fetchone()
    assert row is not None, "portfolio_holdings 가 자동 저장되지 않음 (regime holdings stale 회귀)"
    assert abs(row[0] - 100.0) < 1e-6        # 단일 보유 → 100%
    assert "auto" in (row[1] or "")


def test_satellite_daily_ret_computed_next_day(temp_db, monkeypatch):
    """전일 가격 저장 → 익일 daily_ret 계산 가능 (NULL 아님)."""
    import database
    monkeypatch.setattr(ps, "get_connection", database.get_connection)

    _seed_trade(db=temp_db, date_str="2026-05-08", ticker="AMD", qty=10, price=180.0)

    # D1: 가격 200 저장
    monkeypatch.setattr(ps, "_get_yfinance_price", lambda t: (200.0, "2026-05-08"))
    ps.auto_snapshot_portfolio_state(target_date="2026-05-08", verbose=False)
    # D2: 가격 210 → daily_ret = (210-200)/200 = +5%
    monkeypatch.setattr(ps, "_get_yfinance_price", lambda t: (210.0, "2026-05-09"))
    ps.auto_snapshot_portfolio_state(target_date="2026-05-09", verbose=False)

    with temp_db.conn() as c:
        row = c.execute(
            "SELECT daily_ret_pct FROM portfolio_daily_state "
            "WHERE ticker='AMD' AND date='2026-05-09'"
        ).fetchone()
    assert row is not None and row[0] is not None, "위성 daily_ret 가 여전히 NULL"
    assert abs(row[0] - 5.0) < 1e-3, f"daily_ret={row[0]} (기대 +5%)"


def test_ticker_independent_new_satellite(temp_db, monkeypatch):
    """처음 보는 티커(NEWX)여도 코드 수정 없이 자동 위성 처리·저장."""
    import database
    monkeypatch.setattr(ps, "get_connection", database.get_connection)
    monkeypatch.setattr(ps, "_get_yfinance_price", lambda t: (50.0, "2026-05-08"))

    _seed_trade(db=temp_db, date_str="2026-05-08", ticker="NEWX", qty=5, price=48.0)
    res = ps.auto_snapshot_portfolio_state(target_date="2026-05-08", verbose=False)

    with temp_db.conn() as c:
        ds = c.execute(
            "SELECT is_satellite FROM portfolio_daily_state WHERE ticker='NEWX'"
        ).fetchone()
        pe = c.execute(
            "SELECT price FROM portfolio_etf WHERE ticker='NEWX'"
        ).fetchone()
    assert ds is not None and ds[0] == 1, "NEWX 가 위성으로 분류되지 않음"
    assert pe is not None, "NEWX 가격이 portfolio_etf 에 저장되지 않음"
