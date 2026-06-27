# ══════════════════════════════════════════════════════════════════════
# analyzers/liquidity_capex.py — Phase L2 정보성 라벨러 (격발 미연결)
#
# 유동성 모멘텀(M2 임펄스) + Type 2 선행 모니터(2층: 시장 nowcast vs 실물 확인).
# 4개 상태 라벨 + 괴리 매트릭스. cycle_phase 와 동일 — streamlit-free, 매매 미연결.
#
#   유동성 모멘텀   : 가속 / 감속 / 혼조        (M2_YOY_IMPULSE_3M)
#   반도체 리더십   : 강화 / 약화 / 피로 / 축적중  (SOXX_SPY_3M/6M_CHANGE — 1층 시장)
#   실물 capex 확인 : 확장 / 둔화 / 미확인        (CAPEX YoY/QoQ — 2층 실물·분기 후행)
#   Type 2 선행경보 : 없음 / 관찰 / 경계         (괴리 매트릭스: 시장 × 실물 × 집중)
#
# ⚠️ 분기 capex 는 발표지연(~1분기)으로 *후행 확인용*. 시장 1층이 먼저 움직이는 게 정상.
# ⚠️ 임계는 백테(Phase 3) 전 잠정값 — 격발에 쓰지 않으므로 정보성으로 충분.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

from numeric_utils import finite_or_none

# ── 잠정 임계 (Phase 3 백테에서 보정) ──────────────────────────
M2_IMPULSE_ACCEL = 0.3      # 임펄스 > +0.3 → 가속 / < −0.3 → 감속 / 그 외 혼조
CAPEX_EXPAND_YOY = 3.0      # 실물 capex YoY > 3% → 확장(인플레 감안 보수)
BUBBLE_HIGH_Z = 0.39       # 거품 Z ≥ 0.39(주의) → 집중 고점권(NDX/SPY 포함)
QQQ_SPY_WEAK = 0.0         # QQQ/SPY 30d < 0 → 빅테크 약화
CAPEX_STALE_DAYS = 210     # 분기+발표지연 정상 ~180d → 초과(>210)면 관측 노후(발표지연/중단 가능)


def _latest(con, keyword, min_age_days=0):
    """market_indicators 최신 (value, date). 비유한·없음 → (None, date|None).

    min_age_days>0: 최근 수집일 duplicate 를 제외하고 그만큼 오래된 행만 — 분기 FRED
    (capex)는 수집일에도 중복 저장돼 최신날짜가 '수집일'이 되는 것 차단 → 실제 관측일 표시.
    """
    if min_age_days:
        row = con.execute(
            "SELECT value, date FROM market_indicators WHERE keyword=? AND value IS NOT NULL "
            "AND date <= date('now', ?) ORDER BY date DESC LIMIT 1",
            (keyword, f"-{min_age_days} days")).fetchone()
    else:
        row = con.execute(
            "SELECT value, date FROM market_indicators "
            "WHERE keyword=? AND value IS NOT NULL ORDER BY date DESC LIMIT 1",
            (keyword,)).fetchone()
    if not row:
        return None, None
    return finite_or_none(row[0]), row[1]


def _label_liquidity(impulse, m2_yoy, ann6):
    if impulse is None:
        return "축적중", "M2 임펄스 미산출"
    if impulse > M2_IMPULSE_ACCEL:
        return "가속", f"M2 YoY 상승(임펄스 {impulse:+.2f})"
    if impulse < -M2_IMPULSE_ACCEL:
        return "감속", f"M2 YoY 하락(임펄스 {impulse:+.2f})"
    return "혼조", f"M2 YoY 횡보(임펄스 {impulse:+.2f})"


def _label_semi(chg_3m, chg_6m):
    """1층 시장 nowcast — 반도체 리더십."""
    if chg_3m is None or chg_6m is None:
        return "축적중", "SOXX/SPY 변화율 이력 축적 중(4~7개월 필요)"
    if chg_3m > 0 and chg_6m > 0:
        return "강화", f"SOXX/SPY 3M {chg_3m:+.1f}% / 6M {chg_6m:+.1f}%"
    if chg_3m < 0 and chg_6m < 0:
        return "피로", f"SOXX/SPY 3M {chg_3m:+.1f}% / 6M {chg_6m:+.1f}% (양쪽 음)"
    return "약화", f"SOXX/SPY 3M {chg_3m:+.1f}% / 6M {chg_6m:+.1f}% (엇갈림)"


def _label_capex(yoy, qoq_ann):
    """2층 실물 확인 — 분기 후행."""
    if yoy is None:
        return "미확인", "capex 관측 미확보"
    if yoy <= 0:
        return "둔화", f"capex YoY {yoy:+.1f}% (위축)"
    if qoq_ann is not None and qoq_ann < yoy:
        # 분기 가속(QoQ) < 연간(YoY) → 정점 둔화 조짐
        return "둔화", f"capex YoY {yoy:+.1f}% but 분기연율 {qoq_ann:+.1f}% (둔화 조짐)"
    if yoy > CAPEX_EXPAND_YOY:
        return "확장", f"capex YoY {yoy:+.1f}% / 분기연율 {qoq_ann if qoq_ann is None else f'{qoq_ann:+.1f}%'}"
    return "둔화", f"capex YoY {yoy:+.1f}% (약함)"


