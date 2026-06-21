# ══════════════════════════════════════════════════════════════════════
# tests/test_exposure.py — Phase 19-② 실질 위험노출 + §5 환율 구간
# 순수 계산 (weights 직접 주입) — 외부 API 무관.
# ══════════════════════════════════════════════════════════════════════

from analyzers.exposure import compute_exposure, fx_zone


def test_exposure_basic_sum():
    """QLD 20 + RSSB 20 + SGOV 10 → β = 0.2×2.0 + 0.2×1.0 = 0.60."""
    out = compute_exposure({"QLD": 20.0, "RSSB": 20.0, "SGOV": 10.0})
    assert out["available"] is True
    assert out["equity_beta"] == round(0.2 * 2.0 + 0.2 * 1.0, 2)
    assert out["gross"] == round(0.2 * 2.0 + 0.2 * 2.0 + 0.1 * 1.0, 2)
    assert out["duration_yr"] == round(0.2 * 6.0 + 0.1 * 0.1, 1)
    assert out["cash_pct"] == 10.0


def test_exposure_qld_letrun_aggressive():
    """QLD 40% 방임 구간 — 명목 40%지만 실질 β 기여 0.80."""
    out = compute_exposure({"QLD": 40.0})
    assert out["equity_beta"] == 0.8
    assert out["gross"] == 0.8


def test_exposure_unknown_ticker_fallback():
    """미등록 위성(NVDA) → _DEFAULT β1.0 보수 폴백 + 목록 보고."""
    out = compute_exposure({"NVDA": 10.0, "KMLM": 10.0})
    assert out["equity_beta"] == 0.1          # NVDA 1.0×0.1 (KMLM β 0)
    assert out["trend_pct"] == 10.0
    assert out["unknown_tickers"] == ["NVDA"]


def test_exposure_empty():
    out = compute_exposure({})
    assert out["available"] is False


def test_exposure_includes_dollar_cash(temp_db):
    """v2026.06.12: 달러현금(trades CASH)이 분모·탄약에 포함.
    Phase E: 권위 스냅샷 경로 — add_daily_state 직접 대신 publish 로 메타 동반 발행."""
    import database as db
    from tests.conftest import snap_rows
    _d, _h = snap_rows({"QLD": 100.0})
    _d[0]["market_value_usd"] = 9000.0      # 총 $9,000 + CASH $1,000 = $10,000
    db.publish_portfolio_snapshot("2026-06-12", _d, _h)
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,ticker,action,quantity) "
                  "VALUES('2026-06-01','CASH','BUY',1000.0)")
    out = compute_exposure()           # DB 경로 — 총 $10,000
    assert out["cash_pct"] == 10.0     # 현금 10%
    assert out["cash_usd"] == 1000.0
    assert out["equity_beta"] == round(0.9 * 2.0, 2)   # QLD 90%로 희석


def test_exposure_cash_pct_injection():
    """weights 주입 경로 — cash_pct 파라미터로 탄약 가산."""
    out = compute_exposure({"QLD": 50.0, "SGOV": 10.0}, cash_pct=5.0)
    assert out["cash_pct"] == 15.0     # SGOV 10 + 현금 5


# ── Phase 20-③ 동적 노출 ────────────────────────────────────────────────

def _bdays(n):
    from datetime import date, timedelta
    out, d = [], date.today()
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return list(reversed(out))


def test_realized_beta_2x_fleet(temp_db):
    """함대 일수익 = SPY×2 시딩 → 실현 β ≈ 2.0."""
    from analyzers.exposure import realized_beta_63d
    days = _bdays(70)
    spy, ret = 100.0, []
    with temp_db.conn() as c:
        for i, d in enumerate(days):
            r = 0.01 if i % 2 == 0 else -0.008
            spy *= (1 + r)
            c.execute("INSERT OR REPLACE INTO portfolio_etf(date,ticker,price) "
                      "VALUES(?,?,?)", (d, "SPY", round(spy, 4)))
            if i > 0:
                c.execute(
                    "INSERT OR REPLACE INTO portfolio_daily_state"
                    "(date,ticker,weight_pct,daily_ret_pct,market_value_usd) "
                    "VALUES(?,?,?,?,?)",
                    (d, "QLD", 100.0, round(r * 2 * 100, 4), 10000.0))
    out = realized_beta_63d()
    assert out["available"] is True, out
    assert abs(out["beta"] - 2.0) < 0.05, out


def test_realized_beta_insufficient(temp_db):
    from analyzers.exposure import realized_beta_63d
    out = realized_beta_63d()
    assert out["available"] is False


def test_defensive_role_drift(temp_db):
    """KMLM corr_63d 0.7 → 역할 이탈 / EDV -0.4 → 정상."""
    from analyzers.exposure import defensive_role_drift
    from datetime import date
    with temp_db.conn() as c:
        c.execute("INSERT OR REPLACE INTO portfolio_etf(date,ticker,price,corr_63d) "
                  "VALUES(?,?,?,?)", (date.today().isoformat(), "KMLM", 28.0, 0.70))
        c.execute("INSERT OR REPLACE INTO portfolio_etf(date,ticker,price,corr_63d) "
                  "VALUES(?,?,?,?)", (date.today().isoformat(), "EDV", 64.0, -0.40))
    out = {d["ticker"]: d for d in defensive_role_drift()}
    assert out["KMLM"]["drift"] is True
    assert out["EDV"]["drift"] is False


# ── §5 환율 구간 매핑 ───────────────────────────────────────────────────

def test_fx_zone_bands():
    assert "정상" in fx_zone(0.0)[1]
    assert "분할 환전" in fx_zone(1.7)[1]
    assert "과약세" in fx_zone(2.3)[1]
    assert "환전 유리" in fx_zone(-1.2)[1]
    assert "데이터 없음" in fx_zone(None)[1]
