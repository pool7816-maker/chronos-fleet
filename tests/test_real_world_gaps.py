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


# ── R2: 배당/분배금 기록 (§2-G 감시) ────────────────────────────────

def test_dividend_save_and_summary(temp_db):
    from database import save_dividend, get_dividend_summary
    assert save_dividend("2026-03-15", "KMLM", 1200.0, 1400.0) is True
    assert save_dividend("2026-06-20", "GDE", 300.0, 1450.0) is True
    assert save_dividend("2025-12-10", "KMLM", 900.0, 1300.0) is True  # 작년
    ds = get_dividend_summary(2026)
    assert ds["n"] == 2                                     # 연도 필터
    assert ds["total_krw"] == pytest.approx(1200 * 1400 + 300 * 1450)
    assert ds["by_source"]["KMLM"] == pytest.approx(1200 * 1400)
    assert ds["by_source"]["GDE"] == pytest.approx(300 * 1450)


def test_dividend_rejects_missing_source_or_fx_without_ledger_write(temp_db):
    from database import save_dividend

    assert save_dividend("2026-08-01", "", 100.0, 1400.0) is False
    assert save_dividend("2026-08-01", "QLD", 100.0, 0.0) is False
    assert temp_db.count("trades") == 0


def test_external_intelligence_save_reports_real_commit(temp_db):
    from database import save_external_intelligence

    assert save_external_intelligence(
        "2026-08-25", "TEST", "MACRO", "raw", "summary", 0, "{}"
    ) is True
    with temp_db.conn() as con:
        row = con.execute(
            "SELECT source, claude_summary FROM external_intelligence"
        ).fetchone()
    assert row == ("TEST", "summary")


def test_dividend_flows_to_cash_not_position(temp_db):
    """배당은 현금 원장 유입 — 원천 티커 포지션 무영향 (핀)."""
    from database import save_dividend
    save_dividend(date.today().isoformat(), "KMLM", 500.0, 1400.0)
    assert _load_cash_usd() == pytest.approx(500.0)


def test_dividend_excluded_from_shadow_flow(temp_db):
    """그림자 현금흐름 미러는 DIVIDEND leg 제외 (방어 — SGOV 로 기록해도)."""
    from analyzers.shadow_portfolio import _cum_flow_usd
    from database import get_connection
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades (date,ticker,action,quantity,price,"
                  "leg_type) VALUES (?,?,?,?,?,?)",
                  ("2026-06-01", "SGOV", "BUY", 10.0, 100.0, "DIVIDEND"))
        c.execute("INSERT INTO trades (date,ticker,action,quantity,price) "
                  "VALUES (?,?,?,?,?)",
                  ("2026-06-02", "SGOV", "BUY", 5.0, 100.0))
    con = get_connection()
    try:
        assert _cum_flow_usd(con, "2026-06-30") == pytest.approx(500.0)
    finally:
        con.close()


# ── R4: 분할/병합 의심 감지 ─────────────────────────────────────────

def test_split_ratio_pure():
    import health_check as hc
    assert hc._split_suspect_ratio(100.0, 50.0) is True      # 2:1 분할
    assert hc._split_suspect_ratio(100.0, 33.5) is True      # 3:1
    assert hc._split_suspect_ratio(50.0, 100.0) is True      # 병합
    assert hc._split_suspect_ratio(100.0, 91.0) is False     # -9% 일변동
    assert hc._split_suspect_ratio(100.0, 60.0) is False     # -40% (패턴 밖)
    assert hc._split_suspect_ratio(None, 50.0) is False


def _hc_counts(fn, *a, **k):
    import health_check as hc
    before = dict(hc._counts)
    fn(*a, **k)
    return {x: hc._counts[x] - before[x] for x in before}


def test_split_suspect_warn_without_trade(temp_db):
    """가격 반토막 + 당일 거래 없음 → WARN / 거래 있으면 정상."""
    import database as dbm
    import health_check as hc
    with temp_db.conn() as c:
        c.execute("INSERT INTO portfolio_etf (date,ticker,price) VALUES "
                  "('2026-07-01','QLD',90.0)")
        c.execute("INSERT INTO portfolio_etf (date,ticker,price) VALUES "
                  "('2026-07-02','QLD',45.1)")
    d = _hc_counts(hc.check_split_suspect, dbm.DB_PATH)
    assert d["WARN"] >= 1
    with temp_db.conn() as c:                       # 같은 날 거래 기록 → 해소
        c.execute("INSERT INTO trades (date,ticker,action,quantity,price) "
                  "VALUES ('2026-07-02','QLD','SELL',10,45.1)")
    d2 = _hc_counts(hc.check_split_suspect, dbm.DB_PATH)
    assert d2["WARN"] == 0 and d2["OK"] >= 1
