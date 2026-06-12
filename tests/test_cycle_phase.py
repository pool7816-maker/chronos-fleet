# ══════════════════════════════════════════════════════════════════════
# tests/test_cycle_phase.py — Phase 18-③ 경기 사이클 국면 라벨러
# temp_db 시딩 (외부 API 무관).
# ══════════════════════════════════════════════════════════════════════

from analyzers import cycle_phase


def _seed_monthly(temp_db, keyword, values_oldest_first, end="2026-06"):
    """월간 시계열 시딩 — values[-1]이 최신(end 월). 관측일 = 매월 1일."""
    y, m = int(end[:4]), int(end[5:7])
    months = []
    for _ in values_oldest_first:
        months.append(f"{y:04d}-{m:02d}-01")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    months.reverse()
    for d, v in zip(months, values_oldest_first):
        temp_db.add_indicator(keyword, v, d)


UP   = [1, 1, 1, 10, 10, 10]      # 직전 3M 평균 1 → 최근 3M 평균 10
DOWN = [10, 10, 10, 1, 1, 1]
FLAT = [5, 5, 5, 5, 5, 5]


# ── _trend ──────────────────────────────────────────────────────────────

def test_trend_up_down_flat(temp_db):
    _seed_monthly(temp_db, "T_UP", UP)
    _seed_monthly(temp_db, "T_DN", DOWN)
    _seed_monthly(temp_db, "T_FL", FLAT)
    assert cycle_phase._trend("T_UP") == "up"
    assert cycle_phase._trend("T_DN") == "down"
    assert cycle_phase._trend("T_FL") == "flat"


def test_trend_insufficient(temp_db):
    _seed_monthly(temp_db, "T_SHORT", [1, 2, 3])
    assert cycle_phase._trend("T_SHORT") is None


# ── 축 다수결 ────────────────────────────────────────────────────────────

def test_axis_invert_unrate(temp_db):
    """후행축 실업률은 invert — 실업률 하락 = up 투표."""
    _seed_monthly(temp_db, "WAGE_YOY", UP)
    _seed_monthly(temp_db, "NFP_3M_CHG", UP)
    _seed_monthly(temp_db, "UNRATE", DOWN)   # 실업률 하락 → up
    out = cycle_phase._axis_direction("lag")
    assert out["direction"] == "up"
    assert out["votes"]["up"] == 3


def test_axis_insufficient_votes(temp_db):
    """유효 투표 2 미만 → 판정 불가 (None)."""
    _seed_monthly(temp_db, "INDPRO_YOY", FLAT)   # flat = 무투표
    out = cycle_phase._axis_direction("coin")
    assert out["direction"] is None


# ── 국면 분류 ────────────────────────────────────────────────────────────

def _seed_axes(temp_db, lead, coin, lag):
    for kw in ("CFNAI", "NY_FED_EMPIRE", "PHILLY_FED_MFG", "T10Y2Y"):
        _seed_monthly(temp_db, kw, lead)
    for kw in ("INDPRO_YOY", "RSAFS_YOY", "TCU"):
        _seed_monthly(temp_db, kw, coin)
    for kw in ("WAGE_YOY", "NFP_3M_CHG"):
        _seed_monthly(temp_db, kw, lag)
    # UNRATE 는 invert — 축 방향과 반대로 시딩
    _seed_monthly(temp_db, "UNRATE", DOWN if lag is UP else UP)


def test_phase_expansion(temp_db):
    _seed_axes(temp_db, UP, UP, UP)
    out = cycle_phase.classify_cycle_phase()
    assert out["phase"] == "성장", out


def test_phase_recession(temp_db):
    _seed_axes(temp_db, DOWN, DOWN, DOWN)
    out = cycle_phase.classify_cycle_phase()
    assert out["phase"] == "침체", out


def test_phase_recovery(temp_db):
    """선행↑ + 후행↓ = 회복 (동행 무관)."""
    _seed_axes(temp_db, UP, FLAT, DOWN)
    out = cycle_phase.classify_cycle_phase()
    assert out["phase"] == "회복", out


def test_phase_slowdown_with_stag_flag(temp_db):
    """선행↓ + 후행↑ = 둔화. 임금 YoY ≥ 4.5% → 스태그형 부기."""
    _seed_axes(temp_db, DOWN, FLAT, UP)
    # WAGE_YOY 최신값을 4.8 로 (UP 시딩의 최신값 덮어쓰기)
    temp_db.add_indicator("WAGE_YOY", 4.8, "2026-06-01")
    out = cycle_phase.classify_cycle_phase()
    assert out["phase"] == "둔화", out
    assert out["stagflation_flag"] is True
    assert "다이버전스" in out["note"]


def test_phase_mixed_when_no_data(temp_db):
    out = cycle_phase.classify_cycle_phase()
    assert out["phase"] == "혼조"
    assert "데이터 부족" in out["note"]


# ── 4분면 불일치 검출 ────────────────────────────────────────────────────

def test_quadrant_mismatch(temp_db):
    """4분면 성장+ 인데 사이클 하강 → 경보 문자열."""
    with temp_db.conn() as c:
        c.execute(
            "INSERT INTO period_snapshot(date, quadrant, growth_score) "
            "VALUES('2026-06-11', 'Q1', 1.2)")
    msg = cycle_phase.check_quadrant_mismatch("slowdown")
    assert msg and "불일치" in msg
    assert cycle_phase.check_quadrant_mismatch("expansion") is None
