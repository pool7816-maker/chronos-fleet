# ══════════════════════════════════════════════════════════════════════
# tests/test_type2_backtest.py — Phase 3 L2 Type 2 백테 순수 지표함수 (헤르메틱)
#
# 모멘텀 변화율 / 트레일링 분위수 / 향후 MDD / 신호 / 평가(lift). yfinance 무관.
# ══════════════════════════════════════════════════════════════════════

from backtest_type2_monitor import (
    pct_change, trailing_pctrank, forward_mdd, semi_label, type2_signal,
    evaluate, EVENT_MDD,
)


def test_pct_change():
    s = [100, 110, 121, 133.1]
    assert pct_change(s, 3, 3) == round((133.1 / 100 - 1) * 100, 2)  # +33.1
    assert pct_change(s, 1, 5) is None                                # 범위 밖


def test_trailing_pctrank():
    vals = [1, 2, 3, 4, 5]
    assert trailing_pctrank(vals, 4, 5) == 1.0      # 최댓값 → 1.0
    assert trailing_pctrank(vals, 0, 5) is None     # 데이터<2
    assert trailing_pctrank([5, 1, 3], 2, 3) == round(2 / 3, 3)  # 3은 2개 이하


def test_forward_mdd():
    p = [100, 90, 80, 95]
    assert forward_mdd(p, 0, 2) == round((80 / 100 - 1) * 100, 2)  # min(90,80)=80 → -20
    assert forward_mdd(p, 3, 2) is None             # 향후 없음


def test_semi_label():
    assert semi_label(2, 3) == "강화"
    assert semi_label(-2, -1) == "피로"
    assert semi_label(-2, 3) == "약화"
    assert semi_label(None, 1) == "축적중"


def test_type2_signal_gated_by_concentration():
    # 집중 낮으면 반도체 꺾여도 없음
    assert type2_signal("피로", 0.5) == "없음"
    # 집중 고점 + 피로 → 경계
    assert type2_signal("피로", 0.9) == "경계"
    # 집중 고점 + 약화 → 관찰
    assert type2_signal("약화", 0.85) == "관찰"
    # 집중 고점 + 강화 → 없음
    assert type2_signal("강화", 0.9) == "없음"


def test_evaluate_lift():
    # 기준선: 4건 중 1건 사건(-12) → 0.25. 경계 2건 모두 사건 → 1.0 → lift 4.0
    rows = [
        ("없음", -3.0), ("없음", -5.0), ("없음", 2.0),
        ("경계", -12.0), ("경계", -15.0),
        ("관찰", -4.0),
    ]
    out = evaluate(rows)
    assert out["base_n"] == 6
    assert out["base_rate"] == round(2 / 6, 3)      # -12,-15 가 ≤ -10
    assert out["signals"]["경계"]["n"] == 2
    assert out["signals"]["경계"]["event_rate"] == 1.0
    assert out["signals"]["경계"]["lift"] == round(1.0 / (2 / 6), 2)
    assert out["signals"]["관찰"]["event_rate"] == 0.0


def test_evaluate_drops_none_fwd():
    rows = [("경계", None), ("경계", -11.0), ("없음", -2.0)]
    out = evaluate(rows)
    assert out["base_n"] == 2                        # None 제외
    assert out["signals"]["경계"]["n"] == 1
