# ══════════════════════════════════════════════════════════════════════
# tests/test_real_world_gaps.py — R1 실사용 격차: 음수 현금(미수/증거금)
#
# 실사용 적발 (2026-07-05): 현금 잔고 음수 시 ① 05_comparison 크래시
# (min_value=0 + value=DB잔고) ② exposure 탄약 과대 표시(max(…,0) 클램프).
# UI 위젯은 hermetic 불가 — 데이터 경로(원장/탄약)의 음수 정직성을 핀.
# ══════════════════════════════════════════════════════════════════════

from datetime import date

import pytest

from analyzers.exposure import _load_cash_usd
from analyzers.position_ledger import build_positions


def test_ledger_negative_cash_no_error():
    """CASH 순잔고 음수(미수) — errors 없이 음수 원장 그대로 (핀)."""
    trades = [
        {"id": 1, "date": "2026-07-01", "ticker": "CASH", "action": "BUY",
         "quantity": 100.0, "price": 1.0},
        {"id": 2, "date": "2026-07-02", "ticker": "CASH", "action": "SELL",
         "quantity": 300.0, "price": 1.0},          # 미수 매수 자금
    ]
    led = build_positions(trades)
    assert led.cash_qty == pytest.approx(-200.0)
    assert not [e for e in getattr(led, "errors", [])
                if e.get("ticker") == "CASH"]


def test_exposure_cash_negative_passthrough(temp_db):
    """R1b: 음수 현금이 0 으로 클램프되지 않고 그대로 — 탄약 과대 표시 차단."""
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades (date,ticker,action,quantity,price) "
                  "VALUES (?,?,?,?,?)",
                  (date.today().isoformat(), "CASH", "BUY", 100.0, 1.0))
        c.execute("INSERT INTO trades (date,ticker,action,quantity,price) "
                  "VALUES (?,?,?,?,?)",
                  (date.today().isoformat(), "CASH", "SELL", 300.0, 1.0))
    assert _load_cash_usd() == pytest.approx(-200.0)


def test_exposure_cash_positive_unchanged(temp_db):
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades (date,ticker,action,quantity,price) "
                  "VALUES (?,?,?,?,?)",
                  (date.today().isoformat(), "CASH", "BUY", 500.0, 1.0))
    assert _load_cash_usd() == pytest.approx(500.0)
