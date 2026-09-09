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
from database import get_connection, kst_today


# ── 단계 B 설정 (GAS 코드와 정확 일치) ──────────────────────────
BUBBLE_WEIGHTS_B = {
    "buffett":       0.30,    # NCBEILQ027S/GDP × 100
    "concentration": 0.25,    # NDX/SPY 비율
    "erp":           0.25,    # SP500_EARNINGS_YIELD - TNX (sign 후 음수면 거품)
    "rotation":      0.20,    # RSP/SPY 3M 변화율
}
BUBBLE_SIGN_B = {
    "buffett":       +1,      # z 양수 → 거품
    "concentration": +1,      # z 양수 → 빅테크 집중 = 거품
    "erp":           -1,      # z 음수 → ERP 추세 대비 낮음 = 거품
    "rotation":      +1,      # z 양수 → 회전 변화율 추세 대비 높음 (?)
}
ROLLING_WINDOW_MONTHS = 60
MIN_HISTORY_MONTHS    = 24

# 단계 B Z-score 임계 (방법론 v2026.05.01 본문)
ZSCORE_TIERS_B = [
    (0.39,         "정상",     0.40, "🟢"),
    (0.65,         "주의",     0.38, "🟡"),
    (1.26,         "위험",     0.35, "🟡"),
    (float("inf"), "거품정점", 0.30, "🔴"),
]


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
            "AND date<=? "
            "ORDER BY date DESC LIMIT 1",
            (keyword, kst_today().isoformat())
        ).fetchone()
        return float(r[0]) if r and r[0] is not None else None
    except Exception:
        return None
    finally:
        con.close()


