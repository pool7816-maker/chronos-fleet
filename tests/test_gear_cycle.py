# ══════════════════════════════════════════════════════════════════════
# tests/test_gear_cycle.py — v2026.06.13 gear_state 사이클 경계
# 4월 딥바이 완료 → 6월 반격에서 main_qld 부활하던 문제 + 새 위기에서
# 낡은 이력으로 격발 사다리를 건너뛰는 위험 방지.
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

from analyzers import regime


def _d(days_ago: int) -> str:
    return (date.today() - timedelta(days=days_ago)).isoformat()


def _seed_regime_mdd(temp_db, rows):
    """regime_log (date, qqq_mdd) 시딩."""
    with temp_db.conn() as c:
        for d, mdd in rows:
            c.execute("INSERT OR REPLACE INTO regime_log(date, qqq_mdd) "
                      "VALUES(?,?)", (d, mdd))


def _seed_main_qld_exec(temp_db, date_str):
    with temp_db.conn() as c:
        c.execute("INSERT INTO action_log(date,suggested_action,executed,memo) "
                  "VALUES(?,?,1,?)",
                  (date_str, "BUY QLD", "🟢 본대 2차 격발 [main_qld]"))


def _make_counterattack(temp_db, mdd_pct=-3.0):
    """반격 국면 조건: VIX<20 + 20/60일선 위 + VIX 히스테리시스 ACTIVE."""
    temp_db.add_indicator("VIX", 18.5)
    temp_db.set_hysteresis("VIX", "ACTIVE", triggered_days_ago=10)
    with temp_db.conn() as c:
        c.execute("INSERT OR REPLACE INTO portfolio_etf"
                  "(date,ticker,price,mdd_52w,sma20_st,sma60_st) "
                  "VALUES(?,?,?,?,?,?)",
                  (date.today().isoformat(), "QQQ", 100.0, mdd_pct,
                   "✅ 추세 유지", "✅ 추세 유지"))


def test_gear_holds_in_recent_counterattack(temp_db):
    """정당 케이스: 위기(≤-10%)가 5일 전 → 반격 중 main_qld 유지."""
    _seed_regime_mdd(temp_db, [(_d(20), -0.02), (_d(10), -0.12), (_d(5), -0.11)])
    _seed_main_qld_exec(temp_db, _d(8))      # 위기 스트릭 중 집행
    _make_counterattack(temp_db)
    assert regime._get_gear_state() == "main_qld"


def test_gear_expires_after_grace(temp_db):
    """v2026.06.13 핵심: 마지막 위기 60일 전 → 반격이어도 standby
    (두 달 전 완료 사이클 부활 금지 — 2026-06-13 화면 케이스)."""
    _seed_regime_mdd(temp_db, [(_d(70), -0.02), (_d(60), -0.15)])
    _seed_main_qld_exec(temp_db, _d(58))
    _make_counterattack(temp_db)
    assert regime._get_gear_state() == "standby"


def test_gear_standby_without_counterattack(temp_db):
    """반격 아님(평시 cruise) → 기존대로 standby 리셋."""
    _seed_regime_mdd(temp_db, [(_d(10), -0.12), (_d(5), -0.11)])
    _seed_main_qld_exec(temp_db, _d(8))
    temp_db.add_indicator("VIX", 18.5)       # 히스테리시스 INACTIVE → 반격 불성립
    temp_db.set_qqq_mdd(-3.0)
    assert regime._get_gear_state() == "standby"


def test_gear_fresh_crisis_excludes_old_cycle(temp_db):
    """새 위기 1일차(오늘 regime_log 미저장): 60일 전 사이클의 main_qld
    이력을 제외 → 격발 사다리 처음부터 (standby)."""
    _seed_regime_mdd(temp_db, [(_d(70), -0.02), (_d(60), -0.15)])
    _seed_main_qld_exec(temp_db, _d(58))
    temp_db.set_qqq_mdd(-12.0)               # 현재 MDD -12% (새 위기)
    assert regime._get_gear_state() == "standby"


def test_gear_ongoing_crisis_keeps_current_cycle(temp_db):
    """진행 중 위기: 현 스트릭 내 집행 기록은 유지 (main_qld)."""
    _seed_regime_mdd(temp_db, [(_d(10), -0.02), (_d(5), -0.12), (_d(1), -0.13)])
    _seed_main_qld_exec(temp_db, _d(3))
    temp_db.set_qqq_mdd(-13.0)
    assert regime._get_gear_state() == "main_qld"
