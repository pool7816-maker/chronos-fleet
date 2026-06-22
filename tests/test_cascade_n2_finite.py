# ══════════════════════════════════════════════════════════════════════
# tests/test_cascade_n2_finite.py — Cascade 내성 N2
#
# 발행측 차단(save_period_snapshot) + 누적 집계 read 격리(_safe_avg/_max) +
# 함대 complete-day 정책(_aggregate_fleet_state). NaN/inf 가 1차 피드(period_snapshot)에
# 들어가 매일 누적되며 자기증식하던 경로를 발행·집계 양쪽에서 차단.
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

import database
from analyzers.snapshot_engine import _safe_avg, _safe_max, _aggregate_fleet_state


# ── N2-a 발행측 차단 ───────────────────────────────────────────
def test_save_period_snapshot_blocks_nonfinite_coord(temp_db):
    """좌표 핵심(growth/inflation)이 비유한이면 저장 보류(기존 행 보존)."""
    assert database.save_period_snapshot(
        "2026-06-01", {"growth": float("inf"), "inflation": 0.5}) is False
    assert database.save_period_snapshot(
        "2026-06-01", {"growth": 0.5, "inflation": float("nan")}) is False
    # 정상 좌표는 저장됨
    assert database.save_period_snapshot(
        "2026-06-01", {"growth": 0.5, "inflation": -0.3}) is True


def test_save_period_snapshot_degrades_aux_to_null(temp_db):
    """부수 지표(vix/bubble_z/qld_max)가 비유한이면 행은 저장하되 NULL 강등."""
    ok = database.save_period_snapshot("2026-06-02", {
        "growth": 0.5, "inflation": 0.5,
        "vix": float("inf"), "move": 90.0, "hy": float("nan"),
        "bubble_layer1": {"composite": float("inf"), "tier": "x",
                          "qld_max": float("nan")},
    })
    assert ok is True
    with temp_db.conn() as c:
        row = c.execute("SELECT vix, move, hy, bubble_z, bubble_qld_max "
                        "FROM period_snapshot WHERE date='2026-06-02'").fetchone()
    vix, move, hy, bz, qld = row
    assert vix is None and hy is None          # 비유한 → NULL
    assert bz is None and qld is None
    assert move == 90.0                        # 정상값 보존


# ── N2-c read 격리(누적 평균/최댓값) ───────────────────────────
def test_safe_avg_max_isolate_nonfinite():
    assert _safe_avg([1.0, float("inf"), 3.0]) == 2.0     # inf 무시
    assert _safe_avg([float("nan"), float("nan")]) is None
    assert _safe_max([1.0, float("nan"), 5.0]) == 5.0
    assert _safe_max([]) is None


# ── N2-c 함대 complete-day 정책 ────────────────────────────────
def _add_state(temp_db, d, rows):
    temp_db.add_daily_state(d, rows)


def test_aggregate_excludes_incomplete_day(temp_db):
    """그날 한 종목이라도 비유한 mv 면 그 날짜 전체 제외(과소계상 차단)."""
    d1 = (date.today() - timedelta(days=2)).isoformat()
    d2 = (date.today() - timedelta(days=1)).isoformat()
    _add_state(temp_db, d1, [
        {"ticker": "QLD", "market_value_usd": 100.0, "weight_pct": 60.0},
        {"ticker": "GLD", "market_value_usd": 50.0, "weight_pct": 40.0},
    ])
    _add_state(temp_db, d2, [
        {"ticker": "QLD", "market_value_usd": float("inf"), "weight_pct": 60.0},
        {"ticker": "GLD", "market_value_usd": 55.0, "weight_pct": 40.0},
    ])
    fs = _aggregate_fleet_state(d1, d2)
    # d2 는 통째 제외 → complete day 는 d1(=150) 하나
    assert fs["n_days"] == 1
    assert fs["total_value_start"] == 150.0
    assert fs["total_value_end"] == 150.0           # 95(부분합) 아님
    assert d2 in fs["excluded_days"]
    assert any(r["ticker"] == "QLD" and r["date"] == d2 for r in fs["invalid_rows"])


def test_aggregate_all_complete_unchanged(temp_db):
    """정상 데이터는 동작 불변 — 총평가·excluded 빈 리스트."""
    d1 = (date.today() - timedelta(days=2)).isoformat()
    d2 = (date.today() - timedelta(days=1)).isoformat()
    _add_state(temp_db, d1, [{"ticker": "QLD", "market_value_usd": 100.0, "weight_pct": 100.0}])
    _add_state(temp_db, d2, [{"ticker": "QLD", "market_value_usd": 110.0, "weight_pct": 100.0}])
    fs = _aggregate_fleet_state(d1, d2)
    assert fs["n_days"] == 2
    assert fs["total_value_start"] == 100.0 and fs["total_value_end"] == 110.0
    assert fs["excluded_days"] == [] and fs["invalid_rows"] == []
