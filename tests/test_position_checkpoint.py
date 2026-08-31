# ══════════════════════════════════════════════════════════════════════
# tests/test_position_checkpoint.py — T3 보유 기준점(증권사 보정)
#
# set/load/delete + 세금 추정 엔진 DB 통합: zero 체크포인트로 over_sell 오염 종료,
# opening 체크포인트로 누락 매수 복원.
# ══════════════════════════════════════════════════════════════════════

import sqlite3

import pytest

import database
from analyzers import position_checkpoint as pc
from analyzers.regime import _calc_realized_gains


def _add_trade(temp_db, d, ticker, action, qty, amt):
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw) "
                  "VALUES(?,?,?,?,?,?)", (d, ticker, action, qty, 1.0, amt))


# ── set/load/delete ─────────────────────────────────────────────
def test_set_load_delete(temp_db):
    assert pc.load_checkpoints() == {}
    assert pc.set_checkpoint("tqqq", "2025-01-01", 0) is True       # zero
    assert pc.set_checkpoint("SPY", "2025-06-01", 10, 5_000_000) is True  # opening
    cps = pc.load_checkpoints()
    assert cps["TQQQ"][0]["quantity"] == 0
    assert cps["SPY"][0]["cost_krw"] == 5_000_000
    assert len(pc.list_checkpoints()) == 2
    assert pc.delete_checkpoint("TQQQ", "2025-01-01") is True
    assert "TQQQ" not in pc.load_checkpoints()


@pytest.mark.parametrize(
    ("ticker", "quantity", "cost_krw", "cost_usd"),
    [
        ("", 1.0, None, 100.0),
        ("CASH", 1.0, None, 100.0),
        ("SPY", -1.0, None, 100.0),
        ("SPY", float("nan"), None, 100.0),
        ("SPY", float("inf"), None, 100.0),
        ("SPY", 1.0, -1.0, 100.0),
        ("SPY", 1.0, 130_000.0, float("inf")),
    ],
)
def test_checkpoint_rejects_invalid_authority_values(
        temp_db, ticker, quantity, cost_krw, cost_usd):
    assert pc.set_checkpoint(
        ticker, "2026-08-25", quantity,
        cost_krw=cost_krw, cost_usd=cost_usd,
    ) is False
    assert temp_db.count("position_checkpoint") == 0


class _BrokenCheckpointConnection:
    def __init__(self):
        self.closed = False

    def execute(self, *_args, **_kwargs):
        raise sqlite3.OperationalError("checkpoint read failed")

    def close(self):
        self.closed = True


def test_checkpoint_load_read_error_is_not_misreported_as_empty():
    with pytest.raises(sqlite3.OperationalError, match="checkpoint read failed"):
        pc.load_checkpoints(con=_BrokenCheckpointConnection())


def test_checkpoint_load_rejects_corrupt_persisted_authority(temp_db):
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO position_checkpoint"
            "(ticker,as_of_date,quantity,cost_krw,cost_usd,source,note) "
            "VALUES('SPY','2026-08-25',-1.0,NULL,100.0,'broken','test')"
        )
    with pytest.raises(ValueError, match="quantity"):
        pc.load_checkpoints()


def test_checkpoint_list_read_error_is_propagated_and_connection_closed(
        monkeypatch):
    broken = _BrokenCheckpointConnection()
    monkeypatch.setattr(database, "get_connection", lambda: broken)
    with pytest.raises(sqlite3.OperationalError, match="checkpoint read failed"):
        pc.list_checkpoints()
    assert broken.closed is True


def test_checkpoint_mutations_mark_portfolio_snapshot_dirty_atomically(temp_db):
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO portfolio_snapshot_meta"
            "(date,status,published_at,published_row_count,last_attempt_at) "
            "VALUES(?,?,?,?,?)",
            ("2026-08-25", "complete", "2026-08-25T10:00:00+09:00", 0,
             "2026-08-25T10:00:00+09:00"),
        )
    assert pc.set_checkpoint("SPY", "2026-08-25", 1, cost_usd=100) is True
    with temp_db.conn() as con:
        assert con.execute(
            "SELECT dirty_since FROM portfolio_snapshot_meta WHERE date='2026-08-25'"
        ).fetchone()[0]
        con.execute(
            "UPDATE portfolio_snapshot_meta SET dirty_since=NULL "
            "WHERE date='2026-08-25'"
        )
    assert pc.delete_checkpoint("SPY", "2026-08-25") is True
    with temp_db.conn() as con:
        assert con.execute(
            "SELECT dirty_since FROM portfolio_snapshot_meta WHERE date='2026-08-25'"
        ).fetchone()[0]


