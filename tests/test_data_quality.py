# ══════════════════════════════════════════════════════════════════════
# tests/test_data_quality.py — Phase 19-① 데이터 신뢰도 게이트
# temp_db 시딩 (외부 API 무관).
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

import pytest

from analyzers import regime
import database as db


def _bd_ago(n: int) -> str:
    """regime._business_age 기준으로 정확히 n 영업일 경과한 날짜.

    주말의 ``date.today()`` 자체를 1일처럼 건너뛰면 토요일 실행에서
    `_bd_ago(4)`가 실제 판정상 3영업일이 되는 경계 오류가 생긴다.
    """
    d = date.today()
    elapsed = 0
    while elapsed < n:
        d -= timedelta(days=1)
        # production age는 관측일 다음 날부터 오늘까지를 센다.
        if (d + timedelta(days=1)).weekday() < 5:
            elapsed += 1
    return d.isoformat()


def _seed_all_fresh(temp_db):
    """critical + core 전부 오늘자 시딩."""
    for kw in ("VIX", "MOVE", "VIX3M", "SKEW", "HY_SPREAD", "PC_EQUITY",
               "SAHM_RULE", "ICSA"):       # VIX3M: v2026.06.25 critical 편입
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


def test_dq_uses_lineage_observation_date_over_materialization_date(temp_db):
    """오늘 저장했어도 실제 원천 관측일이 오래됐으면 critical blocked."""
    _seed_all_fresh(temp_db)
    today = date.today().isoformat()
    with temp_db.conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO indicator_meta"
            "(date,keyword,source,source_series,observation_date,"
            "retrieved_at,run_id,fetch_status) VALUES(?,?,?,?,?,?,?,?)",
            (today, "MOVE", "yahoo", "^MOVE", _bd_ago(4),
             f"{today}T15:00:00+09:00", "test-run", "ok"),
        )
    out = regime._assess_data_quality()
    assert out["level"] == "blocked", out
    assert any("MOVE" in s and "4일" in s for s in out["stale_critical"]), out


def test_dq_fails_closed_when_latest_action_input_loses_lineage(temp_db):
    """Phase 32 DB에서 out-of-band rewrite로 meta가 지워지면 오늘 행도 stale다."""
    today = date.today().isoformat()
    keywords = (
        "VIX", "MOVE", "VIX3M", "SKEW", "HY_SPREAD", "PC_EQUITY",
        "SAHM_RULE", "ICSA",
    )
    db.save_market_indicator_rows(
        [(today, keyword, 1.0) for keyword in keywords],
        lineage={
            keyword: {
                "source": "test",
                "observation_date": today,
                "fetch_status": "ok",
            }
            for keyword in keywords
        },
        run_id="lineage-active",
    )
    with temp_db.conn() as con:
        con.execute(
            "INSERT OR REPLACE INTO portfolio_etf(date,ticker,price) VALUES(?,?,?)",
            (today, "QQQ", 100.0),
        )
        con.execute(
            "INSERT OR REPLACE INTO market_indicators(date,keyword,value) "
            "VALUES(?,?,?)",
            (today, "VIX", 19.0),
        )
        assert con.execute(
            "SELECT COUNT(*) FROM indicator_meta WHERE date=? AND keyword='VIX'",
            (today,),
        ).fetchone()[0] == 0

    out = regime._assess_data_quality()
    assert out["level"] == "blocked", out
    assert any("VIX(없음)" in item for item in out["stale_critical"]), out


@pytest.mark.parametrize(
    ("meta_update",),
    [
        (("observation_date", lambda: (db.kst_today() + timedelta(days=1)).isoformat()),),
        (("fetch_status", lambda: "failed"),),
        (("source", lambda: "unknown"),),
    ],
)
def test_dq_fails_closed_on_untrusted_latest_lineage(temp_db, meta_update):
    today = db.kst_today().isoformat()
    keywords = (
        "VIX", "MOVE", "VIX3M", "SKEW", "HY_SPREAD", "PC_EQUITY",
        "SAHM_RULE", "ICSA",
    )
    db.save_market_indicator_rows(
        [(today, keyword, 1.0) for keyword in keywords],
        lineage={
            keyword: {
                "source": "test",
                "observation_date": today,
                "fetch_status": "ok",
            }
            for keyword in keywords
        },
        run_id="lineage-trust",
    )
    with temp_db.conn() as con:
        con.execute(
            "INSERT OR REPLACE INTO portfolio_etf(date,ticker,price,price_asof) "
            "VALUES(?,?,?,?)", (today, "QQQ", 100.0, today),
        )
        column, value_factory = meta_update
        con.execute(
            f"UPDATE indicator_meta SET {column}=? "
            "WHERE date=? AND keyword='VIX'",
            (value_factory(), today),
        )

    out = regime._assess_data_quality()
    assert out["level"] == "blocked", out
    assert any("VIX(없음)" in item for item in out["stale_critical"]), out


