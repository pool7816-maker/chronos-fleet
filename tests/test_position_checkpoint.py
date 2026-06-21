# ══════════════════════════════════════════════════════════════════════
# tests/test_position_checkpoint.py — T3 보유 기준점(증권사 보정)
#
# set/load/delete + 세금 추정 엔진 DB 통합: zero 체크포인트로 over_sell 오염 종료,
# opening 체크포인트로 누락 매수 복원.
# ══════════════════════════════════════════════════════════════════════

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
