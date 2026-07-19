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


def test_rule_activation_monthly_axis(temp_db):
    """PHASE30-T3 — 월별 축: 전환은 전환일의 월 귀속, 월 걸침 지속은 미중복."""
    with temp_db.conn() as c:
        for d, s in [("2026-04-29", "INACTIVE"), ("2026-04-30", "ACTIVE"),
                     ("2026-05-01", "ACTIVE"),   ("2026-05-02", "INACTIVE"),
                     ("2026-05-03", "ACTIVE")]:
            c.execute(
                "INSERT OR REPLACE INTO hysteresis_state(date,indicator,state) "
                "VALUES(?,?,?)", (d, "WHIPSAW_FILTER", s))
        c.execute("INSERT INTO regime_log(date, panic_release) "
                  "VALUES('2026-05-03', 1)")
    out = compute_rule_activation_stats("2026-04-01", "2026-05-31")
    months = {m["month"]: m for m in out["monthly"]}
    assert months["2026-04"] == {"month": "2026-04", "activations": 1,
                                  "active_days": 1, "phase13_days": 0}
    # 5/01 은 4/30 ACTIVE 의 지속(전환 아님), 5/03 재전환 1회
    assert months["2026-05"]["activations"] == 1
    assert months["2026-05"]["active_days"] == 2
    assert months["2026-05"]["phase13_days"] == 1
    # 기존 per-rule 집계 회귀 없음
    ws = next(r for r in out["rules"] if r["rule"] == "WHIPSAW_FILTER")
    assert ws["activations"] == 2 and ws["active_days"] == 3


# ── Phase 20-② 스마트 적립 관찰 로그 ────────────────────────────────────

def test_smart_split_log_and_observation(temp_db):
    from database import save_smart_split_log
    from analyzers.snapshot_engine import compute_smart_split_observation
    base = {"available": True, "rank1": {"ticker": "AVUV"},
            "rank2": {"ticker": "EDV"}}
    prev = {"available": True,
            "rank1": {"ticker": "AVUV", "pct": 0.45},
            "rank2": {"ticker": "KMLM", "pct": 0.55, "corr_with_rank1": 0.1},
            "differs_from_current": True, "note": "2위 상이"}
    save_smart_split_log("2026-06-10", base, prev)
    prev2 = dict(prev, differs_from_current=False,
                 rank2={"ticker": "EDV", "pct": 0.55, "corr_with_rank1": 0.2})
    save_smart_split_log("2026-06-11", base, prev2)
    out = compute_smart_split_observation("2026-06-01", "2026-06-30")
    assert out["available"] is True
    assert out["n_days"] == 2
    assert out["differ_pct"] == 50.0
    assert out["avg_smart_w1"] == 0.45


def test_smart_split_log_skips_unavailable(temp_db):
    from database import save_smart_split_log
    from analyzers.snapshot_engine import compute_smart_split_observation
    save_smart_split_log("2026-06-10", {"available": False},
                          {"available": False})
    assert compute_smart_split_observation(
        "2026-06-01", "2026-06-30")["available"] is False


# ── 거품 Z 정식/일별 분리 (v2026.06.13 정합 수정) ──────────────────────

def test_official_bubble_used_for_rule(temp_db):
    """정식(매월 1일) 값이 있으면 일별 대신 룰 기준으로 사용 — 옵션 D 의도."""
    with temp_db.conn() as c:
        c.execute("INSERT INTO period_snapshot"
                  "(date, bubble_z, bubble_tier, bubble_qld_max) "
                  "VALUES('2026-06-01', 0.322, '정상', 0.40)")
    daily = {"tier": "주의", "qld_max": 0.38, "composite": 0.554}
    out = regime._get_official_bubble(fallback=daily)
    assert out["stage"] == "official"
    assert out["tier"] == "정상"
    assert out["qld_max"] == 0.40          # 일별 38% 가 아닌 정식 40%


def test_official_bubble_fallback_when_no_series(temp_db):
    """정식 시계열 없으면 일별 폴백 — 기존 동작과 동일 (회귀 없음)."""
    daily = {"tier": "주의", "qld_max": 0.38, "composite": 0.554}
    out = regime._get_official_bubble(fallback=daily)
    assert out["qld_max"] == 0.38
    assert "daily_fallback" in out["source"]