# 백테(backtest_type2_monitor) 검증 맥락 — 과신/무시 방지 정보성.
# ⚠️ 백테는 **시장 1층 근사**(집중고점=QQQ/SPY 분위수 + SOXX/SPY 피로, capex 2층 제외)이고
#    드로다운은 **월말 종가 기준** forward downside(일중 MDD 아님). 운영 '경계'는 +실물capex
#    3중이라 더 엄격 → 백테 수치는 상한 근사. horizon 단조 lift(1mo 약→3mo 강), -7%/3mo ~45%(lift~2).
_T2_CALIB = {
    "경계": ("백테(시장 1층 근사·월말종가, 2001~): 집중고점+반도체피로 후 2~3개월 −7% "
            "드로다운 ~45%(lift~2). 운영 경계는 +실물capex 확인이라 더 엄격 · 정보성·룰화 부적합"),
    "관찰": "백테: 예측력 낮음(lift<1) — 경계만 신뢰",
    "없음": "",
}


def _type2_lead(semi_label, capex_label, bubble_z, qqq_spy_30d):
    """괴리 매트릭스(시장 1층 × 실물 2층 × 집중) → 없음/관찰/경계.

    실물은 분기·후행이라 *확인용*: 시장만 꺾이면 '관찰', 실물·집중이 확인하면 '경계'.
    """
    market_weak = (semi_label in ("약화", "피로")
                   or (qqq_spy_30d is not None and qqq_spy_30d < QQQ_SPY_WEAK))
    real_weak = (capex_label == "둔화")
    conc_high = (bubble_z is not None and bubble_z >= BUBBLE_HIGH_Z)

    if not conc_high:
        return "없음", "집중도 정상 — capex 피로 신호 무의미"
    if market_weak and real_weak:
        return "경계", "시장(반도체)·실물(capex) 동반 꺾임 + 집중 고점 — 확정 피로"
    if market_weak:
        return "관찰", "시장 선(先) 약화 + 집중 고점 (실물 미확인 — 거짓경보 가능)"
    if real_weak:
        return "관찰", "실물 capex 둔화 + 집중 고점 (시장 미반영 — 후행 신중)"
    return "없음", "시장·실물 모두 건강 — capex 주도 정상"


def assess_liquidity_capex(con=None) -> dict:
    """L2 정보성 종합. con 없으면 자체 연결. 매매 미연결(정보성)."""
    from database import get_connection
    own = con is None
    if own:
        con = get_connection()
    try:
        impulse, _ = _latest(con, "M2_YOY_IMPULSE_3M")
        m2_yoy, _ = _latest(con, "M2_YOY")
        ann6, _ = _latest(con, "M2_6M_ANN")
        chg_3m, _ = _latest(con, "SOXX_SPY_3M_CHANGE")
        chg_6m, _ = _latest(con, "SOXX_SPY_6M_CHANGE")
        # capex(분기): 수집일 duplicate 제외 → 실제 FRED 관측일(분기말)을 asof 로.
        cx_yoy, cx_asof = _latest(con, "CAPEX_INFO_EQUIP_SW_YOY", min_age_days=35)
        cx_qoq, _ = _latest(con, "CAPEX_INFO_EQUIP_SW_QOQ_ANN")
        bubble_z, _ = _latest(con, "BUBBLE_Z")
        qqq_spy_30d, _ = _latest(con, "QQQ_SPY_30D_CHANGE")
    finally:
        if own:
            con.close()

    liq_l, liq_r = _label_liquidity(impulse, m2_yoy, ann6)
    semi_l, semi_r = _label_semi(chg_3m, chg_6m)
    cap_l, cap_r = _label_capex(cx_yoy, cx_qoq)
    # P3: capex 관측 노후(>210일 — 분기+발표지연 정상치 초과) → 미확인 강등(신선도 철학 정합)
    if cx_asof:
        from datetime import date as _date
        try:
            _age = (_date.today() - _date.fromisoformat(cx_asof)).days
            if _age > CAPEX_STALE_DAYS:
                cap_l = "미확인"
                cap_r = f"capex 관측 오래됨({cx_asof}, {_age}일 — 발표 지연/중단 가능)"
        except (ValueError, TypeError):
            pass
    t2_l, t2_r = _type2_lead(semi_l, cap_l, bubble_z, qqq_spy_30d)

    return {
        "liquidity":  {"label": liq_l, "reason": liq_r,
                       "m2_yoy": m2_yoy, "impulse": impulse, "ann6": ann6},
        "semi":       {"label": semi_l, "reason": semi_r,
                       "chg_3m": chg_3m, "chg_6m": chg_6m},
        "capex":      {"label": cap_l, "reason": cap_r,
                       "yoy": cx_yoy, "qoq_ann": cx_qoq, "asof": cx_asof},
        "type2_lead": {"label": t2_l, "reason": t2_r,
                       "calib": _T2_CALIB.get(t2_l, ""),
                       "bubble_z": bubble_z, "qqq_spy_30d": qqq_spy_30d},
    }
