# ══════════════════════════════════════════════════════════════════════
# tests/test_adaptive_hysteresis.py — v2026.06.16 적응형(롤링 분위수) 임계
#
# B1: 구조적 드리프트 지표(SKEW/TNX/UMCSENT)를 최근 3년 분위수로 판정.
#   ① _percentile 보간 ② 데이터≥252 → 분위수 tier / <252 → 고정 fallback
#   ③ 통합: 분포 중앙값 부근 값은 INACTIVE(고정이라면 상시 ACTIVE이던 회귀 해소),
#      상단(>p90)은 ACTIVE.
# (외부 API 무관 — temp_db + 순수 계산)
# ══════════════════════════════════════════════════════════════════════

from analyzers import regime

_BASE = [{"label": "🔴 위험", "enter": 145, "exit": 140},
         {"label": "🟡 주의", "enter": 130, "exit": 125}]


def test_percentile_interpolation():
    s = [0.0, 10.0, 20.0, 30.0, 40.0]
    assert regime._percentile(s, 0) == 0.0
    assert regime._percentile(s, 50) == 20.0
    assert regime._percentile(s, 100) == 40.0
    assert regime._percentile([], 50) is None
    assert regime._percentile([7.0], 90) == 7.0


def test_adaptive_fallback_when_insufficient(temp_db):
    """데이터 <252 → 고정 base_tiers 그대로 (안전 fallback)."""
    temp_db.add_series("SKEW", [150.0] * 100)   # 100개 < 252
    tiers = regime._adaptive_tiers("SKEW", "above", _BASE)
    assert tiers == _BASE


def test_adaptive_above_percentile_tiers(temp_db):
    """≥252개 → 분위수 tier: 위험(p90) > 주의(p75), exit < enter."""
    vals = [120.0 + (i % 41) for i in range(300)]   # 120~160 분포
    temp_db.add_series("SKEW", vals)
    t = regime._adaptive_tiers("SKEW", "above", _BASE)
    assert t[0]["enter"] > t[1]["enter"]            # 위험 > 주의
    assert t[0]["exit"] < t[0]["enter"]             # 히스테리시스
    assert t[1]["exit"] < t[1]["enter"]
    assert 120 <= t[1]["enter"] <= 160


def test_adaptive_below_percentile_tiers(temp_db):
    """below(UMCSENT 류): 위험(p10) < 주의(p25), exit > enter(정상 쪽)."""
    vals = [40.0 + (i % 41) for i in range(300)]    # 40~80 분포
    temp_db.add_series("UMCSENT", vals)
    t = regime._adaptive_tiers("UMCSENT", "below", _BASE)
    assert t[0]["enter"] < t[1]["enter"]            # 위험(낮음) < 주의
    assert t[0]["exit"] > t[0]["enter"]             # 히스테리시스(정상 쪽=높음)


def test_adaptive_inactive_at_median_active_at_top(temp_db):
    """핵심 회귀: 분포 중앙값 부근 SKEW → INACTIVE (고정 130/145 면 상시 ACTIVE
    이던 것). 상단(>p90) → ACTIVE."""
    vals = [float(150 + (i % 21)) for i in range(300)]   # 150~170, 중앙 ~160
    temp_db.add_series("SKEW", vals)
    tiers = regime._adaptive_tiers("SKEW", "above", _BASE)
    # 152 = 분포 하단(주의 enter p75 미만) → INACTIVE
    assert regime._judge_hysteresis("SKEW", 152.0, "above", tiers) == "INACTIVE"
    # 175 = 분포 상단(위험 enter p90 초과) → ACTIVE
    assert regime._judge_hysteresis("SKEW", 175.0, "above", tiers) == "ACTIVE"
