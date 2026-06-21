# ══════════════════════════════════════════════════════════════════════
# tests/test_snapshot_status.py — S1 수집 상태 계약
#
# auto_snapshot 반환 status 가 complete(빈 포트 포함) / partial / failed /
# trade_revision_changed 로 빈 정상과 실패를 명확히 구별. collect_all 은 status≠
# complete 를 critical 실패로 다뤄 exit 1 (소스 배선은 test_collect_pipeline).
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

from analyzers import portfolio_state as ps
import database as db


def _seed_trade(temp_db, d, ticker, action, qty, price):
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,action,ticker,quantity,price) "
                  "VALUES(?,?,?,?,?)", (d, action, ticker, qty, price))


def test_status_complete_on_fresh(temp_db, monkeypatch):
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    _seed_trade(temp_db, today, "QLD", "BUY", 100, 90.0)
    with temp_db.conn() as c:
        c.execute("INSERT INTO portfolio_etf(date,ticker,price,price_asof) "
                  "VALUES(?,?,?,?)", (today, "QLD", 95.0, today))
    res = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert res["status"] == "complete" and res["saved"] == 1


def test_status_complete_on_empty(temp_db, monkeypatch):
    """거래 없음(빈 포트) → 정상 빈 complete(saved=0, status=complete)."""
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    res = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert res["status"] == "complete" and res["saved"] == 0


def test_status_partial_on_stale(temp_db, monkeypatch):
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    old = (date.today() - timedelta(days=10)).isoformat()
    _seed_trade(temp_db, old, "QLD", "BUY", 100, 90.0)
    with temp_db.conn() as c:
        c.execute("INSERT INTO portfolio_etf(date,ticker,price,price_asof) "
                  "VALUES(?,?,?,?)", (old, "QLD", 90.0, old))      # stale
    res = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert res["status"] == "partial" and res["saved"] == 0


def test_status_failed_on_fatal(temp_db, monkeypatch):
    """치명 FIFO 오류(invalid_action) → status failed(발행 보류)."""
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,action,ticker,quantity,price) "
                  "VALUES(?,?,?,?,?)", (today, "DIVIDEND", "QLD", 10, 90.0))
    res = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert res["status"] == "failed" and res["saved"] == 0


def test_status_revision_changed(temp_db, monkeypatch):
    """계산 중 거래 변경(CAS 거부) → status trade_revision_changed."""
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    _seed_trade(temp_db, today, "QLD", "BUY", 100, 90.0)
    with temp_db.conn() as c:
        c.execute("INSERT INTO portfolio_etf(date,ticker,price,price_asof) "
                  "VALUES(?,?,?,?)", (today, "QLD", 95.0, today))

    # publish 직전에 거래 revision 을 바꿔 CAS 거부 유발
    import analyzers.portfolio_state as _ps
    _orig = db.publish_portfolio_snapshot

    def _wrap(*a, **k):
        with temp_db.conn() as c:   # 계산 후 발행 직전 거래 추가 → rev 변경
            c.execute("INSERT INTO trades(date,action,ticker,quantity,price) "
                      "VALUES(?,?,?,?,?)", (today, "BUY", "RSSB", 1, 40.0))
        return _orig(*a, **k)
    monkeypatch.setattr(_ps, "publish_portfolio_snapshot", _wrap, raising=False)
    # portfolio_state imports publish_portfolio_snapshot locally inside fn → patch database
    monkeypatch.setattr(db, "publish_portfolio_snapshot", _wrap)

    res = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert res["status"] == "trade_revision_changed"