def _get_monthly_history(keyword: str, max_months: int = 70) -> list[float]:
    """월말(또는 최신) 기준 월간 시계열 반환 (오래된 → 최신 순서).

    같은 월에 여러 행이 있으면 가장 최신 날짜의 값 사용.
    """
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT date, value
            FROM market_indicators
            WHERE keyword=? AND value IS NOT NULL AND date<=?
            ORDER BY date ASC
        """, (keyword, kst_today().isoformat())).fetchall()
    except Exception:
        return []
    finally:
        con.close()

    # 월별 그룹 — 같은 YYYY-MM은 가장 최신 날짜 값으로 덮어쓰기
    monthly = {}
    for date_str, val in rows:
        ym = date_str[:7]   # 'YYYY-MM'
        monthly[ym] = float(val)

    # 시간 오름차순 + 마지막 max_months
    sorted_keys = sorted(monthly.keys())
    series = [monthly[k] for k in sorted_keys]
    if len(series) > max_months:
        series = series[-max_months:]
    return series


def _linear_detrend(values: list[float]) -> list[float]:
    """선형 회귀 잔차 (디트렌드).
    GAS linearDetrend()와 동일 로직."""
    n = len(values)
    if n < MIN_HISTORY_MONTHS:
        return list(values)
    sum_x = sum_y = sum_xy = sum_x2 = 0.0
    for i, v in enumerate(values):
        sum_x  += i
        sum_y  += v
        sum_xy += i * v
        sum_x2 += i * i
    denom = n * sum_x2 - sum_x * sum_x
    if denom == 0:
        return list(values)
    slope     = (n * sum_xy - sum_x * sum_y) / denom
    intercept = (sum_y - slope * sum_x) / n
    return [v - (slope * i + intercept) for i, v in enumerate(values)]


def _rolling_zscore(values: list[float], window: int = ROLLING_WINDOW_MONTHS) -> Optional[float]:
    """직전 window 개의 평균/표준편차로 마지막 값의 z-score.
    GAS rollingZScore()와 동일 — 모표준편차(분모 N) 사용."""
    n = len(values)
    if n < MIN_HISTORY_MONTHS:
        return None
    w = min(window, n)
    recent = values[-w:]
    mean = sum(recent) / len(recent)
    var = sum((v - mean) ** 2 for v in recent) / len(recent)
    std = var ** 0.5
    if std == 0:
        return 0.0
    return (values[-1] - mean) / std


def _compute_indicator_z(keyword: str, sign: int, *, inputs: dict | None = None
                         ) -> tuple[Optional[float], Optional[float]]:
    """
    keyword 시계열 → 디트렌드 → 5Y 롤링 z → sign 적용.

    Returns:
        (z_signed, latest_value) — 둘 다 None 가능
    """
    if inputs is None:
        history = _get_monthly_history(keyword, max_months=ROLLING_WINDOW_MONTHS + 10)
    else:
        from analyzers.bubble_inputs import monthly_input_rows
        history = [row["value"] for row in monthly_input_rows(
            inputs[keyword], ROLLING_WINDOW_MONTHS + 10)]
    if len(history) < MIN_HISTORY_MONTHS:
        return None, (history[-1] if history else None)
    detrended = _linear_detrend(history)
    z_raw = _rolling_zscore(detrended, ROLLING_WINDOW_MONTHS)
    if z_raw is None:
        return None, history[-1]
    return z_raw * sign, history[-1]


def compute_bubble_score_stage_a(*, inputs: dict | None = None) -> dict:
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
        value = (_get_latest_value(kw) if inputs is None
                 else inputs[kw][-1]["value"] if inputs[kw] else None)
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


def compute_bubble_score_stage_b(*, inputs: dict | None = None) -> dict:
    """
    단계 B — 디트렌드 + 5Y(60개월) 롤링 Z-score Composite.

    GAS fetchBubbleIndicators() 동일 공식:
        1. 4지표(buffett/concentration/erp/rotation) 월간 시계열 추출
        2. 각 지표 선형 회귀 디트렌드 → 잔차
        3. 롤링 60개월 평균/표준편차 → 마지막 값 z-score
        4. sign 적용 (buffett+1/concentration+1/erp-1/rotation+1)
        5. 가중 합산 (30/25/25/20)
        6. 누락 지표 비례 재조정

    Returns: 단계 A와 동일 dict 구조 + composite (Z-score 단위)
    """
    # 키워드 매핑
    indicator_map = [
        ("buffett",       "BUFFETT_INDICATOR"),
        ("concentration", "NDX_SPY_RATIO"),
        ("erp",           "ERP"),
        ("rotation",      "RSP_SPY_3M_CHANGE"),
    ]

    components = []
    weighted_sum = 0.0
    total_valid_weight = 0.0

    for name, keyword in indicator_map:
        sign = BUBBLE_SIGN_B[name]
        weight = BUBBLE_WEIGHTS_B[name]
        z_signed, latest = _compute_indicator_z(keyword, sign, inputs=inputs)
        if z_signed is None:
            continue
        weighted_sum += z_signed * weight
        total_valid_weight += weight
        components.append({
            "keyword": keyword, "name": name,
            "value": latest, "score": round(z_signed, 4),
            "weight": weight, "sign": sign,
        })

    if total_valid_weight == 0:
        return {
            "stage":      "B",
            "composite":  None,
            "tier":       "데이터 부족",
            "tier_emoji": "⚪",
            "qld_max":    0.40,
            "components": components,
            "n_used":     0,
            "label":      "⚪ 단계 B 대기 — 4지표 모두 디트렌드/롤링 z 산출 불가",
            "reason":     f"누적 데이터 < {MIN_HISTORY_MONTHS}개월",
        }

    # 누락 지표 비례 재조정 (GAS와 동일 — totalValidWeight < 1.0 시 정규화)
    if total_valid_weight < 1.0:
        composite = weighted_sum / total_valid_weight
    else:
        composite = weighted_sum

    composite = round(composite, 4)

    # ZSCORE_TIERS_B 매핑
    for thr, tier, qld_max, emoji in ZSCORE_TIERS_B:
        if composite < thr:
            return {
                "stage":      "B",
                "composite":  composite,
                "tier":       tier,
                "tier_emoji": emoji,
                "qld_max":    qld_max,
                "components": components,
                "n_used":     len(components),
                "label":      (f"{emoji} 거품 단계 B: {tier} "
                               f"(Composite Z={composite:+.3f}) → QLD {qld_max*100:.0f}%"),
                "reason":     (f"단계 B 5Y 롤링 디트렌드 Z-score 가중 합산 "
                               f"— 사용 {len(components)}/4 지표 "
                               f"(가중치 합계 {total_valid_weight:.2f})"),
            }
    return {
        "stage": "B", "composite": composite, "tier": "거품정점",
        "tier_emoji": "🔴", "qld_max": 0.30, "components": components,
        "n_used": len(components),
        "label": f"🔴 거품정점 (Composite Z={composite:+.3f}) → QLD 30%",
        "reason": "단계 B — 모든 지표 디트렌드 후 강한 거품 시그널",
    }


def judge_bubble_layer1(*, include_lineage: bool = False) -> dict:
    """
    §2-E Layer 1 거품 상한 자동 판정.

    분기:
        - BUFFETT 누적 ≥ 24개월: 단계 B (5Y 롤링 디트렌드 Z-score)
                                  · 24~60개월 — 가용 윈도우만 사용
                                  · 60+개월 — 5Y 윈도우 사용
        - 24개월 미만: 단계 A (절대값 임계 분기 폴백)
    """
    from analyzers.bubble_inputs import read_bubble_inputs, build_bubble_lineage

    as_of_date = kst_today().isoformat()
    con = get_connection()
    try:
        inputs = read_bubble_inputs(as_of_date, con)
    finally:
        con.close()
    months = sorted({row["materialization_date"][:7]
                     for row in inputs["BUFFETT_INDICATOR"] if row["value"] is not None})
    stage_b = len(months) >= MIN_HISTORY_MONTHS
    result = (compute_bubble_score_stage_b(inputs=inputs) if stage_b
              else compute_bubble_score_stage_a(inputs=inputs))
    parameters = ({"weights": BUBBLE_WEIGHTS_B, "signs": BUBBLE_SIGN_B,
                   "minimum_months": MIN_HISTORY_MONTHS,
                   "rolling_months": ROLLING_WINDOW_MONTHS,
                   "history_months": ROLLING_WINDOW_MONTHS + 10}
                  if stage_b else {"absolute_thresholds": ABSOLUTE_THRESHOLDS})
    lineage = build_bubble_lineage(result, inputs, as_of_date=as_of_date,
        stage_selection={"keyword": "BUFFETT_INDICATOR", "available_months": months,
                         "minimum_months": MIN_HISTORY_MONTHS}, parameters=parameters)
    # Ordinary rule/Advisor consumers receive only a compact evidence summary.
    result["lineage_summary"] = {
        "observation_date": lineage["observation_date"],
        "fetch_status": lineage["fetch_status"],
        "input_hash": lineage["inputs_json"]["input_hash"],
        "issues": lineage["inputs_json"]["issues"],
    }
    if include_lineage:
        result["lineage"] = lineage
    return result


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
