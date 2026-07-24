# ══════════════════════════════════════════════════════════════════════
# tests/test_crisis_nature.py — PHASE31 위기 유형(CNC) 순수 함수 핀
#
# 자동 트리거 3종 참/거짓/None(표본 부족) + 위기 유형 분류 3계층 + 헤지
# 유효성 플래그 매핑 + 전 지표 결측 시 available=False. 격발 무연결 — 순수
# 함수만 검증(네트워크 무관). backtest orthogonality_rate 도 함께.
# ══════════════════════════════════════════════════════════════════════

from analyzers.crisis_nature import (
    trigger_bond_dollar_codecline,
    trigger_rate_up_currency_weak,
    trigger_gold_realrate_decouple,
    classify_crisis_nature,
    _pct_change, _rolling_corr,
)
from backtest_crisis_nature import orthogonality_rate, nature_distribution


def _rising(n, start=100.0, step=1.0):
    return [start + step * i for i in range(n)]


def _falling(n, start=100.0, step=1.0):
    return [start - step * i for i in range(n)]


# ── 트리거 ① 국채·달러 동반 하락 ────────────────────────────────────────

def test_bond_dollar_codecline():
    w = 21
    assert trigger_bond_dollar_codecline(_falling(w + 1), _falling(w + 1), w) is True
    # 국채↑(정상 리스크오프) → 미점등
    assert trigger_bond_dollar_codecline(_rising(w + 1), _falling(w + 1), w) is False
    # 표본 부족 → None
    assert trigger_bond_dollar_codecline(_falling(5), _falling(5), w) is None


def test_rate_up_currency_weak():
    w = 21
    # 금리↑ + 통화↓ → 점등 (정상은 금리↑→통화↑)
    assert trigger_rate_up_currency_weak(_rising(w + 1), _falling(w + 1), w) is True
    # 금리↑ + 통화↑(정상) → 미점등
    assert trigger_rate_up_currency_weak(_rising(w + 1), _rising(w + 1), w) is False
    assert trigger_rate_up_currency_weak(None, _falling(w + 1), w) is None


def test_gold_realrate_decouple():
    # 금·실질금리 동반 상승(양의 상관) → 디커플 점등
    assert trigger_gold_realrate_decouple(_rising(63), _rising(63), 63) is True
    # 정상(음의 상관: 금↑ 실질금리↓) → 미점등
    assert trigger_gold_realrate_decouple(_rising(63), _falling(63), 63) is False
    # 표본 부족 → None
    assert trigger_gold_realrate_decouple(_rising(2), _rising(2), 63) is None


# ── 헬퍼 견고성 ─────────────────────────────────────────────────────────

def test_pct_change_guards():
    assert _pct_change(None, 21) is None
    assert _pct_change([100.0], 21) is None            # 표본 부족
    assert _pct_change([0.0] + _rising(21), 21) is None  # base=0 → 분모 0 방어
    assert _pct_change(_rising(22, start=100, step=1), 21) == (21 / 100)


def test_rolling_corr_guards():
    assert _rolling_corr([1, 2], [1, 2], 63) is None   # n<3
    assert _rolling_corr(_rising(63), [50.0] * 63, 63) is None  # 무분산
    assert abs(_rolling_corr(_rising(10), _rising(10), 10) - 1.0) < 1e-9


# ── 분류 3계층 + 헤지 플래그 ────────────────────────────────────────────

def test_classify_inflationary():
    """①③ 둘 다 점등(≥2) → INFLATIONARY, 장기채 HEDGE_INVALID."""
    w1, w5 = 22, 63
    out = classify_crisis_nature(
        tlt=_falling(w5), dxy=_falling(w5), tnx=_rising(w5),
        gld=_falling(w5), dfii10=_rising(w5))      # ⑤: 금↓·실질↑ → 음상관 → 미점등
    assert out["available"] and out["nature"] == "INFLATIONARY"
    assert out["long_bond"] == "HEDGE_INVALID" and out["gold"] == "ESSENTIAL"
    assert out["lights_lit"] >= 2


def test_classify_deflationary():
    """트리거 0 점등 → DEFLATIONARY, 장기채 HEDGE_VALID."""
    w5 = 63
    out = classify_crisis_nature(
        tlt=_rising(w5), dxy=_rising(w5), tnx=_rising(w5),   # ①거짓 ③거짓
        gld=_rising(w5), dfii10=_falling(w5))               # ⑤ 음상관 → 거짓
    assert out["nature"] == "DEFLATIONARY"
    assert out["long_bond"] == "HEDGE_VALID" and out["cash"] == "SAFE"
    assert out["lights_lit"] == 0


def test_classify_mixed_single_light():
    """정확히 1 점등 → MIXED, HEDGE_DEGRADED."""
    w5 = 63
    out = classify_crisis_nature(
        tlt=_rising(w5), dxy=_rising(w5), tnx=_rising(w5),   # ①③ 거짓
        gld=_rising(w5), dfii10=_rising(w5))                # ⑤ 양상관 → 점등 1
    assert out["nature"] == "MIXED" and out["lights_lit"] == 1
    assert out["long_bond"] == "HEDGE_DEGRADED"


def test_classify_unavailable_when_all_short():
    """전 지표 표본 부족 → available=False (fail-open)."""
    out = classify_crisis_nature([1.0], [1.0], [1.0], [1.0], [1.0])
    assert out["available"] is False


# ── 백테 순수 집계 (직교율 / 분포) ──────────────────────────────────────

def test_orthogonality_rate_adopt_reject():
    # INFLATIONARY 4일 중 MOVE 겹침 1 → 직교 3/4=75% → 채택
    nat = ["INFLATIONARY"] * 4 + ["DEFLATIONARY"]
    mv = [False, False, False, True, True]
    r = orthogonality_rate(nat, mv)
    assert r["infl_days"] == 4 and r["orthogonal"] == 3
    assert r["orthogonal_rate"] == 75.0 and "채택" in r["verdict"]
    # 전부 MOVE 와 겹침 → 0% → 기각
    r2 = orthogonality_rate(["INFLATIONARY"] * 3, [True, True, True])
    assert r2["orthogonal_rate"] == 0.0 and "기각" in r2["verdict"]
    # INFLATIONARY 0일 → 표본 없음
    assert orthogonality_rate(["MIXED"], [False])["orthogonal_rate"] is None


def test_nature_distribution():
    d = nature_distribution(["DEFLATIONARY", "DEFLATIONARY", "MIXED", "X"])
    assert d["DEFLATIONARY"] == 2 and d["MIXED"] == 1 and d["n"] == 3
