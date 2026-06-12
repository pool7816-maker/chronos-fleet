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
    """v2026.06.12: 달러현금(trades CASH)이 분모·탄약에 포함."""
    temp_db.add_daily_state("2026-06-12", [
        {"ticker": "QLD", "weight_pct": 100.0, "market_value_usd": 9000.0},
    ])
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


# ── §5 환율 구간 매핑 ───────────────────────────────────────────────────

def test_fx_zone_bands():
    assert "정상" in fx_zone(0.0)[1]
    assert "분할 환전" in fx_zone(1.7)[1]
    assert "과약세" in fx_zone(2.3)[1]
    assert "환전 유리" in fx_zone(-1.2)[1]
    assert "데이터 없음" in fx_zone(None)[1]
