# ══════════════════════════════════════════════════════════════════════
# analyzers/crisis_nature.py — PHASE31 위기 유형(CNC) 헤지 환경 판정 (정보성)
#
# 코요리 KIP-E16-A 제3축: 위기가 디플레형인가 인플레형인가 → 장기채(EDV)가
# 헤지냐 함정이냐. 함대는 EDV 10%(dur 24)+RSSB 내부채권+RSSY 듀레이션 보유.
#
# 순수 함수만 — 수집·DB 무관(hermetic 테스트 대상). **격발 무연결.**
# 자동 트리거 3종(기수집 데이터): 제안 5종 중 ②TIC·④YCC(월간/수동)는 제외.
#   ① 국채·달러 동반 하락 (TLT·DXY MoM 둘 다 음 — 정상 리스크오프는 국채↑)
#   ③ 금리↑ + 통화↓ (TNX MoM>0 & DXY MoM<0 — 정상은 금리↑→통화↑)
#   ⑤ 금-실질금리 디커플 (corr(GLD, DFII10) 양전환 — 정상은 음의 상관)
#
# ⚠️ 대시보드 카드 배선은 중복성 실측(직교율≥30% vs MOVE>115) 통과 후에만
#    (docs/PHASE31_CRISIS_NATURE_DESIGN.md). 지금은 순수 함수 + 백테만.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import math

from config import CRISIS_NATURE


def _pct_change(series: list | None, window: int) -> float | None:
    """윈도 시작(당일-window) 대비 마지막 변화율. 표본/0분모 부족 시 None."""
    if not series or len(series) < window + 1:
        return None
    a, b = series[-(window + 1)], series[-1]
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(a) and math.isfinite(b)) or a == 0:
        return None
    return (b - a) / abs(a)


def _rolling_corr(x: list | None, y: list | None, window: int) -> float | None:
    """마지막 window 구간 피어슨 상관. 표본 부족·무분산 시 None."""
    if not x or not y:
        return None
    n = min(len(x), len(y), window)
    if n < 3:
        return None
    xs, ys = x[-n:], y[-n:]
    try:
        xs = [float(v) for v in xs]
        ys = [float(v) for v in ys]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in xs + ys):
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((v - mx) ** 2 for v in xs)
    syy = sum((v - my) ** 2 for v in ys)
    if sxx <= 0 or syy <= 0:
        return None
    sxy = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    return round(sxy / math.sqrt(sxx * syy), 4)


# ── 자동 트리거 3종 (각각 참/거짓/None) ─────────────────────────────────

def trigger_bond_dollar_codecline(tlt: list | None, dxy: list | None,
                                  window: int | None = None) -> bool | None:
    """① 국채·달러 동반 하락 — TLT MoM<0 AND DXY MoM<0."""
    window = CRISIS_NATURE["change_window_bd"] if window is None else window
    tc, dc = _pct_change(tlt, window), _pct_change(dxy, window)
    if tc is None or dc is None:
        return None
    return tc < 0 and dc < 0


def trigger_rate_up_currency_weak(tnx: list | None, dxy: list | None,
                                  window: int | None = None) -> bool | None:
    """③ 금리↑ + 통화↓ — TNX MoM>0 AND DXY MoM<0 (정상은 금리↑→통화↑)."""
    window = CRISIS_NATURE["change_window_bd"] if window is None else window
    rc, dc = _pct_change(tnx, window), _pct_change(dxy, window)
    if rc is None or dc is None:
        return None
    return rc > 0 and dc < 0


def trigger_gold_realrate_decouple(gld: list | None, dfii10: list | None,
                                   window: int | None = None) -> bool | None:
    """⑤ 금-실질금리 디커플 — corr(GLD, DFII10) 양전환 (정상은 음의 상관).

    DFII10 은 10Y TIPS 실질금리(%). 정상적으로 금은 실질금리와 역행(음의 상관).
    상관이 양(+)으로 전환하면 '금이 실질금리와 무관하게 오르는' 인플레 신호.
    """
    window = CRISIS_NATURE["corr_window_bd"] if window is None else window
    c = _rolling_corr(gld, dfii10, window)
    if c is None:
        return None
    return c > CRISIS_NATURE["gold_decouple_corr"]


# ── 위기 유형 분류 + 헤지 유효성 플래그 (제안 B-3 이식) ──────────────────

_HEDGE_FLAGS = {
    "DEFLATIONARY": {"nature_kr": "디플레형", "icon": "✅",
                     "long_bond": "HEDGE_VALID", "cash": "SAFE",
                     "gold": "LATE_STAGE",
                     "summary": "장기채 헤지 유효 — EDV/듀레이션 방어 정상"},
    "INFLATIONARY": {"nature_kr": "인플레형", "icon": "🚨",
                     "long_bond": "HEDGE_INVALID", "cash": "AT_RISK",
                     "gold": "ESSENTIAL",
                     "summary": "장기채 헤지 무효 경보 — 방어를 금/실물로 스위칭 검토"},
    "MIXED": {"nature_kr": "혼합", "icon": "🟡",
              "long_bond": "HEDGE_DEGRADED", "cash": "NEUTRAL",
              "gold": "OVERWEIGHT_BIAS",
              "summary": "장기채 헤지 약화 — 금 비중 편향 유의"},
}


def classify_crisis_nature(tlt: list | None, dxy: list | None,
                           tnx: list | None, gld: list | None,
                           dfii10: list | None) -> dict:
    """3 자동 트리거 → 위기 유형 + 헤지 유효성 플래그 (정보성).

    반환: {available, nature, nature_kr, icon, lights_lit, lights_avail,
           triggers{...}, long_bond, cash, gold, summary}
    미국 구조 기반은 디플레형(near-constant)이라 자동 구조축은 제외 — 트리거 구동.
    표본 부족으로 판정 가능한 트리거가 0개면 available=False (fail-open).
    """
    trg = {
        "bond_dollar_codecline": trigger_bond_dollar_codecline(tlt, dxy),
        "rate_up_currency_weak": trigger_rate_up_currency_weak(tnx, dxy),
        "gold_realrate_decouple": trigger_gold_realrate_decouple(gld, dfii10),
    }
    avail = [v for v in trg.values() if v is not None]
    if not avail:
        return {"available": False, "triggers": trg,
                "reason": "표본 부족 — 판정 가능한 트리거 0개"}
    lit = sum(1 for v in avail if v)
    if lit >= CRISIS_NATURE["inflationary_min_lights"]:
        nature = "INFLATIONARY"
    elif lit <= CRISIS_NATURE["deflationary_max_lights"]:
        nature = "DEFLATIONARY"
    else:
        nature = "MIXED"
    f = _HEDGE_FLAGS[nature]
    return {
        "available": True,
        "nature": nature,
        "nature_kr": f["nature_kr"],
        "icon": f["icon"],
        "lights_lit": lit,
        "lights_avail": len(avail),
        "triggers": trg,
        "long_bond": f["long_bond"],
        "cash": f["cash"],
        "gold": f["gold"],
        "summary": f["summary"],
    }
