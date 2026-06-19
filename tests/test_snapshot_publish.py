# ══════════════════════════════════════════════════════════════════════
# tests/test_snapshot_publish.py — Phase A 권위 스냅샷 발행 모델
#
# 핵심 불변식: "계산 성공 ≠ 권위 발행 성공." complete 만 기존 데이터를 덮고,
# partial/failed 은 시도만 기록 → 09시 정상이 15시 부분실패로 훼손되지 않는다.
# (temp_db — 외부 API 무관)
# ══════════════════════════════════════════════════════════════════════

from datetime import date

import database as db


def _daily(tk, w):
    return {"ticker": tk, "weight_pct": w, "shares": 10, "current_price": 90,
            "market_value_usd": 900, "source": "auto"}


def _hold(tk, w):
    return {"ticker": tk, "weight_pct": w}


def test_publish_complete_writes_all(temp_db):
    res = db.publish_portfolio_snapshot(
        "2026-06-17", [_daily("QLD", 60.0), _daily("RSSB", 40.0)],
        [_hold("QLD", 60.0), _hold("RSSB", 40.0)])
    assert res["status"] == "complete" and res["row_count"] == 2
    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"] and auth["dirty"] is False
    assert auth["holdings"] == {"QLD": 60.0, "RSSB": 40.0}


def test_republish_removes_sold_ticker(temp_db):
    """같은 날짜 재발행 시 매도된 종목이 사라진다 (DELETE→INSERT)."""
    db.publish_portfolio_snapshot("2026-06-17",
        [_daily("QLD", 50.0), _daily("AMD", 50.0)],
        [_hold("QLD", 50.0), _hold("AMD", 50.0)])
    db.publish_portfolio_snapshot("2026-06-17", [_daily("QLD", 100.0)],
                                   [_hold("QLD", 100.0)])
    assert db.load_authoritative_portfolio_snapshot()["holdings"] == {"QLD": 100.0}


def test_empty_portfolio_is_complete(temp_db):
    """빈 포트폴리오도 정상 complete — 그 날짜 행 공백, row_count 0."""
    res = db.publish_portfolio_snapshot("2026-06-17", [], [])
    assert res["status"] == "complete" and res["row_count"] == 0
    with temp_db.conn() as c:
        n = c.execute("SELECT COUNT(*) FROM portfolio_holdings WHERE date='2026-06-17'").fetchone()[0]
    assert n == 0


def test_partial_does_not_overwrite_complete(temp_db):
    """★핵심: 09시 complete 발행 후 15시 partial 이 정상 데이터를 훼손하지 않는다."""
    db.publish_portfolio_snapshot("2026-06-17",
        [_daily("QLD", 60.0), _daily("RSSB", 40.0)],
        [_hold("QLD", 60.0), _hold("RSSB", 40.0)])
    # 15시 일부 가격 실패 → partial 기록 (기존 행 미손상)
    ok = db.record_snapshot_attempt("2026-06-17", "partial", missing_tickers=["RSSB"])
    assert ok
    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"]
    assert auth["holdings"] == {"QLD": 60.0, "RSSB": 40.0}   # 보존
    with temp_db.conn() as c:
        st, prc = c.execute(
            "SELECT status, published_row_count FROM portfolio_snapshot_meta "
            "WHERE date='2026-06-17'").fetchone()
    assert st == "partial" and prc == 2     # last attempt=partial, 발행이력 보존


def test_partial_first_attempt_no_data(temp_db):
    """complete 이력 없이 partial 만이면 권위 스냅샷 없음 (위장 금지)."""
    db.record_snapshot_attempt("2026-06-17", "partial", missing_tickers=["QLD"])
    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"] is False and auth["holdings"] == {}


def test_mark_dirty(temp_db):
    """거래 변경 → dirty 마킹 → load_authoritative dirty=True."""
    db.publish_portfolio_snapshot("2026-06-17", [_daily("QLD", 100.0)],
                                   [_hold("QLD", 100.0)])
    db.mark_portfolio_snapshot_dirty("2026-06-17 16:00:00")
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is True


