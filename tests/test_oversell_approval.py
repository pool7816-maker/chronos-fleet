# ══════════════════════════════════════════════════════════════════════
# tests/test_oversell_approval.py — S3 승인형 over_sell + 세금 unavailable
# ══════════════════════════════════════════════════════════════════════

from datetime import date

import database as db
from analyzers import regime
from analyzers.position_ledger import build_positions


def _t(i, d, act, tk, qty, price, amt=None):
    return {"id": i, "date": d, "action": act, "ticker": tk,
            "quantity": qty, "price": price, "amount_krw": amt}


# ── over_sell 오류에 trade_id 포함 ──────────────────────────────
def test_oversell_error_carries_trade_id():
    res = build_positions([
        _t(1, "2026-01-01", "BUY", "AAA", 10, 100),
        _t(7, "2026-02-01", "SELL", "AAA", 15, 110),   # 초과 — trade_id=7
    ])
    os = [e for e in res.errors if e["reason"] == "over_sell"]
    assert os and os[0]["trade_id"] == 7


# ── 승인 헬퍼 + 조회 ────────────────────────────────────────────
def test_approve_and_lookup(temp_db):
    assert db.get_approved_oversell_trade_ids() == set()
    db.approve_ledger_exception(42, "over_sell", note="t")
    assert 42 in db.get_approved_oversell_trade_ids()
    # 멱등
    db.approve_ledger_exception(42, "over_sell")
    assert db.get_approved_oversell_trade_ids() == {42}


# ── _calc_realized_gains tax_available ─────────────────────────
def test_tax_available_false_on_oversell(temp_db):
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw) "
                  "VALUES('2026-01-01','AAA','BUY',10,100,1000000)")
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw) "
                  "VALUES('2026-02-01','AAA','SELL',15,110,1650000)")   # 초과매도
    out = regime._calc_realized_gains(2026)
    assert out["tax_available"] is False


def test_tax_available_true_when_clean(temp_db):
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw) "
                  "VALUES('2026-01-01','AAA','BUY',10,100,1000000)")
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw) "
                  "VALUES('2026-02-01','AAA','SELL',5,110,550000)")
    out = regime._calc_realized_gains(2026)
    assert out["tax_available"] is True


# ── approve_oversell 도구 dry-run ──────────────────────────────
def test_approve_tool_reports_and_applies(temp_db, monkeypatch):
    import approve_oversell as tool
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price) "
                  "VALUES('2026-01-01','AAA','BUY',10,100)")
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price) "
                  "VALUES('2026-02-01','AAA','SELL',15,110)")
    oversell, approved = tool.report()
    assert len(oversell) == 1 and approved == set()
    # 승인 적용
    tid = oversell[0]["trade_id"]
    db.approve_ledger_exception(tid, "over_sell")
    _, approved2 = tool.report()
    assert tid in approved2