# ── zero 체크포인트 → over_sell 오염 종료(엔진 DB 통합) ──────────
def test_zero_checkpoint_clears_oversell(temp_db):
    _add_trade(temp_db, "2024-05-01", "TQQQ", "BUY", 5, 500_000)
    _add_trade(temp_db, "2024-06-01", "TQQQ", "SELL", 9, 990_000)   # over_sell
    _add_trade(temp_db, "2026-01-01", "TQQQ", "BUY", 10, 1_500_000)
    _add_trade(temp_db, "2026-02-01", "TQQQ", "SELL", 8, 1_280_000)

    before = _calc_realized_gains(2026)
    assert before["tax_status"] == "PARTIAL_INTERNAL_ESTIMATE"      # 오염 carry

    pc.set_checkpoint("TQQQ", "2025-01-01", 0)                       # 보유 0 보정
    after = _calc_realized_gains(2026)
    assert after["tax_status"] == "COMPLETE_INTERNAL_ESTIMATE"      # 오염 종료
    assert "TQQQ" not in after["affected_tickers"]


# ── opening 체크포인트 → 누락 매수 복원(원가 주입) ──────────────
def test_opening_checkpoint_restores_basis(temp_db):
    # 매수기록 없이 2026 매도만 → over_sell
    _add_trade(temp_db, "2026-03-01", "TSLA", "SELL", 5, 1_000_000)
    assert _calc_realized_gains(2026)["tax_status"] != "COMPLETE_INTERNAL_ESTIMATE"

    # 증권사: 2026-01-01 에 5주, 취득원가 ₩900,000 보유 → 시작 로트
    pc.set_checkpoint("TSLA", "2026-01-01", 5, 900_000)
    after = _calc_realized_gains(2026)
    assert after["tax_status"] == "COMPLETE_INTERNAL_ESTIMATE"
    assert abs(after["known_gain_krw"] - 100_000) < 1               # 1,000,000 - 900,000


# ── P2: 체크포인트가 현재 보유(build_positions)도 교정 ──────────
from analyzers.position_ledger import build_positions as _bp


def _bt(i, d, act, tk, qty, price):
    return {"id": i, "date": d, "action": act, "ticker": tk, "quantity": qty, "price": price}


def test_checkpoint_opening_fixes_holdings_and_avg():
    trades = [_bt(1, "2024-01-01", "BUY", "TQQQ", 5, 50),
              _bt(2, "2024-06-01", "SELL", "TQQQ", 9, 60)]   # over_sell 4
    cps = {"TQQQ": [{"as_of_date": "2026-01-01", "quantity": 3, "cost_usd": 80, "cost_krw": None}]}
    res = _bp(trades, checkpoints=cps)
    p = res.positions["TQQQ"]
    assert abs(p.quantity - 3) < 1e-9              # 보유 = 체크포인트 수량
    assert abs(p.avg_cost_usd - 80) < 1e-6         # 평단 = cost_usd
    assert not any(e["reason"] == "over_sell" for e in res.errors)  # 이전 over_sell 억제


def test_checkpoint_then_subsequent_buy_blends_avg():
    trades = [_bt(1, "2026-01-01", "SELL", "TQQQ", 5, 60),  # over_sell(매수기록 없음)
              _bt(2, "2026-03-01", "BUY", "TQQQ", 2, 90)]
    cps = {"TQQQ": [{"as_of_date": "2026-02-01", "quantity": 3, "cost_usd": 80, "cost_krw": None}]}
    res = _bp(trades, checkpoints=cps)
    p = res.positions["TQQQ"]
    assert abs(p.quantity - 5) < 1e-9              # 3(체크포인트) + 2(이후 매수)
    assert abs(p.avg_cost_usd - 84) < 1e-6         # (3*80 + 2*90)/5
    assert not any(e["reason"] == "over_sell" for e in res.errors)


def test_checkpoint_zero_clears_holdings():
    trades = [_bt(1, "2024-01-01", "BUY", "TQQQ", 5, 50),
              _bt(2, "2024-06-01", "SELL", "TQQQ", 9, 60)]
    cps = {"TQQQ": [{"as_of_date": "2026-01-01", "quantity": 0, "cost_usd": None, "cost_krw": None}]}
    res = _bp(trades, checkpoints=cps)
    assert "TQQQ" not in res.held()               # 보유 0
    assert not any(e["reason"] == "over_sell" for e in res.errors)


def test_post_checkpoint_oversell_is_kept():
    """체크포인트 이후 새 초과매도는 실제 오류 → 유지."""
    trades = [_bt(1, "2026-03-01", "SELL", "TQQQ", 10, 60)]   # 보유 3주 < 10 매도
    cps = {"TQQQ": [{"as_of_date": "2026-02-01", "quantity": 3, "cost_usd": 80, "cost_krw": None}]}
    res = _bp(trades, checkpoints=cps)
    assert any(e["reason"] == "over_sell" for e in res.errors)
