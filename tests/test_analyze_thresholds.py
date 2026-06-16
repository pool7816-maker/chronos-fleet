# ══════════════════════════════════════════════════════════════════════
# tests/test_analyze_thresholds.py — 고정 임계 분석 도구 순수 함수 회귀
# (DB/네트워크 무관 — pytest -m "not live_api" 대상)
# ══════════════════════════════════════════════════════════════════════

import analyze_thresholds as at


def test_percentile_interpolation():
    s = [0.0, 10.0, 20.0, 30.0, 40.0]
    assert at.percentile(s, 0) == 0.0
    assert at.percentile(s, 50) == 20.0
    assert at.percentile(s, 100) == 40.0
    assert at.percentile(s, 25) == 10.0
    assert at.percentile([], 50) is None
    assert at.percentile([7.0], 90) == 7.0


def test_alarm_fraction_above():
    """direction above: enter 130/145 → 값 ≥ 130 이면 경보."""
    tiers = [{"label": "🔴", "enter": 145}, {"label": "🟡", "enter": 130}]
    vals = [120, 125, 130, 150, 160]   # 3/5 ≥ 130
    assert at.alarm_fraction(vals, tiers, "above") == 60.0


def test_alarm_fraction_below():
    """direction below(UMCSENT 류): enter 55/60 → 값 ≤ 60 이면 경보."""
    tiers = [{"label": "🔴", "enter": 55}, {"label": "🟡", "enter": 60}]
    vals = [49, 58, 62, 70]            # 2/4 ≤ 60
    assert at.alarm_fraction(vals, tiers, "below") == 50.0


def test_propose_adaptive_above_orders_high():
    s = sorted([float(x) for x in range(0, 101)])   # 0..100
    a = at.propose_adaptive(s, "above")
    # 위험(p93) > 주의(p80) > 해제선들
    assert a["위험_enter"] > a["주의_enter"]
    assert a["위험_enter"] > a["위험_exit"]
    assert a["주의_enter"] > a["주의_exit"]


def test_propose_adaptive_below_orders_low():
    s = sorted([float(x) for x in range(0, 101)])
    a = at.propose_adaptive(s, "below")
    # below: 위험(p7) < 주의(p20)
    assert a["위험_enter"] < a["주의_enter"]
    assert a["위험_enter"] < a["위험_exit"]


def test_keep_fixed_set_covers_physical():
    """물리적 절대 지표는 고정유지 집합에 — 적응형 normalize 금지(개구리 삶기)."""
    for kw in ("SAHM_RULE", "HY_SPREAD", "VIX", "STLFSI4"):
        assert kw in at._KEEP_FIXED


def test_summarize_distribution():
    d = at.summarize_distribution([float(x) for x in range(0, 11)])
    assert d["n"] == 11 and d["min"] == 0.0 and d["max"] == 10.0
    assert d["p50"] == 5.0