# ── 보유 스냅샷 권위/품질 게이트 (regime.holdings_snapshot_status) ──────

def test_holdings_status_blocked_when_no_snapshot(temp_db):
    from analyzers import regime
    s = regime.holdings_snapshot_status()
    assert s["status"] == "blocked" and s["usable_for_actions"] is False


def test_holdings_status_usable_when_fresh_complete(temp_db):
    from datetime import date
    from analyzers import regime
    today = date.today().isoformat()
    db.publish_portfolio_snapshot(today, [_daily("QLD", 100.0)], [_hold("QLD", 100.0)])
    s = regime.holdings_snapshot_status()
    assert s["status"] == "complete" and s["usable_for_actions"] is True


def test_holdings_status_dirty_not_usable(temp_db):
    from datetime import date
    from analyzers import regime
    today = date.today().isoformat()
    db.publish_portfolio_snapshot(today, [_daily("QLD", 100.0)], [_hold("QLD", 100.0)])
    db.mark_portfolio_snapshot_dirty(today + " 16:00:00")
    s = regime.holdings_snapshot_status()
    assert s["dirty"] is True and s["usable_for_actions"] is False


def test_no_target_weight_fantasy(temp_db):
    """보유 데이터 결손 시 _get_current_holdings 가 목표비중으로 위장하지 않는다."""
    from analyzers import regime
    assert regime._get_current_holdings() == {}


def test_business_days_between():
    from analyzers import regime
    assert regime._business_days_between("2026-06-15", "2026-06-17") == 2   # 월→수
    assert regime._business_days_between("2026-06-12", "2026-06-15") == 1   # 금→월(주말 제외)
    assert regime._business_days_between("2026-06-17", "2026-06-17") == 0
    assert regime._business_days_between(None, "2026-06-17") is None


# ── 거래 변경 → dirty (트랜잭션 원자성) ────────────────────────────────

def test_save_trade_marks_dirty_in_transaction(temp_db):
    today = date.today().isoformat()
    db.publish_portfolio_snapshot(today, [_daily("QLD", 100.0)], [_hold("QLD", 100.0)])
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is False
    con = db.get_connection()
    db.save_trade(con, today, "QLD", "BUY", 10, 90, 0, "test")
    db.mark_portfolio_snapshot_dirty(con=con)
    con.commit(); con.close()
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is True


def test_trade_rollback_rolls_back_dirty(temp_db):
    """거래 트랜잭션 롤백 시 dirty 도 함께 롤백(저장 실패 시 dirty 아님)."""
    today = date.today().isoformat()
    db.publish_portfolio_snapshot(today, [_daily("QLD", 100.0)], [_hold("QLD", 100.0)])
    con = db.get_connection()
    db.save_trade(con, today, "QLD", "BUY", 10, 90, 0, "test")
    db.mark_portfolio_snapshot_dirty(con=con)
    con.rollback(); con.close()
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is False
    with temp_db.conn() as c:
        assert c.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 0


def test_complete_clears_dirty_partial_keeps(temp_db):
    today = date.today().isoformat()
    db.publish_portfolio_snapshot(today, [_daily("QLD", 100.0)], [_hold("QLD", 100.0)])
    db.mark_portfolio_snapshot_dirty(today + " 16:00:00")
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is True
    db.record_snapshot_attempt(today, "partial", missing_tickers=["RSSB"])
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is True   # partial 유지
    db.publish_portfolio_snapshot(today, [_daily("QLD", 100.0)], [_hold("QLD", 100.0)])
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is False  # complete 해제


def test_delete_trade_marks_dirty(temp_db):
    today = date.today().isoformat()
    con = db.get_connection()
    db.save_trade(con, today, "QLD", "BUY", 10, 90, 0, "seed")
    con.commit()
    rid = con.execute("SELECT rowid FROM trades LIMIT 1").fetchone()[0]
    con.close()
    db.publish_portfolio_snapshot(today, [_daily("QLD", 100.0)], [_hold("QLD", 100.0)])
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is False
    db.delete_trade(rid)
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is True
