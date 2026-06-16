# ══════════════════════════════════════════════════════════════════════
# tests/test_systemic_stress_backtest.py — Phase 22-A-② 순수 함수 회귀
# (네트워크/DB 무관 — pytest -m "not live_api")
# ══════════════════════════════════════════════════════════════════════

import backtest_systemic_stress as bt

_T = {"qqq_mdd_trigger": -0.10, "type1_spy_mdd": -0.10, "type1_iwm_mdd": -0.10}


def test_rolling_mdd():
    # 가격 100→120→90: 마지막 MDD = 90/120-1 = -0.25
    closes = [("d1", 100.0), ("d2", 120.0), ("d3", 90.0)]
    m = bt.rolling_mdd(closes, window=252)
    assert m["d2"] == 0.0                     # 신고가 → 0
    assert abs(m["d3"] - (-0.25)) < 1e-9


def test_is_type1():
    # QQQ/SPY/IWM 모두 ≤ -10% → Type1
    assert bt.is_type1(-0.12, -0.11, -0.13, _T) is True
    # SPY 만 얕음 → Type1 아님 (TechSolo 후보)
    assert bt.is_type1(-0.20, -0.05, -0.12, _T) is False
    # 미격발 (QQQ > -10%)
    assert bt.is_type1(-0.03, -0.20, -0.20, _T) is False
    assert bt.is_type1(None, -0.2, -0.2, _T) is False


def test_as_of_latest_on_or_before():
    # 최신순 (fetch_observations 형식)
    obs = [("2026-06-12", 0.9), ("2026-06-05", 0.5), ("2026-05-29", 0.1)]
    assert bt.as_of(obs, "2026-06-16") == 0.9
    assert bt.as_of(obs, "2026-06-10") == 0.5     # 06-12 이후 아님 → 06-05
    assert bt.as_of(obs, "2026-05-01") is None


def test_confirmation_rate():
    assert bt.confirmation_rate([0.2, 1.1, 1.5, None], 1.0) == round(2/3*100, 1)
    assert bt.confirmation_rate([], 1.0) is None


def test_runs_ge_contiguous():
    daily = [("d1", 0.1), ("d2", 1.2), ("d3", 1.5), ("d4", 0.3),
             ("d5", 1.1), ("d6", 1.0)]
    runs = bt.runs_ge(daily, 1.0)
    assert runs == [("d2", "d3"), ("d5", "d6")]


def test_episode_runs_from_flags():
    flags = [("d1", False), ("d2", True), ("d3", True), ("d4", False),
             ("d5", True)]
    assert bt.episode_runs(flags) == [("d2", "d3"), ("d5", "d5")]
