# ══════════════════════════════════════════════════════════════════════
# tests/test_labor_deterioration_backtest.py — Phase 22-B 백테 순수 함수
# (네트워크/DB 무관 — pytest -m "not live_api")
# ══════════════════════════════════════════════════════════════════════

import backtest_labor_deterioration as bt


def test_month_diff():
    assert bt.month_diff("2026-06", "2026-03") == 3
    assert bt.month_diff("2026-01", "2025-10") == 3
    assert bt.month_diff("2025-12", "2026-03") == -3


def test_nfp_3m_chg_map_matches_live_formula():
    """라이브: 월증분 → 3개월 이동평균. PAYEMS 최신순 입력."""
    obs = [("2026-04-01", 159_300.0), ("2026-03-01", 159_000.0),
           ("2026-02-01", 158_800.0), ("2026-01-01", 158_600.0),
           ("2025-12-01", 158_400.0)]
    m = bt.nfp_3m_chg_map(obs)
    # 증분: 04=300 / 03=200 / 02=200 / 01=200
    # 3M MA: 04=mean(300,200,200)=233.3 / 03=mean(200,200,200)=200
    assert abs(m["2026-04"] - 233.3) < 0.1
    assert m["2026-03"] == 200.0


def test_composite_score_reuses_live_logic():
    """backtest composite_score = judge_labor_deterioration score (단일 출처)."""
    # 3조건(고용<100·실업≥4.5·JOLTS<7000) → score 3
    sc = bt.composite_score({"NFP_3M_CHG": 40, "UNRATE": 4.6,
                             "JOLTS_OPENINGS": 6500, "CONT_CLAIMS": 1_800_000})
    assert sc == 3


def test_median():
    assert bt.median([3, 1, 2]) == 2
    assert bt.median([4, 1, 2, 3]) == 2.5
    assert bt.median([]) is None
