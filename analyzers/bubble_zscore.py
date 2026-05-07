# ══════════════════════════════════════════════════════════════════════
# analyzers/bubble_zscore.py
#
# 거품 Composite Z-score Layer 1 — §2-E 재량 오버레이 v2026.05.01
# 옵션 C — Phase 8 완료 후 신설
#
# 설계 원칙:
#   [단계 A] 5Y 데이터 누적 부족 시 절대값 임계 분기 (즉시 가동)
#   [단계 B] 5Y 누적 후 디트렌드 + 5Y 롤링 Composite Z-score (자동 전환)
#
# 4개 지표 가중치 (백분위 기반 Z-score):
#   1. 버핏 지수 (시총/GDP)        30%
#   2. 시장 집중도 (NDX/SPY 비율)  25%
#   3. ERP (Earnings Yield - 10Y)  25%
#   4. Small/Large 회전 (RSP/SPY)  20%
#
# QLD 상한 매핑:
#   Z < 0.39      🟢 정상     QLD 40% (Let Run)
#   0.39~0.65     🟡 주의     QLD 38%
#   0.65~1.26     🟡 위험     QLD 35%
#   Z ≥ 1.26      🔴 거품정점 QLD 30%
#
# 단계 A 절대값 임계 분기 (5Y 데이터 부족 시):
#   - 버핏 ≥ 220% 과열 / 200~220% 고평가 / 160~200% 중립 / < 160% 저평가
#   - ERP < -0.5% 위험 / -0.5~0% 경계 / 0~2% 주의 / ≥ 2% 양호
#   각 지표 점수 (-1 ~ +1) 가중 합산 → composite_proxy
#   composite_proxy 임계: < 0 정상 / 0~+0.3 주의 / 0.3~+0.6 위험 / ≥+0.6 거품정점
# ══════════════════════════════════════════════════════════════════════

from typing import Optional
from database import get_connection


# ── 단계 A 절대값 임계 (보조 지표 표 기반) ─────────────────────
ABSOLUTE_THRESHOLDS = {
    "BUFFETT_INDICATOR": {
        # %, +1 = 거품 / -1 = 저평가
        "thresholds": [160.0, 200.0, 220.0],
        "scores":     [-1.0, -0.3, +0.3, +1.0],   # < / mid_low / mid_high / >=
        "weight":     0.30,
    },
    "NDX_SPY_RATIO": {
        # 빅테크 집중도 — 비율 자체. 5년 평균 ~33 (2021 정점 ~50, 2022 저점 ~28)
        "thresholds": [30.0, 38.0, 45.0],
        "scores":     [-1.0, -0.3, +0.3, +1.0],
        "weight":     0.25,
    },
    "ERP": {
        # ERP = Earnings Yield - TNX (decimal %). +1 = 거품(낮음) / -1 = 양호(높음)
        # 보조표: ≥ 2% 양호 / 0~2 주의 / -0.5~0 경계 / < -0.5 위험
        "thresholds": [-0.5, 0.0, 2.0],
        "scores":     [+1.0, +0.3, -0.3, -1.0],   # 역방향 (낮을수록 거품)
        "weight":     0.25,
    },
    "RSP_SPY_RATIO": {
        # 소형/대형 회전 — RSP/SPY 비율. 비율 ↓ = 대형주 집중 (거품 신호)
        # 5년 평균 ~0.30 (2021 ~0.32, 2024 ~0.27)
        "thresholds": [0.27, 0.30, 0.33],
        "scores":     [+1.0, +0.3, -0.3, -1.0],   # 역방향 (낮을수록 거품)
        "weight":     0.20,
    },
}


# ── 단계 B Z-score 임계 (방법론 §2-E v2026.05.01) ─────────────
ZSCORE_TIERS = [
    (0.39,  "정상",     0.40, "🟢"),
    (0.65,  "주의",     0.38, "🟡"),
    (1.26,  "위험",     0.35, "🟡"),
    (float("inf"), "거품정점", 0.30, "🔴"),
]


# 단계 A composite_proxy 임계 (Z 임계와 동일한 5단계 매핑)
PROXY_TIERS = [
    (0.0,   "정상",     0.40, "🟢"),
    (0.30,  "주의",     0.38, "🟡"),
    (0.60,  "위험",     0.35, "🟡"),
    (float("inf"), "거품정점", 0.30, "🔴"),
]


def _score_value(value: Optional[float], thresholds: list, scores: list) -> Optional[float]:
    """절대값 → 점수 매핑 (-1 ~ +1)"""
    if value is None:
        return None
    if value < thresholds[0]:
        return scores[0]
    if value < thresholds[1]:
        return scores[1]
    if value < thresholds[2]:
        return scores[2]
    return scores[3]


def _get_latest_value(keyword: str) -> Optional[float]:
    con = get_connection()
    try:
        r = con.execute(
            "SELECT value FROM market_indicators WHERE keyword=? "
            "ORDER BY date DESC LIMIT 1",
            (keyword,)
        ).fetchone()
        return float(r[0]) if r and r[0] is not None else None
    except Exception:
        return None
    finally:
        con.close()


