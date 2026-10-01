"""Pure Annex D Layer 0 kernels shared by production and offline research.

Production loaders and trigger-only semantics remain unchanged.
"""
from datetime import date


def judge_icsa(hist) -> dict:
    """Layer 0 ① ICSA 4주 MA + 52주 최저 비교 (주간 시계열 기준)."""
    from config import LAYER0_THRESHOLDS
    t = LAYER0_THRESHOLDS["icsa"]
    # v2026.06.12: 일간 행 60개(≈2개월)가 아니라 주간 60점(≈14개월) —
    # '4주 MA'/'52주 최저'가 백테 의도대로 동작
    if len(hist) < 4:
        return {"value": None, "triggered": 0, "reason": "데이터 부족"}
    values = [v for _, v in hist]
    ma4 = sum(values[-4:]) / 4
    w52_low = min(values[-52:]) if len(values) >= 52 else min(values)
    pct_above = (ma4 - w52_low) / w52_low if w52_low > 0 else 0
    triggered = 1 if (pct_above >= t["trigger_pct"] and ma4 >= t["trigger_abs"]) else 0
    return {
        "value": round(ma4, 0),
        "w52_low": round(w52_low, 0),
        "pct_above": round(pct_above, 4),
        "triggered": triggered,
        "reason": f"4w MA {ma4:.0f} / 52w low {w52_low:.0f} (+{pct_above*100:.1f}%)",
    }


def judge_nfci(hist) -> dict:
    """Layer 0 ② NFCI Leverage > 0.0 (주간 시계열 — 연속 '주수' 정합)."""
    from config import LAYER0_THRESHOLDS
    t = LAYER0_THRESHOLDS["nfci_leverage"]
    # v2026.06.12: 일간 복제 행이면 '3주 연속'이 3일 만에 충족되던 버그 수정
    if not hist:
        return {"value": None, "triggered": 0, "weeks_above": 0,
                 "reason": "데이터 없음"}
    current = hist[-1][1]
    # 연속 주수 계산 (최근부터 거꾸로 > 0.0 카운트)
    weeks_above = 0
    for _, v in reversed(hist):
        if v > t["trigger"]:
            weeks_above += 1
        else:
            break
    triggered = 1 if weeks_above >= t["trigger_weeks"] else 0
    return {
        "value": round(current, 4),
        "weeks_above": weeks_above,
        "triggered": triggered,
        "reason": f"현재 {current:.3f} / >0.0 연속 {weeks_above}주",
    }


def judge_vix_term(hist) -> dict:
    """Layer 0 ③ VIX 텀스트럭처 (VIX3M / VIX) < 1.00."""
    from config import LAYER0_THRESHOLDS
    t = LAYER0_THRESHOLDS["vix_term"]
    if not hist:
        return {"value": None, "triggered": 0, "days_inv": 0, "reason": "데이터 없음"}
    current = hist[-1][1]
    # 연속 일수 < 1.00 — 주말 행(금요일 값 복제)은 거르고 영업일만 카운트
    # (v2026.06.12: "5거래일 연속" 의도 정합 — _count_settled_days 와 동일 규칙)
    days_inv = 0
    for d, v in reversed(hist):
        try:
            if date.fromisoformat(d).weekday() >= 5:
                continue
        except Exception:
            pass
        if v < t["trigger"]:
            days_inv += 1
        else:
            break
    triggered = 1 if days_inv >= t["trigger_days"] else 0
    return {
        "value": round(current, 4),
        "days_inv": days_inv,
        "triggered": triggered,
        "reason": f"VIX3M/VIX {current:.3f} / <1.00 연속 {days_inv}일",
    }


def judge_indeed(hist) -> dict:
    """Layer 0 ④ Indeed Job Postings 전년 동기 대비 -10% (주간 시계열 기준)."""
    from config import LAYER0_THRESHOLDS
    t = LAYER0_THRESHOLDS["indeed"]
    # v2026.06.12: -52 인덱스가 일간 행(≈2.5개월 전)이 아니라 주간 52점
    # (= 진짜 1년 전)을 가리키도록 수정
    if len(hist) < 53:
        return {"value": None, "triggered": 0, "yoy_pct": None,
                 "reason": f"데이터 부족 ({len(hist)}/53주)"}
    current = hist[-1][1]
    # 52주 전 (주간 샘플링이라 인덱스 = 주 단위)
    yoy_idx = -53
    yoy_val = hist[yoy_idx][1] if abs(yoy_idx) <= len(hist) else None
    if not yoy_val or yoy_val == 0:
        return {"value": current, "triggered": 0, "yoy_pct": None,
                 "reason": "YoY 매칭 실패"}
    yoy_pct = (current - yoy_val) / yoy_val
    triggered = 1 if yoy_pct <= t["trigger_yoy"] else 0
    return {
        "value": round(current, 2),
        "yoy_pct": round(yoy_pct, 4),
        "triggered": triggered,
        "reason": f"현재 {current:.2f} / YoY {yoy_pct*100:+.2f}%",
    }
