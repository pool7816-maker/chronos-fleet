# ══════════════════════════════════════════════════════════════════════
# tests/test_price_freshness_revision.py — E-2 가격 신선도 + 거래 revision CAS
#
# 불변식 1: complete 는 신선한 가격 ∧ 동일 거래 revision 일 때만.
#   · 과거 가격만 존재 → partial·dirty 유지(complete 발행 안 됨)
#   · 계산 중 trades revision 변경 → 발행 거부(trade_revision_changed)
#   · 앱 밖 SQL 거래 변경 → 즉시 dirty(트리거 revision)
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

import database as db
from analyzers import portfolio_state as ps


def _seed_trade(temp_db, date_str, ticker, qty, price, action="BUY"):
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date, action, ticker, quantity, price) "
                  "VALUES(?,?,?,?,?)", (date_str, action, ticker, qty, price))


# ── 트리거 revision: trades 변경마다 증가 ────────────────────────
def test_trade_revision_increments_on_any_change(temp_db):
    r0 = db.get_trade_revision()
    _seed_trade(temp_db, "2026-06-19", "QLD", 10, 90.0)      # INSERT
    r1 = db.get_trade_revision()
    assert r1 == r0 + 1
    with temp_db.conn() as c:                                 # 앱 밖 UPDATE
        c.execute("UPDATE trades SET quantity=11 WHERE ticker='QLD'")
    r2 = db.get_trade_revision()
    assert r2 == r1 + 1
    with temp_db.conn() as c:                                 # 앱 밖 DELETE
        c.execute("DELETE FROM trades WHERE ticker='QLD'")
    assert db.get_trade_revision() == r2 + 1


# ── 앱 밖 SQL 변경 → 권위가 즉시 dirty ───────────────────────────
def test_out_of_band_change_marks_dirty(temp_db):
    d0 = "2026-06-19"
    rev = db.get_trade_revision()
    from tests.conftest import snap_rows
    db.publish_portfolio_snapshot(d0, *snap_rows({"QLD": 100.0}), source_revision=rev)
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is False
    # 앱 밖 직접 SQL 로 거래 추가 → 트리거 revision 증가 → 즉시 dirty
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,action,ticker,quantity,price) "
                  "VALUES('2026-06-19','BUY','RSSB',5,40.0)")
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is True


# ── 계산 중 revision 변경 → 발행 거부(CAS) ───────────────────────
def test_publish_cas_rejects_on_revision_change(temp_db):
    d0 = "2026-06-19"
    rev0 = db.get_trade_revision()
    # 계산 시작 후 거래가 바뀐 상황을 모사: expected_revision=rev0 인데 실제 rev 는 증가
    _seed_trade(temp_db, "2026-06-19", "QLD", 10, 90.0)       # rev0+1
    from tests.conftest import snap_rows
    out = db.publish_portfolio_snapshot(d0, *snap_rows({"QLD": 100.0}),
                                        source_revision=rev0, expected_revision=rev0)
    assert out["status"] == "trade_revision_changed"
    # complete 발행 안 됨 → found False(직전 complete 없음)
    assert db.load_authoritative_portfolio_snapshot()["found"] is False
    # 시도는 partial 로 기록
    with temp_db.conn() as c:
        row = c.execute("SELECT status, published_at FROM portfolio_snapshot_meta "
                        "WHERE date=?", (d0,)).fetchone()
    assert row is not None and row[0] == "partial" and row[1] is None


# ── 과거 가격만 존재 → stale → partial (auto_snapshot) ──────────
def test_stale_prices_yield_partial(temp_db, monkeypatch):
    import database
    monkeypatch.setattr(ps, "get_connection", database.get_connection)
    target = date.today().isoformat()
    old = (date.today() - timedelta(days=10)).isoformat()   # 10일 전(>2영업일) stale
    _seed_trade(temp_db, old, "QLD", 100, 90.0)
    # 코어 QLD 가격을 10일 전 날짜·asof 로만 적재(오늘 가격 없음)
    with temp_db.conn() as c:
        c.execute("INSERT INTO portfolio_etf(date,ticker,price,price_asof) "
                  "VALUES(?,?,?,?)", (old, "QLD", 90.0, old))

    res = ps.auto_snapshot_portfolio_state(target_date=target, verbose=False)
    assert res["saved"] == 0                       # complete 발행 안 됨
    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"] is False                  # stale 라 complete 미발행
    with temp_db.conn() as c:
        row = c.execute("SELECT status FROM portfolio_snapshot_meta WHERE date=?",
                        (target,)).fetchone()
    assert row is not None and row[0] == "partial"


# ── 신선한 가격 + 정합 revision → complete + price_asof 기록 ─────
def test_fresh_prices_publish_complete_with_asof(temp_db, monkeypatch):
    import database
    monkeypatch.setattr(ps, "get_connection", database.get_connection)
    target = date.today().isoformat()
    _seed_trade(temp_db, target, "QLD", 100, 90.0)
    with temp_db.conn() as c:
        c.execute("INSERT INTO portfolio_etf(date,ticker,price,price_asof) "
                  "VALUES(?,?,?,?)", (target, "QLD", 95.0, target))

    res = ps.auto_snapshot_portfolio_state(target_date=target, verbose=False)
    assert res["saved"] == 1
    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"] is True and auth["dirty"] is False
    assert auth["price_asof"] == target            # meta 에 최신 종가일 기록
    assert auth["source_revision"] == db.get_trade_revision()
    assert auth["holdings"] == {"QLD": 100.0}


def test_initial_snapshot_uses_cash_in_total_portfolio_denominator(temp_db, monkeypatch):
    import database

    monkeypatch.setattr(ps, "get_connection", database.get_connection)
    target = date.today().isoformat()
    _seed_trade(temp_db, target, "QLD", 1, 100.0)
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO trades(date,action,ticker,quantity,price,leg_type) "
            "VALUES(?,?,?,?,?,?)",
            (target, "BUY", "CASH", 100.0, 1.0, "EXTERNAL_CASH"),
        )
        con.execute(
            "INSERT INTO portfolio_etf(date,ticker,price,price_asof) "
            "VALUES(?,?,?,?)",
            (target, "QLD", 100.0, target),
        )

    result = ps.auto_snapshot_portfolio_state(target_date=target, verbose=False)
    assert result["status"] == "complete"
    assert result["total_value_usd"] == 200.0
    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["holdings"] == {"QLD": 50.0}
    assert auth["daily_rows"][0]["weight_pct"] == 50.0
