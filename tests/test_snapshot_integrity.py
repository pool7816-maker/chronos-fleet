# ══════════════════════════════════════════════════════════════════════
# tests/test_snapshot_integrity.py — S2 권위 무결성 + 가격 검증
#
# 발행 전 validate_snapshot_rows(집합 일치·행수·가격>0) — 불량 complete 거부+기존 보존.
# 조회 integrity_ok 동일 규칙. 게이트는 integrity_ok=False 도 행동 차단.
# 가격 0·음수·NaN 은 partial(발행 제외).
# ══════════════════════════════════════════════════════════════════════

from datetime import date

import database as db
from analyzers import portfolio_state as ps
from analyzers.regime import holdings_snapshot_status
from tests.conftest import snap_rows


# ── validate 헬퍼 단위 ──────────────────────────────────────────
def test_validate_rules():
    assert db.validate_snapshot_rows([], [])[0] is True                # 빈 포트 OK
    d, h = snap_rows({"QLD": 100.0})
    assert db.validate_snapshot_rows(d, h)[0] is True
    # 집합 불일치
    assert db.validate_snapshot_rows(d, [{"ticker": "RSSB", "weight_pct": 100}])[0] is False
    # 한쪽만 빔
    assert db.validate_snapshot_rows(d, [])[0] is False
    # 0 가격
    d0 = [dict(d[0], current_price=0)]
    assert db.validate_snapshot_rows(d0, h)[0] is False
    # 음수 가격
    dn = [dict(d[0], current_price=-5)]
    assert db.validate_snapshot_rows(dn, h)[0] is False
    # 중복 ticker
    assert db.validate_snapshot_rows(d + d, h + h)[0] is False


# ── 발행 거부 + 기존 complete 보존 ──────────────────────────────
def test_publish_rejects_mismatch_preserves_existing(temp_db):
    today = date.today().isoformat()
    db.publish_portfolio_snapshot(today, *snap_rows({"QLD": 100.0}))   # 정상 complete
    assert db.load_authoritative_portfolio_snapshot()["found"] is True

    # 불량(집합 불일치) 발행 시도 → failed, 기존 complete 보존
    out = db.publish_portfolio_snapshot("2026-06-22",
        [dict(snap_rows({"QLD": 100.0})[0][0])], [])   # daily 1 / holdings 0
    assert out["status"] == "failed"
    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"] is True and auth["date"] == today    # 직전 정상 보존


def test_publish_rejects_zero_price(temp_db):
    today = date.today().isoformat()
    d, h = snap_rows({"QLD": 100.0})
    d[0]["current_price"] = 0.0
    out = db.publish_portfolio_snapshot(today, d, h)
    assert out["status"] == "failed"
    assert db.load_authoritative_portfolio_snapshot()["found"] is False


# ── 조회 integrity_ok + 게이트 차단 (손상 DB 직접 시딩) ──────────
def test_corrupt_db_integrity_false_blocks_gate(temp_db):
    today = date.today().isoformat()
    # daily 1행은 있는데 holdings 0행 — 부분쓰기 손상 모사(직접 INSERT)
    with temp_db.conn() as c:
        c.execute("INSERT INTO portfolio_daily_state(date,ticker,current_price,weight_pct,shares) "
                  "VALUES(?,?,?,?,?)", (today, "QLD", 90.0, 100.0, 1.0))
        c.execute("INSERT INTO portfolio_snapshot_meta"
                  "(date,status,published_at,published_row_count,last_attempt_at,"
                  " missing_tickers,source) VALUES(?,?,?,?,?,?,?)",
                  (today, "complete", today + " 15:00:00", 1, today + " 15:00:00", "[]", "x"))
    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"] is True
    assert auth["integrity_ok"] is False              # holdings 0 ≠ daily 1
    st = holdings_snapshot_status()
    assert st["usable_for_actions"] is False          # 게이트 차단
    assert st.get("integrity_ok") is False


# ── 가격 0 → snapshot partial (발행 제외) ───────────────────────
def test_zero_price_yields_partial(temp_db, monkeypatch):
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,action,ticker,quantity,price) "
                  "VALUES(?,?,?,?,?)", (today, "BUY", "QLD", 100, 90.0))
        c.execute("INSERT INTO portfolio_etf(date,ticker,price,price_asof) "
                  "VALUES(?,?,?,?)", (today, "QLD", 0.0, today))   # 0 가격
    res = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert res["status"] == "partial" and res["saved"] == 0
