# ══════════════════════════════════════════════════════════════════════
# tests/test_tax_ledger.py — F-2a 세금 원장(FIFO USD+KRW) + 입력검증
#
# 손계산 합성 거래로 RealizedEvent(USD+KRW)·연도별 실현손익을 못박는다.
# 입력검증(잘못된 action/음수·NaN/0가격/CASH 오action)·초과매도 시 세금 unavailable.
# (순수 함수 — DB 무관)
# ══════════════════════════════════════════════════════════════════════

from analyzers.position_ledger import build_positions


def _t(i, d, act, tk, qty, price, amt_krw=None):
    return {"id": i, "date": d, "action": act, "ticker": tk,
            "quantity": qty, "price": price, "amount_krw": amt_krw}


# ── FIFO 실현손익 USD+KRW (손계산) ───────────────────────────────
def test_realized_fifo_usd_and_krw():
    # BUY 10 @ $100 (₩1,000,000=₩100,000/주) ; BUY 10 @ $120 (₩1,440,000=₩144,000/주)
    # SELL 15 @ $130 (₩1,950,000=₩130,000/주)
    trades = [
        _t(1, "2026-01-05", "BUY", "QLD", 10, 100.0, 1_000_000),
        _t(2, "2026-02-05", "BUY", "QLD", 10, 120.0, 1_440_000),
        _t(3, "2026-03-05", "SELL", "QLD", 15, 130.0, 1_950_000),
    ]
    res = build_positions(trades)
    assert res.ok and res.tax_available
    # USD 실현: 10주(130-100)=300 + 5주(130-120)=50 → 350
    assert abs(res.positions["QLD"].realized_gain_usd - 350.0) < 1e-6
    # KRW 실현: 매도단가 ₩130,000/주.
    #   10주×(130,000-100,000)=300,000 + 5주×(130,000-144,000)=-70,000 → 230,000
    assert abs(res.positions["QLD"].realized_gain_krw - 230_000) < 1e-3
    # RealizedEvent 1건(매도 1건)
    assert len(res.realized_events) == 1
    ev = res.realized_events[0]
    assert ev.quantity == 15 and abs(ev.realized_krw - 230_000) < 1e-3
    assert res.realized_krw_by_year()[2026] == res.positions["QLD"].realized_gain_krw
    # 잔여 5주(2차 lot) 보유
    assert abs(res.positions["QLD"].quantity - 5) < 1e-9


# ── KRW 정보 없는 매도 → tax 불완전(미산출) ──────────────────────
def test_missing_krw_marks_tax_incomplete():
    trades = [
        _t(1, "2026-01-05", "BUY", "QLD", 10, 100.0, None),   # 원화 없음
        _t(2, "2026-02-05", "SELL", "QLD", 5, 130.0, 650_000),
    ]
    res = build_positions(trades)
    assert res.ok is True                 # 수량 정합은 정상
    assert res.tax_available is False     # KRW 원가 결손 → 양도세 산출 불가
    assert res.realized_events[0].realized_krw is None


# ── 입력검증: 잘못된 action / 음수 / NaN / 0가격 / CASH 오action ──
def test_input_validation_errors():
    nan = float("nan")
    trades = [
        _t(1, "2026-01-01", "DIVIDEND", "QLD", 10, 100.0),   # 잘못된 action
        _t(2, "2026-01-02", "BUY", "QLD", -5, 100.0),        # 음수 수량
        _t(3, "2026-01-03", "BUY", "QLD", nan, 100.0),       # NaN 수량
        _t(4, "2026-01-04", "BUY", "QLD", 10, 0.0),          # 0 가격
        _t(5, "2026-01-05", "HOLD", "CASH", 100, 1.0),       # CASH 잘못된 action
    ]
    res = build_positions(trades)
    reasons = {e["reason"] for e in res.errors}
    assert "invalid_action" in reasons
    assert "invalid_quantity" in reasons
    assert "invalid_price" in reasons
    assert res.ok is False


# ── 초과매도 → 세금 unavailable ──────────────────────────────────
def test_over_sell_makes_tax_unavailable():
    trades = [
        _t(1, "2026-01-05", "BUY", "QLD", 10, 100.0, 1_000_000),
        _t(2, "2026-02-05", "SELL", "QLD", 15, 130.0, 1_950_000),   # 5주 초과
    ]
    res = build_positions(trades)
    assert any(e["reason"] == "over_sell" for e in res.errors)
    assert res.tax_available is False


# ── 청산 후 재매수: 실현손익은 누적, 평단은 새 lot ───────────────
def test_liquidation_then_rebuy_resets_basis():
    trades = [
        _t(1, "2026-01-05", "BUY", "QLD", 10, 100.0, 1_000_000),
        _t(2, "2026-02-05", "SELL", "QLD", 10, 130.0, 1_300_000),   # 전량 청산
        _t(3, "2026-03-05", "BUY", "QLD", 5, 150.0, 750_000),       # 재매수
    ]
    res = build_positions(trades)
    p = res.positions["QLD"]
    assert abs(p.quantity - 5) < 1e-9
    assert abs(p.avg_cost_usd - 150.0) < 1e-6      # 새 lot 평단(청산 원가 미잔존)
    assert abs(p.realized_gain_usd - 300.0) < 1e-6  # 10×(130-100)
