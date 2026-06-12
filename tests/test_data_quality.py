# ══════════════════════════════════════════════════════════════════════
# tests/test_data_quality.py — Phase 19-① 데이터 신뢰도 게이트
# temp_db 시딩 (외부 API 무관).
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

from analyzers import regime


def _bd_ago(n: int) -> str:
    """n 영업일 전 날짜."""
    d = date.today()
    while n > 0:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d.isoformat()


def _seed_all_fresh(temp_db):
    """critical + core 전부 오늘자 시딩."""
    for kw in ("VIX", "MOVE", "SKEW", "HY_SPREAD", "PC_EQUITY",
               "SAHM_RULE", "ICSA"):
        temp_db.add_indicator(kw, 1.0)
    with temp_db.conn() as c:
        c.execute("INSERT OR REPLACE INTO portfolio_etf(date,ticker,price) "
                  "VALUES(?,?,?)", (date.today().isoformat(), "QQQ", 100.0))


def test_dq_ok_when_fresh(temp_db):
    _seed_all_fresh(temp_db)
    out = regime._assess_data_quality()
    assert out["level"] == "ok", out


def test_dq_blocked_when_price_stale(temp_db):
    """VIX 가 4영업일 전 → critical stale → blocked."""
    _seed_all_fresh(temp_db)
    with temp_db.conn() as c:
        c.execute("DELETE FROM market_indicators WHERE keyword='VIX'")
    temp_db.add_indicator("VIX", 18.0, _bd_ago(4))
    out = regime._assess_data_quality()
    assert out["level"] == "blocked", out
    assert any("VIX" in s for s in out["stale_critical"])


def test_dq_degraded_one_core_stale(temp_db):
    """SAHM 50영업일 전 → core 1개 stale → degraded."""
    _seed_all_fresh(temp_db)
    with temp_db.conn() as c:
        c.execute("DELETE FROM market_indicators WHERE keyword='SAHM_RULE'")
    temp_db.add_indicator("SAHM_RULE", 0.1, _bd_ago(50))
    out = regime._assess_data_quality()
    assert out["level"] == "degraded", out


def test_dq_hold_new_buys_two_core_stale(temp_db):
    """SAHM + ICSA stale → core 2개 → hold_new_buys."""
    _seed_all_fresh(temp_db)
    with temp_db.conn() as c:
        c.execute("DELETE FROM market_indicators "
                  "WHERE keyword IN ('SAHM_RULE','ICSA')")
    temp_db.add_indicator("SAHM_RULE", 0.1, _bd_ago(50))
    temp_db.add_indicator("ICSA", 220_000, _bd_ago(20))
    out = regime._assess_data_quality()
    assert out["level"] == "hold_new_buys", out


def test_dq_missing_counts_as_stale(temp_db):
    """빈 DB → critical 없음 → blocked (신호 부재도 신뢰 불가)."""
    out = regime._assess_data_quality()
    assert out["level"] == "blocked"
    assert any("없음" in s for s in out["stale_critical"])


def test_business_age():
    assert regime._business_age(date.today().isoformat()) == 0
    assert regime._business_age(None) is None
    assert regime._business_age(_bd_ago(3)) == 3