def test_dq_degraded_one_core_stale(temp_db):
    """SAHM 51영업일 전 → 월간 발표 유예 50일 초과 → degraded."""
    _seed_all_fresh(temp_db)
    with temp_db.conn() as c:
        c.execute("DELETE FROM market_indicators WHERE keyword='SAHM_RULE'")
    temp_db.add_indicator("SAHM_RULE", 0.1, _bd_ago(51))
    out = regime._assess_data_quality()
    assert out["level"] == "degraded", out


def test_dq_hold_new_buys_two_core_stale(temp_db):
    """SAHM + ICSA stale → core 2개 → hold_new_buys."""
    _seed_all_fresh(temp_db)
    with temp_db.conn() as c:
        c.execute("DELETE FROM market_indicators "
                  "WHERE keyword IN ('SAHM_RULE','ICSA')")
    temp_db.add_indicator("SAHM_RULE", 0.1, _bd_ago(51))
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
    # _bd_ago(3)=3영업일 전. 오늘이 주말이면 오늘은 미카운트라 2가 될 수 있음.
    assert regime._business_age(_bd_ago(3)) in (2, 3)


@pytest.mark.parametrize("decision_at,observed,completed,age,blocked", [
    ("2026-09-08T00:30:00+09:00", "2026-09-04", "2026-09-04", 0, False),
    ("2026-09-09T14:00:00+09:00", "2026-09-04", "2026-09-08", 1, False),
    ("2026-09-10T04:59:00+09:00", "2026-09-04", "2026-09-08", 1, False),
    ("2026-09-10T05:01:00+09:00", "2026-09-04", "2026-09-09", 2, False),
    ("2026-09-12T06:00:00+09:00", "2026-09-04", "2026-09-11", 4, True),
    ("2026-11-27T03:00:00+09:00", "2026-11-25", "2026-11-25", 0, False),
    ("2026-11-28T02:59:00+09:00", "2026-11-25", "2026-11-25", 0, False),
    ("2026-11-28T03:01:00+09:00", "2026-11-25", "2026-11-27", 1, False),
    ("2026-09-09T14:00:00+09:00", "2026-09-10", "2026-09-08", None, True),
    ("2026-09-09T14:00:00+09:00", "invalid", "2026-09-08", None, True),
])
def test_qqq_quality_uses_completed_market_sessions(
    temp_db, monkeypatch, decision_at, observed, completed, age, blocked,
):
    today = date.fromisoformat(decision_at[:10])
    monkeypatch.setattr(regime, "kst_today", lambda: today)
    for kw in ("VIX", "MOVE", "VIX3M", "SKEW", "HY_SPREAD", "PC_EQUITY",
               "SAHM_RULE", "ICSA"):
        temp_db.add_indicator(kw, 1.0, today.isoformat())
    with temp_db.conn() as conn:
        conn.execute(
            "INSERT INTO portfolio_etf(date,ticker,price,price_asof) VALUES(?,?,?,?)",
            (today.isoformat(), "QQQ", 100.0, observed),
        )
    out = regime._assess_data_quality(decision_at=decision_at)
    assert out["detail"]["QQQ_PRICE"] == age
    assert (out["level"] == "blocked") is blocked
    assert out["price_freshness"]["QQQ_PRICE"] == {
        "observation_date": observed,
        "age_sessions": age,
        "max_age_sessions": 2,
        "decision_generated_at": decision_at,
        "latest_completed_session_date": completed,
        "calendar": "XNYS_COMPLETED_SESSIONS",
    }
    with temp_db.conn() as conn:
        assert conn.execute("SELECT price_asof FROM portfolio_etf WHERE ticker='QQQ'").fetchone()[0] == observed
    if age and blocked:
        assert f"QQQ_PRICE({age}완료 거래세션)" in out["stale_critical"]


