# ══════════════════════════════════════════════════════════════════════
# tests/test_phase19_info.py — Phase 19-⑤ 정보성 묶음
#   b. Crisis Type 경계 불안정 캡션 / d. 룰 발동 통계
# temp_db 시딩 (외부 API 무관).
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

from analyzers import regime
from analyzers.snapshot_engine import compute_rule_activation_stats


# ── ⑤b Crisis Type 경계 불안정 (분류·행동 무변경) ───────────────────────

def test_crisis_boundary_alert_near_threshold(temp_db):
    """SPY MDD -9.0% — Type1 경계(-10%)와 1.0%p → 불안정 표기."""
    temp_db.add_etf_prices("SPY", [100, 91])    # mdd -9%
    temp_db.add_etf_prices("IWM", [100, 95])    # mdd -5% (경계 밖)
    temp_db.add_indicator("QQQ_SPY_30D_CHANGE", -1.0)
    out = regime._classify_crisis_type(-0.12)
    assert out["boundary_alert"] is True, out
    assert any("SPY" in d for d in out["boundary_detail"])
    # 분류 자체는 기존 하드 룰 그대로 (Type3 — Type1/2 미충족)
    assert out["type"] == "Type3_Mixed"


def test_crisis_boundary_quiet_when_far(temp_db):
    """경계에서 충분히 먼 값 → 불안정 표기 없음."""
    temp_db.add_etf_prices("SPY", [100, 80])    # -20% (경계 -10%에서 멀다)
    temp_db.add_etf_prices("IWM", [100, 80])
    temp_db.add_indicator("QQQ_SPY_30D_CHANGE", -8.0)
    out = regime._classify_crisis_type(-0.25)
    assert out["type"] == "Type1_Systemic"
    assert out["boundary_alert"] is False, out


def test_crisis_no_boundary_keys_when_not_triggered(temp_db):
    """미격발(QQQ MDD>-10%) 반환엔 boundary 키 없음 — 캡션 미표시 경로."""
    out = regime._classify_crisis_type(-0.05)
    assert out["type"] is None
    assert not out.get("boundary_alert")


# ── ⑤d 룰 발동 통계 (분기 감사 재료) ────────────────────────────────────

def _seed_hyst_days(temp_db, indicator, states_oldest_first):
    base = date.today() - timedelta(days=len(states_oldest_first) - 1)
    with temp_db.conn() as c:
        for i, s in enumerate(states_oldest_first):
            c.execute(
                "INSERT OR REPLACE INTO hysteresis_state(date,indicator,state) "
                "VALUES(?,?,?)",
                ((base + timedelta(days=i)).isoformat(), indicator, s))


def test_rule_activation_stats(temp_db):
    """ACTIVE 일수 + INACTIVE→ACTIVE 전환 횟수 집계."""
    _seed_hyst_days(temp_db, "WHIPSAW_FILTER",
                    ["INACTIVE", "ACTIVE", "ACTIVE", "INACTIVE", "ACTIVE"])
    _seed_hyst_days(temp_db, "HOURGLASS", ["INACTIVE"] * 5)
    start = (date.today() - timedelta(days=10)).isoformat()
    out = compute_rule_activation_stats(start, date.today().isoformat())
    assert out["available"] is True
    ws = next(r for r in out["rules"] if r["rule"] == "WHIPSAW_FILTER")
    assert ws["active_days"] == 3
    assert ws["activations"] == 2          # INACTIVE→ACTIVE 2회
    hg = next(r for r in out["rules"] if r["rule"] == "HOURGLASS")
    assert hg["active_days"] == 0


def test_rule_activation_empty(temp_db):
    out = compute_rule_activation_stats("2026-01-01", "2026-03-31")
    assert out["available"] is False
