# ══════════════════════════════════════════════════════════════════════
# tests/test_golden_unconfirmed_backtest.py — Phase 22-A-③(a) 순수 함수 회귀
# (네트워크/DB 무관 — pytest -m "not live_api")
# ══════════════════════════════════════════════════════════════════════

import backtest_golden_unconfirmed as bt


def test_forward_return():
    closes = [("d1", 100.0), ("d2", 110.0), ("d3", 120.0), ("d4", 90.0)]
    # d1 +1 → 110/100-1 = +10% ; d1 +3 → 90/100-1 = -10%
    assert bt.forward_return(closes, "d1", 1) == 10.0
    assert bt.forward_return(closes, "d1", 3) == -10.0
    # 범위 밖
    assert bt.forward_return(closes, "d3", 5) is None


def test_forward_return_uses_first_on_or_after():
    closes = [("2026-01-02", 100.0), ("2026-01-05", 120.0)]
    # 주말(01-03) 시작 → 다음 거래일(01-05) 기준 매핑
    assert bt.forward_return(closes, "2026-01-03", 0) == 0.0  # base=120 → +0
    assert bt.forward_return(closes, "2026-01-02", 1) == 20.0


def test_eligible():
    # VIX<26 AND QQQ MDD<-10% AND Type1
    assert bt.eligible(20.0, -0.12, True, 26, -0.10) is True
    assert bt.eligible(30.0, -0.12, True, 26, -0.10) is False   # VIX 높음
    assert bt.eligible(20.0, -0.05, True, 26, -0.10) is False   # MDD 얕음
    assert bt.eligible(20.0, -0.12, False, 26, -0.10) is False  # Type1 아님
    assert bt.eligible(None, -0.12, True, 26, -0.10) is False


def test_summarize():
    s = bt.summarize([10.0, -5.0, 20.0, None])
    assert s["n"] == 3
    assert s["win"] == round(2/3*100, 1)
    assert s["avg"] == round(25/3, 2)
    assert bt.summarize([])["n"] == 0


def test_summarize_median_even():
    s = bt.summarize([1.0, 3.0])
    assert s["median"] == 2.0
