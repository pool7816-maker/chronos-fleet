# ══════════════════════════════════════════════════════════════════════
# tests/test_position_ledger.py — Phase B FIFO 포지션 원장 (순수)
# ══════════════════════════════════════════════════════════════════════

from analyzers.position_ledger import build_positions


def _t(date, action, ticker, qty, price, tid=None):
    return {"date": date, "action": action, "ticker": ticker,
            "quantity": qty, "price": price, "id": tid}


def test_unequal_buys_weighted_not_simple():
    """수량 다른 매수 → 가중(FIFO) 평단 ≠ 단순평균."""
    r = build_positions([_t("2026-01-01", "BUY", "QLD", 10, 100),
                         _t("2026-01-02", "BUY", "QLD", 30, 200)])
    p = r.positions["QLD"]
    assert p.quantity == 40
    assert abs(p.avg_cost_usd - 175.0) < 1e-9   # (1000+6000)/40, 단순평균 150 아님


def test_partial_sell_fifo_oldest_first():
    """부분 매도 → 오래된 lot 부터 차감, 실현손익 FIFO."""
    r = build_positions([_t("2026-01-01", "BUY", "QLD", 10, 100),
                         _t("2026-01-02", "BUY", "QLD", 10, 200),
                         _t("2026-01-03", "SELL", "QLD", 10, 250)])
    p = r.positions["QLD"]
    assert p.quantity == 10
    assert abs(p.realized_gain_usd - 1500.0) < 1e-9   # 10*(250-100) 오래된 lot
    assert abs(p.avg_cost_usd - 200.0) < 1e-9          # 잔여는 2번째 lot


def test_full_liquidation_then_rebuy_resets_cost():
    """전량 청산 후 재매수 → 과거 매수가 섞이지 않고 새 lot 만으로 평단."""
    r = build_positions([_t("2026-01-01", "BUY", "QLD", 10, 100),
                         _t("2026-01-02", "SELL", "QLD", 10, 150),
                         _t("2026-01-03", "BUY", "QLD", 5, 300)])
    p = r.positions["QLD"]
    assert p.quantity == 5
    assert abs(p.avg_cost_usd - 300.0) < 1e-9          # 100 안 섞임
    assert abs(p.realized_gain_usd - 500.0) < 1e-9     # 10*(150-100)


def test_over_sell_flagged():
    """보유 초과 SELL → over_sell 오류 + 음수 방지(보유분까지만)."""
    r = build_positions([_t("2026-01-01", "BUY", "QLD", 10, 100),
                         _t("2026-01-02", "SELL", "QLD", 15, 150)])
    assert not r.ok
    assert r.errors[0]["reason"] == "over_sell" and r.errors[0]["excess_qty"] == 5
    assert r.positions["QLD"].quantity == 0.0


def test_cash_separated():
    """CASH 는 positions 에서 제외되고 cash_qty 로 분리."""
    r = build_positions([_t("2026-01-01", "BUY", "QLD", 10, 100),
                         _t("2026-01-01", "BUY", "CASH", 5000, 1.0),
                         _t("2026-01-02", "SELL", "CASH", 1000, 1.0)])
    assert "CASH" not in r.positions
    assert r.cash_qty == 4000
    assert r.positions["QLD"].quantity == 10


def test_as_of_date_filter():
    r = build_positions([_t("2026-01-01", "BUY", "QLD", 10, 100),
                         _t("2026-06-01", "BUY", "QLD", 10, 200)],
                        as_of_date="2026-03-01")
    assert r.positions["QLD"].quantity == 10        # 06-01 거래 제외


def test_id_tiebreak_same_date():
    """같은 날짜 — id ASC 로 FIFO 순서 결정(BUY 먼저 들어온 게 먼저 팔림)."""
    r = build_positions([_t("2026-01-01", "SELL", "QLD", 10, 250, tid=3),
                         _t("2026-01-01", "BUY", "QLD", 10, 100, tid=1),
                         _t("2026-01-01", "BUY", "QLD", 10, 200, tid=2)])
    p = r.positions["QLD"]
    assert p.quantity == 10
    assert abs(p.realized_gain_usd - 1500.0) < 1e-9   # id1(100) 먼저 매도
    assert abs(p.avg_cost_usd - 200.0) < 1e-9