# ── v2026.06.13 값 정체(flatline) 감지 — MOVE 사건 ─────────────────────

def _seed_flat(temp_db, keyword, value, n_bdays):
    """keyword 를 최근 n영업일 동일값으로 시딩."""
    from datetime import timedelta
    d, placed = date.today(), 0
    with temp_db.conn() as c:
        while placed < n_bdays:
            if d.weekday() < 5:
                c.execute("INSERT OR REPLACE INTO market_indicators"
                          "(date,keyword,value) VALUES(?,?,?)",
                          (d.isoformat(), keyword, value))
                placed += 1
            d -= timedelta(days=1)


def test_flatline_move_detected(temp_db):
    """MOVE 가 4영업일 연속 69.45 고정 → 정체 감지 (날짜는 신선).
    v2026.06.25: MOVE 는 critical-tier → 동결은 blocked 격상(날짜게이트 무력화 사각지대)."""
    _seed_all_fresh(temp_db)
    _seed_flat(temp_db, "MOVE", 69.45, 4)
    out = regime._assess_data_quality()
    assert any("MOVE" in s and "정체" in s for s in out["flatlined"]), out
    assert out["level"] == "blocked"
    assert any("MOVE" in s and "정체" in s for s in out["stale_critical"]), out


def test_flatline_normal_when_varying(temp_db):
    """MOVE 가 매일 변동 → 정체 아님."""
    from datetime import timedelta
    _seed_all_fresh(temp_db)
    d, vals, placed = date.today(), [69.4, 70.1, 68.9, 71.2], 0
    with temp_db.conn() as c:
        i = 0
        while i < 4:
            if d.weekday() < 5:
                c.execute("INSERT OR REPLACE INTO market_indicators"
                          "(date,keyword,value) VALUES(?,?,?)",
                          (d.isoformat(), "MOVE", vals[i]))
                i += 1
            d -= timedelta(days=1)
    out = regime._assess_data_quality()
    assert not any("MOVE" in s for s in out["flatlined"]), out


def test_flatline_excludes_weekly_indicators(temp_db):
    """ICSA(주간) 같은 값 복제는 정체 감시 대상 아님 (flatline_watch 한정)."""
    _seed_all_fresh(temp_db)
    _seed_flat(temp_db, "ICSA", 229000, 4)
    out = regime._assess_data_quality()
    assert not any("ICSA" in s for s in out.get("flatlined", []))


# ── v2026.06.25 VIX3M critical 편입 + critical flatline→blocked 격상 ──────
def test_vix3m_date_stale_blocked(temp_db):
    """VIX3M(^독점지수 — MOVE 동일 stale 클래스) 날짜 stale → blocked."""
    _seed_all_fresh(temp_db)
    with temp_db.conn() as c:
        c.execute("DELETE FROM market_indicators WHERE keyword='VIX3M'")
    temp_db.add_indicator("VIX3M", 16.5, _bd_ago(4))   # 4영업일 전(>2) → stale
    out = regime._assess_data_quality()
    assert out["level"] == "blocked", out
    assert any("VIX3M" in s for s in out["stale_critical"]), out


def test_vix3m_flatline_blocked(temp_db):
    """VIX3M 값 4영업일 동결 → critical-tier flatline → blocked."""
    _seed_all_fresh(temp_db)
    _seed_flat(temp_db, "VIX3M", 16.5, 4)
    out = regime._assess_data_quality()
    assert any("VIX3M" in s and "정체" in s for s in out["flatlined"]), out
    assert out["level"] == "blocked", out
    assert any("VIX3M" in s for s in out["stale_critical"]), out


def test_pc_equity_flatline_degraded_not_blocked(temp_db):
    """PC_EQUITY(core·CBOE 스크랩) 값 동결 → degraded(blocked 아님 — critical 아님)."""
    _seed_all_fresh(temp_db)
    _seed_flat(temp_db, "PC_EQUITY", 0.62, 4)
    out = regime._assess_data_quality()
    assert any("PC_EQUITY" in s and "정체" in s for s in out["flatlined"]), out
    assert any("PC_EQUITY" in s for s in out["stale_core"]), out
    assert not any("PC_EQUITY" in s for s in out["stale_critical"]), out
    assert out["level"] in ("degraded", "hold_new_buys"), out