def _check_5y_data_available(min_months: int = 60) -> bool:
    """5년(60개월) 이상 데이터 누적 여부 확인. 단계 A→B 전환 트리거."""
    con = get_connection()
    try:
        # 가장 짧은 시계열 기준 (BUFFETT_INDICATOR가 가장 늦게 도입)
        r = con.execute(
            "SELECT COUNT(DISTINCT strftime('%Y-%m', date)) "
            "FROM market_indicators "
            "WHERE keyword='BUFFETT_INDICATOR' AND value IS NOT NULL"
        ).fetchone()
        return r[0] >= min_months if r else False
    except Exception:
        return False
    finally:
        con.close()


def compute_bubble_score_stage_a() -> dict:
    """
    단계 A — 절대값 임계 분기 + 가중 평균 (composite_proxy).

    Returns:
        {
            "stage": "A",
            "composite": float | None,    # -1.0 ~ +1.0 (proxy)
            "tier": "정상" | "주의" | "위험" | "거품정점" | "데이터 부족",
            "tier_emoji": "🟢" | "🟡" | "🔴" | "⚪",
            "qld_max": 0.40 | 0.38 | 0.35 | 0.30,
            "components": [{kw, value, score, weight}, ...],
            "n_used": int,
            "label": str,
            "reason": str,
        }
    """
    components = []
    weighted_sum = 0.0
    total_weight = 0.0

    for kw, rule in ABSOLUTE_THRESHOLDS.items():
        value = _get_latest_value(kw)
        if value is None:
            continue
        score = _score_value(value, rule["thresholds"], rule["scores"])
        if score is None:
            continue
        weight = rule["weight"]
        weighted_sum += score * weight
        total_weight += weight
        components.append({
            "keyword": kw, "value": value, "score": score, "weight": weight,
        })

    if total_weight == 0:
        return {
            "stage":      "A",
            "composite":  None,
            "tier":       "데이터 부족",
            "tier_emoji": "⚪",
            "qld_max":    0.40,         # 안전 폴백 — 평시 정상
            "components": components,
            "n_used":     0,
            "label":      "⚪ 거품 데이터 없음 — QLD 40% 안전 폴백",
            "reason":     "BUFFETT/ERP/NDX_SPY/RSP_SPY 모두 미수집",
        }

    composite = weighted_sum / total_weight   # -1 ~ +1

    # PROXY_TIERS 매핑
    for thr, tier, qld_max, emoji in PROXY_TIERS:
        if composite < thr:
            return {
                "stage":      "A",
                "composite":  composite,
                "tier":       tier,
                "tier_emoji": emoji,
                "qld_max":    qld_max,
                "components": components,
                "n_used":     len(components),
                "label":      f"{emoji} 거품 단계 A: {tier} (proxy={composite:+.2f}) → QLD {qld_max*100:.0f}%",
                "reason":     f"단계 A 절대값 임계 가중 합산 (5Y 데이터 누적 부족 폴백) — 사용 {len(components)}/4 지표",
            }
    # 도달 안 함 (마지막 inf 임계)
    return {
        "stage": "A", "composite": composite, "tier": "거품정점",
        "tier_emoji": "🔴", "qld_max": 0.30, "components": components,
        "n_used": len(components),
        "label": f"🔴 거품정점 (proxy={composite:+.2f}) → QLD 30%",
        "reason": "단계 A — 모든 보조 지표 거품 신호",
    }


def compute_bubble_score_stage_b() -> dict:
    """
    단계 B — 5Y 롤링 디트렌드 Z-score (TODO: 5Y 데이터 누적 후 본격 가동).
    현재는 placeholder — 5Y 미만 시 단계 A로 폴백.
    """
    return {
        "stage":      "B_pending",
        "composite":  None,
        "tier":       "단계 B 대기",
        "tier_emoji": "⚪",
        "qld_max":    0.40,
        "components": [],
        "n_used":     0,
        "label":      "⚪ 단계 B (5Y 롤링 Z) — 데이터 누적 대기 (60개월 필요)",
        "reason":     "5Y 데이터 누적 후 자동 활성화 예정",
    }


def judge_bubble_layer1() -> dict:
    """
    §2-E Layer 1 거품 상한 자동 판정.
    데이터 누적 상태에 따라 단계 A 또는 B 결과 반환.

    Returns: dict (compute_bubble_score_stage_* 동일 구조)
    """
    if _check_5y_data_available(min_months=60):
        return compute_bubble_score_stage_b()
    return compute_bubble_score_stage_a()


# ── 단독 실행 테스트 ──────────────────────────
if __name__ == "__main__":
    result = judge_bubble_layer1()
    print(f"=== §2-E Layer 1 거품 판정 (단계 {result['stage']}) ===")
    print(f"  Tier:       {result['tier_emoji']} {result['tier']}")
    print(f"  Composite:  {result['composite']}")
    print(f"  QLD 상한:   {result['qld_max']*100:.0f}%")
    print(f"  사용 지표:  {result['n_used']}/4")
    print(f"  Label:      {result['label']}")
    print(f"  Reason:     {result['reason']}")
    print()
    print("=== 컴포넌트 상세 ===")
    for c in result['components']:
        print(f"  {c['keyword']:20s}: value={c['value']:>10.2f} → score={c['score']:+.2f} (w={c['weight']})")
