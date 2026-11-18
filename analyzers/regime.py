# ══════════════════════════════════════════════════════════════════════
# analyzers/regime.py
#
# 크로노스 함대 레짐 판정 엔진
# DB에서 최신 지표를 읽어 0~4순위 룰을 판정하고
# 매매 지시서(action_items)를 생성한 뒤 regime_log에 저장한다.
#
# 사용법:
#   from analyzers.regime import run_regime
#   result = run_regime()
#
# 변경 이력:
#   v4.0  2026-04-07  vix_weather 판정 추가 (순항/경계/태풍)
#                     gear_state 필드 추가 (standby/scout_qqq/main_qqq/main_qld)
#                     SEMI_SIGNALS 3종 판정 추가
#                     QLD 컷로스 상태 판정 추가
#                     역VIX 트리거 상태 추가
#                     MDD -15% 경보 단계 추가
#                     Annex D 신호등 세분화 (yellow_deep 추가)
#                     극단 공포 합류 예외 판정 추가
# ══════════════════════════════════════════════════════════════════════

import sqlite3
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from analyzers.regime_source_kernels import judge_icsa, judge_nfci, judge_indeed, judge_vix_term
from numeric_utils import finite_or_none  # N1: 읽기 경계 NaN/inf 차단
from database import (
    get_connection, db_session, save_hysteresis,
    get_current_factor_position, save_factor_position,
    get_active_ammo_snapshot, save_ammo_snapshot, release_ammo_snapshot,
    kst_today,
)
from config import (
    ADAPTIVE_GROWTH_POLICY,
    MDD_LEVELS,                # ← DB_PATH 제거
    PORTFOLIO_TICKERS,
    BUFFER_INDICATORS,
    VIX_WEATHER,
    MOVE_THRESHOLDS,
    SAHM_THRESHOLDS,
    HY_THRESHOLDS,
    MACRO_LIGHT_RULES,
    QLD_CUTLOSS,
    REVERSE_VIX,
    SEMI_SIGNALS,
    EXTREME_FEAR,
    GEAR_STATES,
    SKEW_BRAKE,
    FACTOR_ROTATION,
    HOURGLASS,
    WHIPSAW_FILTER,
    TLH_CONFIG,                # ★ v4.7 Phase4-① 상시 세금 추수 (§2-F)
    LIVE_STRATEGY_POLICY,
)


# ──────────────────────────────────────────────
# 내부 헬퍼: DB에서 최신값 단건 조회
# ──────────────────────────────────────────────

def _get_latest(keyword: str, limit: int = 1, business_days_only: bool = False) -> list:
    """
    DB에서 특정 키워드의 최신값 N개를 리스트로 반환하는 공통 헬퍼.
    'with' 문을 사용하여 DB 연결과 해제를 안전하게 처리합니다.

    business_days_only=True 면 주말 행(토·일 — collect_all 의 금요일 값
    복제) 제외 → limit 이 "영업일 수" 의미를 가진다.
    """
    bd = "AND strftime('%w', date) NOT IN ('0','6') " if business_days_only else ""
    try:
        with get_connection() as con:
            cur = con.execute(
                f"SELECT value FROM market_indicators "
                f"WHERE keyword=? AND date <= ? {bd}"
                f"ORDER BY date DESC LIMIT ?",
                (keyword, kst_today().isoformat(), limit)
            )
            # 결과가 (value,) 형태의 튜플 리스트이므로 float만 추출.
            # N1: NaN/inf 는 None 처럼 강등(드롭) — `nan>=threshold→False` 위장 차단.
            return [f for f in (finite_or_none(row[0]) for row in cur.fetchall())
                    if f is not None]
    except Exception as e:
        print(f"[DB Error] {keyword} 조회 실패: {e}")
        return []

def _get(keyword: str) -> float | None:
    """최신값 1개만 반환 (기존 기능 유지)"""
    res = _get_latest(keyword, 1)
    return res[0] if res else None

def _get_ma5(keyword: str) -> float | None:
    """
    최근 5거래일 평균값 계산 (이평선 필터용).
    데이터가 5개 미만이면 최신값이라도 반환하여 로직 끊김을 방지합니다.

    v2026.06.13: 주말 복제 행 제외 — 금요일 값이 3중 가중되던 버그
    (역VIX 복합 조건의 PC_EQUITY MA5 왜곡) 수정.
    """
    res = _get_latest(keyword, 5, business_days_only=True)
    if not res:
        return None

    # 데이터가 5개 미만일 경우 가용한 데이터만으로 평균 산출 (Fallback)
    return sum(res) / len(res)


def _get_qqq_sma() -> dict:
    """
    qqq_sma 테이블에서 최신 판정 결과를 반환.

    Returns:
        {"status": str, "consec_days": int, "diff_pct": float} 또는 빈 dict
    """
    try:
        con = get_connection()
        cur = con.execute(
            "SELECT status, consec_days, diff_pct FROM qqq_sma "
            "WHERE date <= ? ORDER BY date DESC LIMIT 1",
            (kst_today().isoformat(),),
        )
        row = cur.fetchone()
        con.close()
        if row:
            return {"status": row[0], "consec_days": row[1], "diff_pct": row[2]}
        return {}
    except Exception:
        return {}


def _get_hysteresis(indicator: str) -> str:
    """
    hysteresis_state 테이블에서 indicator의 최신 상태를 반환.

    Args:
        indicator : 지표 키워드

    Returns:
        "ACTIVE" 또는 "INACTIVE"
    """
    try:
        con = get_connection()
        cur = con.execute(
            "SELECT state FROM hysteresis_state "
            "WHERE indicator=? AND date <= ? ORDER BY date DESC LIMIT 1",
            (indicator, kst_today().isoformat())
        )
        row = cur.fetchone()
        con.close()
        return row[0] if row else "INACTIVE"
    except Exception:
        return "INACTIVE"


def _get_hysteresis_triggered_at(indicator: str) -> str | None:
    """
    현재 ACTIVE 구간의 격발일(YYYY-MM-DD) 반환.

    save_hysteresis 는 INACTIVE→ACTIVE 전환일에만 triggered_at 을 기록하므로
    가장 최근 non-null triggered_at = 현 구간의 시작일. 없으면 None.
    (§4-3 60일 자동 만료 등 경과일 계산용 — v2026.06.12)
    """
    try:
        con = get_connection()
        cur = con.execute(
            "SELECT triggered_at FROM hysteresis_state "
            "WHERE indicator=? AND triggered_at IS NOT NULL AND date <= ? "
            "ORDER BY date DESC LIMIT 1",
            (indicator, kst_today().isoformat())
        )
        row = cur.fetchone()
        con.close()
        return row[0] if row else None
    except Exception:
        return None


def _get_current_holdings() -> dict:
    """
    **권위 스냅샷(load_authoritative_portfolio_snapshot)** 의 보유 비중만 반환.

    Returns:
        {"QLD": 20.0, "RSSB": 20.0, ...} 형태의 딕셔너리 (없으면 {})

    v2026.06.19 권위 불변식 ①: portfolio_holdings 의 `MAX(date)` 직접 조회 폐기.
    그 경로는 전량 매도 후에도 과거 보유를 '현재'로 오인(발행 안 된 행) → 게이트가
    보는 권위 메타와 보유값 경로가 갈라진다. 단일 권위 경로로 통일.
    데이터 없으면 {} (목표 비중 위장 금지). 신선도/dirty 는 holdings_snapshot_status().
    """
    try:
        from database import load_authoritative_portfolio_snapshot
        return load_authoritative_portfolio_snapshot().get("holdings") or {}
    except Exception:
        return {}


def holdings_snapshot_status() -> dict:
    """보유 스냅샷의 권위 상태(Phase A) — 비중 기반 지시 사용 가능 여부 판정용.

    load_authoritative_portfolio_snapshot 기반: found/dirty + 영업일 경과 →
    usable_for_actions (complete · 비오염 · 2영업일 이내). 없으면 blocked.
    """
    try:
        from database import load_authoritative_portfolio_snapshot
        auth = load_authoritative_portfolio_snapshot()
    except Exception:
        return {"status": "blocked", "usable_for_actions": False,
                "reason": "스냅샷 조회 실패"}
    if not auth.get("found"):
        return {"status": "blocked", "usable_for_actions": False,
                "date": None, "dirty": False, "reason": "권위 스냅샷 발행 이력 없음"}
    age = _business_days_between(auth.get("date"), date.today().isoformat())
    integrity_ok = auth.get("integrity_ok", True)
    # S2: integrity_ok=False(행 정합 깨짐)도 행동 차단 — dirty/stale/발행없음과 동급
    usable = (not auth.get("dirty")) and (age is not None and age <= 2) and integrity_ok
    return {"status": ("dirty" if auth.get("dirty")
                       else ("corrupt" if not integrity_ok else "complete")),
            "usable_for_actions": usable, "date": auth.get("date"),
            "dirty": bool(auth.get("dirty")), "age_business_days": age,
            "integrity_ok": integrity_ok,
            "reason": ("" if usable else
                       ("거래 변경 후 미재수집(dirty)" if auth.get("dirty")
                        else ("행 정합 깨짐(integrity_ok=False)" if not integrity_ok
                              else f"스냅샷 {age}영업일 경과(>2)")))}


def _business_days_between(d0: str | None, d1: str | None) -> int | None:
    """d0~d1 사이 영업일 수(주말 제외, 근사). 파싱 실패 시 None."""
    if not d0 or not d1:
        return None
    try:
        a = date.fromisoformat(d0[:10]); b = date.fromisoformat(d1[:10])
    except ValueError:
        return None
    if b < a:
        return 0
    n, cur = 0, a
    while cur < b:
        cur += timedelta(days=1)
        if cur.weekday() < 5:
            n += 1
    return n


def _get_manual(keyword: str) -> float | None:
    """
    manual_indicators 테이블에서 keyword의 최신값을 반환.
    극단공포 합류 예외 판정(Bull-Bear Spread)에 사용.

    Args:
        keyword : 수동 입력 키워드

    Returns:
        float 값 또는 None
    """
    try:
        con = get_connection()
        from indicator_registry import HISTORICAL_MANUAL_KEYS
        if keyword in HISTORICAL_MANUAL_KEYS:
            from indicator_observations import read_effective_observation
            try:
                observation = read_effective_observation(con, keyword, as_of=kst_today().isoformat(), purpose="DECISION")
                return observation["value"] if observation["usable"] else None
            finally:
                con.close()
        cur = con.execute(
            "SELECT value FROM manual_indicators "
            "WHERE keyword=? AND date <= ? ORDER BY date DESC LIMIT 1",
            (keyword, kst_today().isoformat())
        )
        row = cur.fetchone()
        con.close()
        return float(row[0]) if row else None
    except Exception:
        return None


# ──────────────────────────────────────────────
# 히스테리시스 판정
# ──────────────────────────────────────────────

def _judge_hysteresis(keyword: str, value: float, direction: str, tiers: list) -> str:
    """
    히스테리시스 버퍼 로직으로 지표 상태를 판정.

    Args:
        keyword   : 지표 키워드
        value     : 현재값
        direction : "above" / "below"
        tiers     : config의 tiers 리스트

    Returns:
        "ACTIVE" 또는 "INACTIVE"
    """
    prev_state = _get_hysteresis(keyword)

    for tier in tiers:
        enter = tier["enter"]
        exit_ = tier["exit"]

        if direction == "above":
            triggered = value >= exit_ if prev_state == "ACTIVE" else value >= enter
        else:
            triggered = value <= exit_ if prev_state == "ACTIVE" else value <= enter

        if triggered:
            return "ACTIVE"

    return "INACTIVE"


# ──────────────────────────────────────────────
# v2026.06.16: 적응형(롤링 분위수) 임계 — 구조적으로 드리프트한 지표용
#
# 고정 enter/exit 가 현 레짐과 동떨어져 '상시 경보'가 되는 SKEW/TNX/UMCSENT 는
# BUFFER_INDICATORS 에 "adaptive": True. 최근 3년 분위수로 tier 를 산출해
# "최근 대비 상위/하위 몇 %"로 자가 보정한다(레짐 바뀌면 임계도 따라감).
# 데이터 부족(<252영업일) 시 고정 tiers 로 안전 fallback. 물리적 절대 지표
# (VIX/HY/SAHM/MOVE/STLFSI4)는 adaptive 미지정 → 고정 유지(개구리 삶기 방지).
# ──────────────────────────────────────────────

_ADAPTIVE_LOOKBACK_DAYS = 1095   # 3년
_ADAPTIVE_MIN_N         = 252    # 영업일 1년 미만이면 고정 fallback


def _percentile(sorted_vals: list, p: float):
    """오름차순 리스트의 p(0~100) 분위수 (선형보간)."""
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * (p / 100.0)
    lo = int(k)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def _adaptive_tiers(keyword: str, direction: str, base_tiers: list) -> list:
    """롤링 3년 분위수 기반 (위험/주의) tier. 데이터 부족 시 base_tiers fallback.

    above : 위험 enter p90·exit p82 / 주의 enter p75·exit p67
    below : 위험 enter p10·exit p18 / 주의 enter p25·exit p33
    (exit 은 정상 쪽 — 히스테리시스. 라벨은 base_tiers 유지.)
    """
    try:
        con = get_connection()
        try:
            rows = con.execute(
                "SELECT value FROM market_indicators "
                "WHERE keyword=? AND date >= date('now', ?) "
                "  AND date <= ? "
                "  AND strftime('%w', date) NOT IN ('0','6') "
                "ORDER BY value",
                (keyword, f"-{_ADAPTIVE_LOOKBACK_DAYS} days", kst_today().isoformat()),
            ).fetchall()
        finally:
            con.close()
        vals = [r[0] for r in rows if r[0] is not None]
        if len(vals) < _ADAPTIVE_MIN_N:
            return base_tiers
        cuts = [(90, 82), (75, 67)] if direction == "above" else [(10, 18), (25, 33)]
        out = []
        for lbl_src, (pe, px) in zip(base_tiers, cuts):
            out.append({"label": lbl_src["label"],
                        "enter": round(_percentile(vals, pe), 4),
                        "exit":  round(_percentile(vals, px), 4)})
        return out
    except Exception:
        return base_tiers


# ──────────────────────────────────────────────
# ★ v4.0 신규: VIX 기상도 판정 (§3-A)
# ──────────────────────────────────────────────

def _judge_vix_weather(vix: float | None, qqq_above_sma20: bool,
                        qqq_above_sma60: bool,
                        layer0_active: int = 0) -> str:
    """
    VIX 기상도를 판정한다 (현행 임계값: 20/26/38/48).

    🟢 cruise:        VIX < 20            — 평시 적립
    🟡 caution:       VIX 20~26           — Layer 0 활성 시에만 듀얼 모멘텀 격발
    🟠 danger:        VIX 26~38           — 전시 대비 (구 caution)
    🔴 storm:         VIX 38~48           — 원칙적 신규 매수 중지
    🚨 emergency:     VIX ≥ 48            — 딥바이 프로토콜 강제 검토
    🔵 counterattack: 태풍 후 QQQ 20/60 돌파 + VIX < 20

    Args:
        vix            : 현재 VIX 값
        qqq_above_sma20: QQQ가 20일선 위에 있는지
        qqq_above_sma60: QQQ가 60일선 위에 있는지
        layer0_active  : Annex D Layer 0 활성 여부 (0/1)
                         caution(20~26) 단계는 Layer 0 활성 시에만 격발

    Returns:
        "cruise" / "caution" / "danger" / "storm" / "emergency" / "counterattack"
    """
    if vix is None:
        return "cruise"

    # 반격: QQQ 20일/60일 돌파 + VIX cruise 복귀 (태풍 이후)
    if qqq_above_sma20 and qqq_above_sma60 and vix < VIX_WEATHER["cruise"]:
        prev_vix_state = _get_hysteresis("VIX")
        if prev_vix_state == "ACTIVE":
            return "counterattack"

    if vix >= VIX_WEATHER["emergency"]:   # ≥ 48
        return "emergency"
    elif vix >= VIX_WEATHER["danger"]:    # 38~48
        return "storm"
    elif vix >= VIX_WEATHER["caution"]:   # 26~38
        return "danger"
    elif vix >= VIX_WEATHER["cruise"]:    # 20~26
        # v2026.05.22 신규: Layer 0 활성 시에만 caution 격발
        # 비활성 시는 평시 룰 유지 (VIX 노이즈 가능성)
        return "caution" if layer0_active else "cruise"
    else:                                  # < 20
        return "cruise"


# ──────────────────────────────────────────────
# ★ v4.0 신규: Annex D 거시 신호등 세분화
# ──────────────────────────────────────────────

def _judge_macro_light(hy: float | None, sahm: float | None) -> str:
    """
    거시 신호등을 green / yellow / yellow_deep / red 로 판정.

    Args:
        hy   : HY 스프레드
        sahm : 샴룰 값

    Returns:
        "red" / "yellow_deep" / "yellow" / "green"
    """
    if hy is None and sahm is None:
        return "green"

    # Red: 샴룰 ≥ 0.5 OR HY ≥ 6.0%
    if (sahm is not None and sahm >= SAHM_THRESHOLDS["recession"]) or \
       (hy is not None and hy >= HY_THRESHOLDS["danger"]):
        return "red"

    # Yellow 심화: HY 5.0~6.0% AND 샴룰 < 0.5
    if hy is not None and HY_THRESHOLDS["caution"] <= hy < HY_THRESHOLDS["danger"]:
        if sahm is None or sahm < SAHM_THRESHOLDS["recession"]:
            return "yellow_deep"

    # Yellow: 샴룰 0.25~0.5 OR HY 3.5~5.0%
    sahm_yellow = sahm is not None and sahm >= SAHM_THRESHOLDS["watch"]
    hy_yellow   = hy is not None and hy >= HY_THRESHOLDS["stable"]
    if sahm_yellow or hy_yellow:
        return "yellow"

    return "green"


# ──────────────────────────────────────────────
# ★ v4.0 신규: SEMI 신호 판정 (§22-C)
# ──────────────────────────────────────────────

def _judge_semi_signals(vix: float | None, sahm: float | None,
                         move: float | None, hy: float | None,
                         qqq_above_sma60: bool) -> dict:
    """
    준 숏 SEMI 신호 3종을 판정한다.

    Returns:
        {
            "signal1": bool,  # VIX>40 + QQQ60일선 하향
            "signal2": bool,  # 샴룰≥0.5
            "signal3": bool,  # MOVE≥130 + HY≥5%
            "active":  list,  # 발동 중인 신호 레이블 목록
        }
    """
    s1_cfg = SEMI_SIGNALS["signal1"]
    s2_cfg = SEMI_SIGNALS["signal2"]
    s3_cfg = SEMI_SIGNALS["signal3"]

    signal1 = (
        vix is not None and vix > s1_cfg["vix_min"] and
        not qqq_above_sma60
    )
    signal2 = (
        sahm is not None and sahm >= s2_cfg["sahm_min"]
    )
    signal3 = (
        move is not None and move >= s3_cfg["move_min"] and
        hy is not None and hy >= s3_cfg["hy_min"]
    )

    active = []
    if signal1:
        active.append(s1_cfg["label"])
    if signal2:
        active.append(s2_cfg["label"])
    if signal3:
        active.append(s3_cfg["label"])

    return {
        "signal1": signal1,
        "signal2": signal2,
        "signal3": signal3,
        "active":  active,
    }


# ──────────────────────────────────────────────
# ★ v4.7 신규: MOVE 중간 단계 판정 (§4-1)
# ──────────────────────────────────────────────

def _get_tlt_1m() -> float | None:
    """
    market_indicators 테이블의 TLT 가격으로 1M 수익률(%) 계산.
    최근 22거래일 가격 중 최신가와 21거래일 전 가격의 비율.

    v2026.06.13: 주말 복제 행 제외 — 22행이 달력일(≈15거래일)로 압축돼
    MOVE 밴드(§4-1 TLT↓ 격발)·인플레 특수(§6-b)·§4-3 입력의 "1M"이
    실제론 3주 변화율이던 버그 수정.

    Returns:
        1M 수익률 (%) 또는 None
    """
    try:
        con = get_connection()
        cur = con.execute(
            "SELECT value FROM market_indicators WHERE keyword='TLT' "
            "AND date <= ? "
            "AND strftime('%w', date) NOT IN ('0','6') "
            "ORDER BY date DESC LIMIT 22",
            (kst_today().isoformat(),),
        )
        rows = [float(r[0]) for r in cur.fetchall() if r[0] is not None]
        con.close()
        if len(rows) < 22:
            return None
        latest = rows[0]
        ago_21 = rows[21]
        if ago_21 == 0:
            return None
        return round((latest - ago_21) / ago_21 * 100, 2)
    except Exception as e:
        print(f"[DB Error] TLT 1M 계산 실패: {e}")
        return None


def _judge_move_band(move: float | None, tlt_1m: float | None,
                     holdings: dict) -> dict:
    """
    MOVE 중간 단계 판정 — 방법론 §4-1 MOVE Override.

    밴드 구분:
      - stable   (MOVE < 105): RSSB 정상 운용
      - caution  (105 ≤ MOVE < 115): RSSB 적립 제외 (매도 없음, 현 비중 유지)
      - trigger  (MOVE ≥ 115 AND TLT 1M < 0): RSSB 20%→15% 즉시 축소
      - trigger_hold (MOVE ≥ 115 AND TLT 1M ≥ 0): 디플레 위기 — 미발동 (모니터링)
      - extreme  (MOVE ≥ 140): SEMI 신호3 연동 (중복 지시 방지, 여기서는 밴드만 표기)

    히스테리시스:
      - 한 번 caution/trigger 진입 시, MOVE < 100 복귀 전까지 상태 유지
      - 재복귀 시 RSSB 20% 원상 복구

    자체 히스테리시스 키 'MOVE_BAND' (hysteresis_state 테이블).

    Args:
        move     : 현재 MOVE 값
        tlt_1m   : TLT 1M 수익률 (%) — None이면 trigger 판정 불가
        holdings : 현재 포트폴리오 보유 비중

    Returns:
        {
            "band":                 str,  # stable/caution/trigger/trigger_hold/extreme
            "active":               bool, # RSSB 축소 발동 (trigger만 True)
            "rssb_exclude":         bool, # RSSB 적립 제외 여부 (caution 이상)
            "release":              bool, # 이번 판정에서 해제 발생 여부
            "move":                 float | None,
            "tlt_1m":               float | None,
            "current_rssb":         float,
            "target_rssb_pct":      float,
            "reason":               str,
            "label":                str,
        }
    """
    cfg             = MOVE_THRESHOLDS
    release_th      = cfg["release"]       # 100
    stable_th       = cfg["stable"]        # 105
    caution_th      = cfg["caution"]       # 115 (== trigger lower)
    extreme_th      = cfg["extreme"]       # 140
    target_trigger  = cfg["rssb_target_on_trigger"]   # 15
    target_normal   = cfg["rssb_target_normal"]        # 20
    current_rssb    = holdings.get("RSSB", target_normal)

    base = {
        "band":             "stable",
        "active":           False,
        "rssb_exclude":     False,
        "release":          False,
        "move":             move,
        "tlt_1m":           tlt_1m,
        "current_rssb":     current_rssb,
        "target_rssb_pct":  target_normal,
    }

    prev_state = _get_hysteresis("MOVE_BAND")

    # MOVE 데이터 없음
    if move is None:
        return {**base,
            "reason": "MOVE 데이터 없음 — 판정 보류",
            "label":  "MOVE 데이터 없음",
        }

    # 1) 해제 체크 — ACTIVE 상태에서 MOVE < 100 복귀
    if prev_state == "ACTIVE" and move < release_th:
        return {**base,
            "release":         True,
            "target_rssb_pct": target_normal,
            "reason": (
                f"🔓 MOVE 밴드 해제 — MOVE {move:.1f} < {release_th} → "
                f"RSSB 원상 복구 ({current_rssb:.1f}%→{target_normal:.0f}%) + 적립 정상 재개"
            ),
            "label": f"🔓 해제 — MOVE {move:.1f} < {release_th}",
        }

    # 2) 밴드 분류 (MOVE 값 기준)
    if move >= extreme_th:
        # extreme — SEMI 신호3 가 별도 처리. 여기는 밴드 표기만.
        band = "extreme"
        active = tlt_1m is not None and tlt_1m < 0  # trigger 겸함
        target = target_trigger if active else current_rssb
        if tlt_1m is None:
            reason = (
                f"🔴 MOVE 극단 — MOVE {move:.1f} ≥ {extreme_th} "
                "(SEMI 신호3 연동) | TLT 1M 데이터 없음 — 축소 판정 보류"
            )
            label = f"🔴 극단 — MOVE {move:.1f} (SEMI3)"
        elif tlt_1m < 0:
            reason = (
                f"🔴 MOVE 극단 + TLT 1M {tlt_1m:+.2f}% — RSSB {current_rssb:.1f}%→"
                f"{target_trigger:.0f}% 즉시 축소 (SEMI 신호3 와 병행)"
            )
            label = f"🔴 극단 격발 — MOVE {move:.1f} / TLT {tlt_1m:+.1f}%"
        else:
            reason = (
                f"🟠 MOVE 극단 + TLT 1M {tlt_1m:+.2f}% ≥ 0 — "
                "디플레 위기 성격 → MOVE 축소 미발동 (SEMI 신호3 는 별도)"
            )
            label = f"🟠 극단 (미발동) — MOVE {move:.1f} / TLT+{tlt_1m:.1f}%"
        return {**base,
            "band":            band,
            "active":          active,
            "rssb_exclude":    True,
            "target_rssb_pct": target,
            "reason":          reason,
            "label":           label,
        }

    if move >= caution_th:  # 115 ≤ MOVE < 140
        if tlt_1m is None:
            return {**base,
                "band":            "trigger_hold",
                "active":          False,
                "rssb_exclude":    True,
                "target_rssb_pct": current_rssb,
                "reason": (
                    f"🟠 MOVE {move:.1f} ≥ {caution_th} — TLT 1M 데이터 없음 → "
                    "trigger 판정 보류. RSSB 적립 제외 유지."
                ),
                "label": f"🟠 경계 — MOVE {move:.1f} / TLT N/A",
            }
        if tlt_1m < 0:
            return {**base,
                "band":            "trigger",
                "active":          True,
                "rssb_exclude":    True,
                "target_rssb_pct": target_trigger,
                "reason": (
                    f"🔴 MOVE 격발 — MOVE {move:.1f} ≥ {caution_th} + "
                    f"TLT 1M {tlt_1m:+.2f}% < 0 → RSSB {current_rssb:.1f}%→"
                    f"{target_trigger:.0f}% 즉시 축소 "
                    f"(해제: MOVE < {release_th})"
                ),
                "label": f"🔴 격발 — MOVE {move:.1f} / TLT {tlt_1m:+.1f}%",
            }
        else:
            # MOVE ≥ 115 but TLT 1M ≥ 0 → 디플레 위기 — 미발동
            return {**base,
                "band":            "trigger_hold",
                "active":          False,
                "rssb_exclude":    True,
                "target_rssb_pct": current_rssb,
                "reason": (
                    f"🟠 MOVE {move:.1f} ≥ {caution_th} + TLT 1M {tlt_1m:+.2f}% ≥ 0 — "
                    "디플레 위기 성격 → 축소 미발동. RSSB 적립 제외만 유지."
                ),
                "label": f"🟠 경계 (미발동) — MOVE {move:.1f} / TLT+{tlt_1m:.1f}%",
            }

    if move >= stable_th:  # 105 ≤ MOVE < 115
        return {**base,
            "band":            "caution",
            "active":          False,
            "rssb_exclude":    True,
            "target_rssb_pct": current_rssb,
            "reason": (
                f"🟡 MOVE 경계 — MOVE {move:.1f} (105~115) → "
                "RSSB 적립 제외 (매도 없음). 115 돌파 모니터링."
            ),
            "label": f"🟡 경계 — MOVE {move:.1f} (적립 제외)",
        }

    # MOVE < 105: stable
    return {**base,
        "band":            "stable",
        "active":          False,
        "rssb_exclude":    False,
        "target_rssb_pct": target_normal,
        "reason":          f"✅ MOVE {move:.1f} < {stable_th} — RSSB 정상 운용",
        "label":           f"✅ 안정 — MOVE {move:.1f}",
    }


# ──────────────────────────────────────────────
# ★ v4.0 신규: QLD 컷로스 상태 판정 (§2-E)
# ──────────────────────────────────────────────

def _judge_qld_cutloss(holdings: dict, cutloss_mode: str = "peacetime") -> dict:
    """
    QLD 컷로스 룰 상태를 판정한다 (v2026.05.22 Phase 12-③ 조건부화).

    Args:
        holdings:     현재 보유 비중 dict
        cutloss_mode: 'peacetime' (30/20) / 'guarded' (25/15, Annex D Amber 이상)

    Returns:
        {
            "status":       str,   # "ok" / "cutloss_1" / "cutloss_2" / "skip"
            "current_pct":  float, # 현재 QLD 비중
            "mode":         str,   # 'peacetime' / 'guarded'
            "tier1_target": float, # 1차 컷로스 목표 % (30 또는 25)
            "tier2_target": float, # 2차 컷로스 목표 % (20 또는 15)
            "label":        str,
        }
    """
    from config import CUTLOSS_THRESHOLDS

    qld_pct = holdings.get("QLD", 20.0)
    # 모드별 임계값 선택
    t = CUTLOSS_THRESHOLDS.get(cutloss_mode, CUTLOSS_THRESHOLDS["peacetime"])
    tier1_target_pct = t["tier1"] * 100     # 30 또는 25
    tier2_target_pct = t["tier2"] * 100     # 20 또는 15
    no_cut_below_pct = t["no_cut_below"] * 100   # 20 또는 15

    mode_label = "평시" if cutloss_mode == "peacetime" else "🛡️ 경계"

    # 현재 비중이 미적용 임계 이하면 컷로스 미적용
    if qld_pct <= no_cut_below_pct:
        return {
            "status":      "skip",
            "current_pct": qld_pct,
            "mode":        cutloss_mode,
            "tier1_target": tier1_target_pct,
            "tier2_target": tier2_target_pct,
            "label":       f"QLD {qld_pct:.1f}% ≤ {no_cut_below_pct:.0f}% — "
                           f"{mode_label} 컷로스 미적용",
        }

    # SMA 상태 조회
    try:
        con = get_connection()
        cur = con.execute("""
            SELECT sma60_st, sma120_st FROM portfolio_etf
            WHERE ticker='QQQ'
            AND date = (SELECT MAX(date) FROM portfolio_etf
                        WHERE ticker='QQQ' AND date <= ?)
        """, (kst_today().isoformat(),))
        row = cur.fetchone()
        con.close()
        sma60_st  = row[0] if row else ""
        sma120_st = row[1] if row else ""
    except Exception:
        sma60_st = sma120_st = ""

    sma60_broken  = "붕괴" in (sma60_st or "")
    sma120_broken = "붕괴" in (sma120_st or "")

    if sma120_broken and qld_pct > tier2_target_pct:
        return {
            "status":       "cutloss_2",
            "current_pct":  qld_pct,
            "mode":         cutloss_mode,
            "tier1_target": tier1_target_pct,
            "tier2_target": tier2_target_pct,
            "label":        f"🚨 2차 컷로스 ({mode_label}) — QQQ 120일선 붕괴 → "
                            f"QLD {qld_pct:.1f}%→{tier2_target_pct:.0f}%",
        }
    elif sma60_broken and qld_pct > tier1_target_pct:
        return {
            "status":       "cutloss_1",
            "current_pct":  qld_pct,
            "mode":         cutloss_mode,
            "tier1_target": tier1_target_pct,
            "tier2_target": tier2_target_pct,
            "label":        f"⚠️ 1차 컷로스 ({mode_label}) — QQQ 60일선 붕괴 → "
                            f"QLD {qld_pct:.1f}%→{tier1_target_pct:.0f}%",
        }
    else:
        return {
            "status":       "ok",
            "current_pct":  qld_pct,
            "mode":         cutloss_mode,
            "tier1_target": tier1_target_pct,
            "tier2_target": tier2_target_pct,
            "label":        f"✅ QQQ 60일선 위 ({mode_label}) — "
                            f"QLD {qld_pct:.1f}% Let Run",
        }


def _sma_breakdown(status: str | None) -> bool | None:
    if status and "붕괴" in status:
        return True
    if status and "추세 유지" in status:
        return False
    return None


def _judge_adaptive_qld_cutloss(data_quality: dict, *, today: str) -> dict:
    """현재 생산 추세 제한은 QLD 보유량과 독립적으로 판정한다."""
    from database import load_latest_strategy_policy_snapshot

    caps = ADAPTIVE_GROWTH_POLICY["tactical_overrides"]["cutloss_qld_caps"]
    thresholds = {"tier1_target": caps["cutloss_1"] * 100,
                  "tier2_target": caps["cutloss_2"] * 100}
    freshness = (data_quality.get("price_freshness") or {}).get("QQQ_PRICE") or {}
    age = finite_or_none(freshness.get("age_sessions"))
    observed = freshness.get("observation_date")
    completed = freshness.get("latest_completed_session_date")
    row = None
    if observed and observed == completed and age == 0:
        try:
            with db_session(write=False) as con:
                row = con.execute("""
                    SELECT price_asof, price, sma60_st, sma120_st
                    FROM portfolio_etf
                    WHERE ticker='QQQ' AND date<=?
                    ORDER BY date DESC LIMIT 1
                """, (today,)).fetchone()
        except sqlite3.Error:
            pass
    if row and row[0] == observed and (finite_or_none(row[1]) or 0) > 0:
        broken60, broken120 = _sma_breakdown(row[2]), _sma_breakdown(row[3])
        if broken120 is True:
            status = "cutloss_2"
            label = f"QQQ 120일선 훼손 · QLD 상한 {thresholds['tier2_target']:g}%"
        elif broken120 is False and broken60 is not None:
            status = "cutloss_1" if broken60 else "ok"
            label = (f"QQQ 60일선 훼손 · QLD 상한 {thresholds['tier1_target']:g}%"
                     if broken60 else "QQQ 60·120일선 유지 · 추세 컷로스 해제")
        else:
            status = None
        if status:
            return {**thresholds, "status": status, "evidence_status": "CONFIRMED",
                    "price_asof": observed, "label": label}

    # 미확인 입력으로 상한을 완화하지 않는다. 기존 저장 정책에서 확인된 단계만
    # 유지하며 새 위험 축소나 회복을 추정하지 않는다.
    try:
        prior = load_latest_strategy_policy_snapshot() or {}
    except sqlite3.Error:
        prior = {}
    prior_cap = ((prior.get("qld_effective_cap") or {}).get("candidates") or {}).get("cutloss")
    status = next((stage for stage, cap in caps.items() if cap == prior_cap), "unknown")
    retained = status in caps
    prior_signal = prior.get("adaptive_cutloss") or {}
    label = (f"QQQ 추세 확인 대기 · 직전 QLD 상한 {caps[status] * 100:g}% 유지"
             if retained else "QQQ 추세 확인 대기 · QLD 신규매수 보류")
    return {**thresholds, "status": status,
            "evidence_status": "RETAINED" if retained else "UNAVAILABLE",
            "price_asof": prior_signal.get("price_asof") if retained else None,
            "label": label}


# ──────────────────────────────────────────────
# ★ v4.0 신규: 역VIX 트리거 상태 판정
# ──────────────────────────────────────────────

def _judge_reverse_vix(vix: float | None, pc_equity: float | None) -> dict:
    """
    역VIX 트리거 발동 여부를 판정한다.

    Returns:
        {
            "active": bool,
            "reason": str,
            "label":  str,
        }
    """
    cfg = REVERSE_VIX

    # 조건 A: VIX > 40 단독
    if vix is not None and vix > cfg["vix_solo"]:
        return {
            "active": True,
            "reason": f"VIX {vix:.1f} > {cfg['vix_solo']} (단독 발동)",
            "label":  f"🔥 역VIX 발동 — VIX {vix:.1f} (오버슈팅 수확 기회)",
        }

    # 조건 B: VIX > 35 + PC_EQUITY MA5 ≥ 0.85
    # PC_EQUITY MA5는 단일값으로 근사 (실제로는 5일 평균 필요)
    # 실제 5일 평균값 가져오기
    pc_ma5 = _get_ma5("PC_EQUITY")

    if (vix is not None and vix > cfg["vix_combo"] and
            pc_ma5 is not None and pc_ma5 >= cfg["pc_equity_ma5"]):
        return {
            "active": True,
            "reason": f"VIX {vix:.1f} > {cfg['vix_combo']} + PC_EQUITY MA5 {pc_ma5:.2f} ≥ {cfg['pc_equity_ma5']}",
            "label":  f"🔥 역VIX 발동 (복합) — VIX {vix:.1f} + PC MA5 {pc_ma5:.2f}",
        }

    return {
        "active": False,
        "reason": "",
        "label":  f"역VIX 미발동 — VIX {f'{vix:.1f}' if vix else 'N/A'} (기준: {cfg['vix_solo']} 미달)",
    }
    
# ──────────────────────────────────────────────
# ★ v4.7 신규: SKEW 감속 장치 판정 (§2-B)
# ──────────────────────────────────────────────

def _judge_skew_brake(skew: float | None, qqq_mdd: float | None) -> dict:
    """
    SKEW 감속 장치 발동 여부를 판정한다.

    방법론 §2-B (임계값은 config.SKEW_BRAKE — v2026.06.16 재보정 155/144):
      - SKEW ≥ trigger(155) 진입 → 해당 월 Medium/Heavy 투입분 50% 축소, 축소분 SGOV 비축
      - SKEW < release(144) 복귀 → 정상 복귀, 비축분 다음 투입에 합산
      - MDD -20% 가속 진입 시 SKEW 감속 즉시 무효화

    자체 히스테리시스 키 'SKEW_BRAKE'를 hysteresis_state 테이블에 저장.
    (BUFFER_INDICATORS의 SKEW 키와 임계값이 달라 별도 추적)

    Returns:
        {
            "active":         bool,
            "override":       bool,  # MDD -20% 진입으로 강제 해제 여부
            "reduction_rate": float, # 축소 비율 (0.5 = 50%)
            "label":          str,
        }
    """
    cfg = SKEW_BRAKE
    override_mdd = qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level2"]

    # MDD -20% 가속 진입 시 즉시 무효화
    if override_mdd:
        return {
            "active":         False,
            "override":       True,
            "reduction_rate": 0.0,
            "label":          (
                f"⚡ SKEW 감속 무효화 — QQQ MDD {qqq_mdd*100:.1f}% "
                "(2단계 가속 진입 — 전 실탄 투하 우선)"
            ),
        }

    if skew is None:
        return {
            "active":         False,
            "override":       False,
            "reduction_rate": 0.0,
            "label":          "SKEW 데이터 없음",
        }

    prev = _get_hysteresis("SKEW_BRAKE")

    # 히스테리시스: ACTIVE 상태면 release(144)까지 유지, INACTIVE면 trigger(155) 돌파 시 진입
    if prev == "ACTIVE":
        still_active = skew >= cfg["release"]
    else:
        still_active = skew >= cfg["trigger"]

    if still_active:
        # v2026.06.12: 신규 돌파(≥trigger)와 히스테리시스 유지(release~trigger)
        # 라벨 구분 — 유지 중인데 "(release~trigger 값) ≥ trigger"로 거짓 표기되던 문제 수정
        if skew >= cfg["trigger"]:
            _state_txt = f"SKEW {skew:.1f} ≥ {cfg['trigger']} 돌파"
        else:
            _state_txt = (f"SKEW {skew:.1f} — 히스테리시스 유지 "
                          f"(발동 {cfg['trigger']} 이후 해제 {cfg['release']} 미달)")
        return {
            "active":         True,
            "override":       False,
            "reduction_rate": cfg["reduction_rate"],
            "label":          (
                f"🐢 SKEW 감속 발동 — {_state_txt} "
                f"→ Medium/Heavy 월 투입분 {int(cfg['reduction_rate']*100)}% 축소, 축소분 SGOV 비축 "
                f"(해제: SKEW < {cfg['release']})"
            ),
        }
    else:
        return {
            "active":         False,
            "override":       False,
            "reduction_rate": 0.0,
            "label":          f"✅ SKEW 정상 — SKEW {skew:.1f} (발동 기준 {cfg['trigger']} 미달)",
        }


# ──────────────────────────────────────────────
# ★ v4.7 신규: 팩터 순환 기동 판정 (§2-H)
# ──────────────────────────────────────────────

def _get_etf_returns(ticker: str) -> dict:
    """
    portfolio_etf 테이블에서 최신 3M/6M 수익률을 반환.

    Returns:
        {"ret_3m": float|None, "ret_6m": float|None, "date": str|None}
    """
    try:
        con = get_connection()
        cur = con.execute("""
            SELECT date, ret_3m, ret_6m FROM portfolio_etf
            WHERE ticker=? AND date <= ? ORDER BY date DESC LIMIT 1
        """, (ticker, kst_today().isoformat()))
        row = cur.fetchone()
        con.close()
        if row:
            return {"date": row[0], "ret_3m": row[1], "ret_6m": row[2]}
    except Exception as e:
        print(f"[DB Error] {ticker} 수익률 조회 실패: {e}")
    return {"date": None, "ret_3m": None, "ret_6m": None}


def _days_since(date_str: str | None, today_str: str) -> int | None:
    """date_str부터 today_str까지 경과 일수. None이면 None."""
    if not date_str:
        return None
    try:
        from datetime import date as _date
        d0 = _date.fromisoformat(date_str)
        d1 = _date.fromisoformat(today_str)
        return (d1 - d0).days
    except Exception:
        return None


def _judge_factor_rotation(priority: int, today_str: str) -> dict:
    """
    팩터 순환 기동 (AVUV ↔ QUAL) 판정 — 방법론 §2-H.

    규칙:
      - 우량주 대피 (AVUV→QUAL): HY ≥ 4.5% AND AVUV 3M<SPY AND AVUV 6M<SPY
      - 소형주 진격 (QUAL→AVUV): HY < 4.0% AND AVUV 3M>SPY AND AVUV 6M>SPY
                                 AND RSP 3M > SPY 3M (RSP/SPY 비율 상승)
      - 스위칭 후 최소 2개월(≈60일) 유지 — 역스위칭 방지
      - 회색지대 (HY 4.0~4.5% 또는 모멘텀 엇갈림): 현 포지션 유지
      - 전시 (priority 0/1/2, MDD ≤ -10%): 신규 스위칭 중단
      - Override: HY ≥ 4.5% + 모멘텀 열위 충족 시 월말 기다리지 않고 즉시 QUAL

    Args:
        priority   : 0~4 (전시 체제 여부 판정용)
        today_str  : 오늘 날짜 (YYYY-MM-DD)

    Returns:
        {
            "current_position":   "AVUV" or "QUAL",
            "target_position":    "AVUV" / "QUAL" / "HOLD",
            "switch_needed":      bool,
            "gray_zone":          bool,
            "war_block":          bool,          # 전시 잠금 여부
            "hold_remaining_days": int | None,   # 최소 유지 잔여일
            "override":           bool,          # 월중 즉시 발동 (HY 4.5% 돌파)
            "hy":                 float | None,
            "avuv_3m":            float | None,
            "avuv_6m":            float | None,
            "spy_3m":             float | None,
            "spy_6m":             float | None,
            "rsp_3m":             float | None,
            "reason":             str,
            "label":              str,
        }
    """
    cfg = FACTOR_ROTATION
    # config v4.6 스키마 변형 호환 — qual_entry/avuv_entry 형식 가정
    qual_cfg = cfg.get("qual_entry", {})
    avuv_cfg = cfg.get("avuv_entry", {})
    hy_retreat = qual_cfg.get("hy_min",  4.5)   # 우량주 대피 임계
    hy_advance = avuv_cfg.get("hy_max",  4.0)   # 소형주 진격 임계
    min_hold_m = cfg.get("min_hold_months", 2)

    # 현재 포지션 조회
    cur = get_current_factor_position()
    current_pos = cur.get("position", "AVUV")
    switched_at = cur.get("switched_at")

    # 지표 수집
    hy       = _get("HY_SPREAD")
    avuv_r   = _get_etf_returns("AVUV")
    spy_r    = _get_etf_returns("SPY")
    rsp_r    = _get_etf_returns("RSP")
    avuv_3m  = avuv_r["ret_3m"]
    avuv_6m  = avuv_r["ret_6m"]
    spy_3m   = spy_r["ret_3m"]
    spy_6m   = spy_r["ret_6m"]
    rsp_3m   = rsp_r["ret_3m"]

    # 최소 유지 기간 잔여일 (≈ 30일/월 × 2 = 60일)
    hold_days = _days_since(switched_at, today_str)
    min_hold_days = min_hold_m * 30
    hold_remaining = (
        max(0, min_hold_days - hold_days) if hold_days is not None else None
    )
    hold_locked = hold_remaining is not None and hold_remaining > 0

    result = {
        "current_position":    current_pos,
        "target_position":     "HOLD",
        "switch_needed":       False,
        "gray_zone":           False,
        "war_block":           False,
        "hold_remaining_days": hold_remaining,
        "override":            False,
        "hy":                  hy,
        "avuv_3m":             avuv_3m,
        "avuv_6m":             avuv_6m,
        "spy_3m":              spy_3m,
        "spy_6m":              spy_6m,
        "rsp_3m":              rsp_3m,
        "reason":              "",
        "label":               "",
    }

    # 전시 체제 (priority 0/1/2) → 신규 스위칭 중단, 현상 유지
    if priority in (0, 1, 2):
        result["war_block"] = True
        result["reason"] = f"전시(priority {priority}) — 신규 스위칭 중단, {current_pos} 현상 유지"
        result["label"]  = f"⚔️ 전시 잠금 — {current_pos} 유지"
        return result

    # 데이터 부족
    if hy is None or avuv_3m is None or avuv_6m is None or spy_3m is None or spy_6m is None:
        result["reason"] = "데이터 부족 — AVUV/SPY 수익률 또는 HY 스프레드 미확보"
        result["label"]  = f"⏳ 팩터 순환 데이터 부족 — {current_pos} 유지"
        return result

    # 모멘텀 판정
    avuv_under = (avuv_3m < spy_3m) and (avuv_6m < spy_6m)   # 3M AND 6M 모두 열위
    avuv_over  = (avuv_3m > spy_3m) and (avuv_6m > spy_6m)   # 3M AND 6M 모두 우위
    # RSP/SPY 3M 상승 = RSP_ret_3m > SPY_ret_3m
    rsp_rising = rsp_3m is not None and rsp_3m > spy_3m

    # 우량주 대피 조건 (AVUV → QUAL)
    retreat_cond = (hy >= hy_retreat) and avuv_under
    # 소형주 진격 조건 (QUAL → AVUV)
    advance_cond = (hy < hy_advance) and avuv_over and rsp_rising
    # 회색지대
    gray_zone = (hy_advance <= hy < hy_retreat) or (not avuv_under and not avuv_over)

    # ─── Override: HY ≥ 4.5% + 모멘텀 열위 동시 충족 시 즉시 QUAL 강제 ───
    if hy >= hy_retreat and avuv_under:
        if current_pos == "QUAL":
            # 이미 QUAL → 유지
            result["reason"] = (
                f"🛡️ 우량주 대피 유지 — HY {hy:.2f} ≥ {hy_retreat} "
                f"+ AVUV 3M/6M 모두 SPY 하회"
            )
            result["label"]  = f"🛡️ QUAL 유지 — HY {hy:.2f}%"
            return result
        # AVUV 보유 중 → Override 발동 (2개월 유지 룰 무시)
        result["target_position"] = "QUAL"
        result["switch_needed"]   = True
        result["override"]        = True
        result["reason"] = (
            f"🚨 Override 발동 — HY {hy:.2f} ≥ {hy_retreat} "
            f"+ AVUV 모멘텀 열위 (3M:{avuv_3m:.2f}<{spy_3m:.2f}, 6M:{avuv_6m:.2f}<{spy_6m:.2f}) "
            "→ 월중 즉시 AVUV 전량 매도 → QUAL 10% 스위칭. "
            "(2개월 유지 룰 기산일 리셋)"
        )
        result["label"] = f"🚨 팩터 대피 발동 — AVUV→QUAL (HY {hy:.2f}%)"
        return result

    # ─── 소형주 진격 (QUAL → AVUV) ───
    if current_pos == "QUAL" and advance_cond:
        if hold_locked:
            result["reason"] = (
                f"진격 조건 충족하나 최소 유지({min_hold_m}개월) 잔여 {hold_remaining}일 — QUAL 유지"
            )
            result["label"] = f"⏳ QUAL 유지 — 진격 조건 충족이나 {hold_remaining}일 잔여"
            return result
        result["target_position"] = "AVUV"
        result["switch_needed"]   = True
        result["reason"] = (
            f"🚀 소형주 진격 — HY {hy:.2f} < {hy_advance} "
            f"+ AVUV 모멘텀 우위 (3M:{avuv_3m:.2f}>{spy_3m:.2f}, 6M:{avuv_6m:.2f}>{spy_6m:.2f}) "
            f"+ RSP/SPY 3M 상승 (RSP {rsp_3m:.2f}>SPY {spy_3m:.2f}) "
            "→ QUAL 전량 매도 → AVUV 10% 재진입"
        )
        result["label"] = f"🚀 팩터 진격 발동 — QUAL→AVUV (HY {hy:.2f}%)"
        return result

    # ─── 현 포지션 유지 판정 ───
    if gray_zone:
        result["gray_zone"] = True
        # 구체적 사유
        if hy_advance <= hy < hy_retreat:
            gz_reason = f"HY {hy:.2f} 회색지대 ({hy_advance}~{hy_retreat})"
        else:
            gz_reason = (
                f"모멘텀 엇갈림 (AVUV 3M:{avuv_3m:.2f} vs SPY 3M:{spy_3m:.2f}, "
                f"AVUV 6M:{avuv_6m:.2f} vs SPY 6M:{spy_6m:.2f})"
            )
        result["reason"] = f"⚪ 회색지대 — {gz_reason} → {current_pos} 유지"
        result["label"]  = f"⚪ 회색지대 — {current_pos} 유지"
        return result

    # 일반 유지 (명확한 스위칭 조건 미달)
    if current_pos == "AVUV":
        if advance_cond:
            result["reason"] = (
                f"✅ AVUV 포지션 최적 — HY {hy:.2f} + 모멘텀 우위 + RSP 3M 우위"
            )
            result["label"] = f"✅ AVUV 포지션 최적 — HY {hy:.2f}%"
        else:
            result["reason"] = f"✅ AVUV 유지 — 대피/진격 조건 미발동"
            result["label"]  = f"✅ AVUV 유지 — HY {hy:.2f}%"
    else:  # QUAL
        result["reason"] = (
            f"🛡️ QUAL 유지 — HY {hy:.2f} (진격 조건 미충족)"
        )
        result["label"] = f"🛡️ QUAL 유지 — HY {hy:.2f}%"

    return result


# ──────────────────────────────────────────────
# ★ v4.7 신규: 모래시계 규칙 판정 (§4-A)
# ──────────────────────────────────────────────

def _qqq_sma200_consec_below_days() -> int:
    """
    portfolio_etf QQQ 레코드를 최신부터 역순으로 훑어
    sma200_st에 '붕괴'가 포함된 연속일 수를 반환.

    v2026.06.12: 주말 행 제외 — collect_all 이 토·일에도 금요일 상태를 복제
    저장하므로 행 개수 카운트는 달력일이 된다 (126행 ≈ 4.2개월에 "6개월"
    조기 도달). 영업일 행만 세어 §4-A 모래시계 126거래일 의도와 일치시킴.
    """
    try:
        con = get_connection()
        try:
            cur = con.execute("""
                SELECT date, sma200_st FROM portfolio_etf
                WHERE ticker='QQQ'
                  AND date <= ?
                  AND strftime('%w', date) NOT IN ('0','6')
                ORDER BY date DESC
                LIMIT 260
            """, (kst_today().isoformat(),))
            rows = cur.fetchall()
        finally:
            con.close()
        count = 0
        for _d, sma200_st in rows:
            if "붕괴" in (sma200_st or ""):
                count += 1
            else:
                break
        return count
    except Exception:
        # Zero is a valid release input for an ACTIVE hourglass. An unreadable
        # counter must instead reach the existing N3 action/save refusal.
        print("[DB Error] QQQ SMA200 연속일 조회 실패 — 판정 대기")
        raise RuntimeError("HOURGLASS_COUNTER_UNAVAILABLE") from None


def _judge_hourglass(qqq_mdd: float | None, holdings: dict) -> dict:
    """
    모래시계 규칙 판정 — 방법론 §4-A.

    발동 조건 (AND):
      ① QQQ MDD ≤ -20% (2단계 이상)
      ② QQQ 200일선 하향 6개월(≈126 거래일) 연속 경과
      ③ 현재 QLD 비중 > 15% (15% 미만이면 미적용)

    내부 행동: QLD 5%p 감축 (20→15%) + RSSY 15%로 증액

    해제: QQQ 주간 종가 200일선 상향 돌파 안착
         → RSSY 5% 원복 매도 + SGOV 전량 QLD 융단 폭격 + 평시 복귀

    긴급 해제: MDD ≤ -30% (3단계) 진입 시 즉시 해제

    히스테리시스 키 'HOURGLASS' 사용 (ACTIVE/INACTIVE).

    Returns:
        {
            "active":             bool,
            "emergency_release":  bool,   # MDD ≤ -30% 강제 해제
            "release":            bool,   # SMA200 상향 돌파 해제
            "consec_below_days":  int,
            "required_days":      int,    # 발동 기준 거래일
            "current_qld":        float,
            "current_rssy":       float,
            "target_qld_pct":     float,  # 내부 행동 목표 QLD
            "target_rssy_pct":    float,  # 내부 행동 목표 RSSY
            "reason":             str,
            "label":              str,
        }
    """
    cfg         = HOURGLASS
    qld_pct     = holdings.get("QLD",  20.0)
    rssy_pct    = holdings.get("RSSY", 10.0)
    reduce_pp   = cfg["action_internal"]["qld_reduce"]    * 100   # 5%p
    rssy_target = cfg["action_internal"].get("rssy_increase", 0.15) * 100  # 15%
    min_apply   = cfg["action_internal"]["qld_min_apply"] * 100   # 15%
    months      = cfg["trigger"]["sma200_months"]
    required_days = months * 21   # 월 약 21 거래일 ≈ 126일
    emergency_mdd = cfg.get("emergency_release_mdd", -0.30)

    consec_below = _qqq_sma200_consec_below_days()
    target_qld_pct = max(min_apply, qld_pct - reduce_pp)

    base = {
        "active":            False,
        "emergency_release": False,
        "release":           False,
        "consec_below_days": consec_below,
        "required_days":     required_days,
        "current_qld":       qld_pct,
        "current_rssy":      rssy_pct,
        "target_qld_pct":    target_qld_pct,
        "target_rssy_pct":   rssy_target,
    }

    # 긴급 해제: MDD ≤ -30%
    if qqq_mdd is not None and qqq_mdd <= emergency_mdd:
        return {**base,
            "emergency_release": True,
            "reason": (
                f"⚡ 모래시계 긴급 해제 — MDD {qqq_mdd*100:.1f}% ≤ "
                f"{emergency_mdd*100:.0f}% (3단계 풀베팅 우선 — 모래시계 제약 즉시 해제)"
            ),
            "label": f"⚡ 긴급 해제 — MDD 3단계 ({qqq_mdd*100:.1f}%)",
        }

    prev_state = _get_hysteresis("HOURGLASS")
    trigger_mdd = qqq_mdd is not None and qqq_mdd <= cfg["trigger"]["mdd_min"]
    trigger_sma = consec_below >= required_days
    qld_eligible = qld_pct > min_apply

    # 이미 발동 중인 경우 — 해제 조건 or 유지
    if prev_state == "ACTIVE":
        # 해제: 현재 200일선 위로 복귀 (consec_below == 0)
        if consec_below == 0:
            return {**base,
                "release": True,
                "reason": (
                    "🔓 모래시계 해제 — QQQ 200일선 상향 돌파 안착 → "
                    "RSSY 5% 원복 매도 + SGOV 전량 QLD 융단 폭격 + 평시 복귀"
                ),
                "label": "🔓 모래시계 해제 — 평시 복귀",
            }
        # 유지
        return {**base,
            "active": True,
            "reason": (
                f"⏳ 모래시계 발동 유지 — SMA200 하향 연속 {consec_below}일 "
                f"(QLD {qld_pct:.1f}% → 목표 {target_qld_pct:.0f}% / "
                f"RSSY {rssy_pct:.1f}% → 목표 {rssy_target:.0f}%)"
            ),
            "label": f"⏳ 모래시계 발동 중 — QLD {qld_pct:.1f}% / RSSY {rssy_pct:.1f}%",
        }

    # INACTIVE 상태 → 신규 발동 체크
    if trigger_mdd and trigger_sma and qld_eligible:
        return {**base,
            "active": True,
            "reason": (
                f"⏳ 모래시계 신규 발동 — MDD {qqq_mdd*100:.1f}% + "
                f"SMA200 하향 {consec_below}일 (≥{required_days}일) → "
                f"QLD {qld_pct:.1f}→{target_qld_pct:.0f}% 감축 (-{reduce_pp:.0f}%p) + "
                f"RSSY {rssy_pct:.1f}→{rssy_target:.0f}% 증액"
            ),
            "label": (
                f"⏳ 모래시계 신규 발동 — QLD→{target_qld_pct:.0f}% / "
                f"RSSY→{rssy_target:.0f}%"
            ),
        }

    # 미발동 — 세부 사유
    mdd_txt = f"{qqq_mdd*100:.1f}%" if qqq_mdd is not None else "N/A"
    if not qld_eligible:
        reason = f"QLD 현재 {qld_pct:.1f}% ≤ 15% — 모래시계 미적용 (감축 여지 없음)"
        label  = f"✅ 미적용 — QLD {qld_pct:.1f}% ≤ 15%"
    elif not trigger_mdd:
        reason = f"MDD {mdd_txt} > -20% — 발동 기준 미달"
        label  = f"✅ 평시 — MDD {mdd_txt}"
    else:  # trigger_sma 미달
        reason = (
            f"MDD {mdd_txt} 발동 조건 충족 + SMA200 하향 {consec_below}/{required_days}일 "
            "(6개월 경과 시 발동)"
        )
        label = f"⏱️ 관찰 — SMA200 하향 {consec_below}/{required_days}일"

    return {**base, "reason": reason, "label": label}


# ──────────────────────────────────────────────
# ★ v4.7 신규: 휩소(Whipsaw) 방지 필터 (§3-B)
# ──────────────────────────────────────────────

def _judge_whipsaw_filter(vix: float | None, sma20_days: int,
                          gear_state: str, qqq_mdd: float | None) -> dict:
    """
    휩소(데드캣 바운스) 감지 → 다음 적립 SGOV 파킹 필터.

    방법론 §3-B:
      발동 조건 (AND):
        1. 직전 gear_state ∈ {scout_qqq, main_qqq, main_qld} — 본대 투하 이력 존재
        2. VIX ≥ 35 재진입 (VIX_WEATHER["caution"] 돌파)
      해제 조건 (AND):
        1. VIX < 35 복귀
        2. QQQ 20일선 안착 ≥ 3일
      효과:
        - 기존 QLD/QQQ 포지션은 Hold (강제 매도 없음)
        - 다음 적립 집행 → SGOV 파킹 분기 (월중 발생도 즉시 적용)
      무효화:
        - MDD ≤ -30% (3단계 풀베팅) 진입 시 플래그 강제 해제

    자체 히스테리시스 키 'WHIPSAW_FILTER'를 hysteresis_state 테이블에 저장.

    Args:
        vix        : 현재 VIX 값
        sma20_days : QQQ 20일선 안착 연속 일수
        gear_state : "standby" / "scout_qqq" / "main_qqq" / "main_qld"
        qqq_mdd    : QQQ MDD (-0.XX 형식)

    Returns:
        {
            "active":         bool,
            "just_triggered": bool,  # 이번 판정에서 신규 발동 여부
            "just_released":  bool,  # 이번 판정에서 신규 해제 여부
            "override":       bool,  # MDD -30%로 강제 해제 여부
            "vix":            float | None,
            "sma20_days":     int,
            "gear_state":     str,
            "reason":         str,
            "label":          str,
        }
    """
    cfg           = WHIPSAW_FILTER
    vix_reentry   = cfg["trigger"]["vix_reentry"]
    gear_required = cfg["trigger"]["gear_required"]
    vix_release   = cfg["release"]["vix_max"]
    sma_release   = cfg["release"]["sma20_days"]

    base = {
        "active":         False,
        "just_triggered": False,
        "just_released":  False,
        "override":       False,
        "vix":            vix,
        "sma20_days":     sma20_days,
        "gear_state":     gear_state,
    }

    prev_state = _get_hysteresis("WHIPSAW_FILTER")

    # MDD ≤ -30% → 3단계 풀베팅 우선 → 휩소 필터 강제 해제
    if qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level3"]:
        if prev_state == "ACTIVE":
            return {**base,
                "just_released": True,
                "override":      True,
                "reason": (
                    f"⚡ 휩소 필터 강제 해제 — QQQ MDD {qqq_mdd*100:.1f}% ≤ -30% "
                    "(3단계 풀베팅 우선 — 휩소 제약 즉시 해제)"
                ),
                "label": f"⚡ 강제 해제 — MDD 3단계 ({qqq_mdd*100:.1f}%)",
            }
        return {**base,
            "override": True,
            "reason":   f"3단계 풀베팅 진입 — 휩소 필터 미적용 (MDD {qqq_mdd*100:.1f}%)",
            "label":    f"⚡ 미적용 — MDD 3단계 ({qqq_mdd*100:.1f}%)",
        }

    # VIX 데이터 없음
    if vix is None:
        return {**base,
            "reason": "VIX 데이터 없음 — 휩소 필터 판정 보류",
            "label":  "VIX 데이터 없음",
        }

    # 이미 발동 중 — 해제 조건 확인
    if prev_state == "ACTIVE":
        if vix < vix_release and sma20_days >= sma_release:
            return {**base,
                "just_released": True,
                "reason": (
                    f"🔓 휩소 필터 해제 — VIX {vix:.1f} < {vix_release} + "
                    f"QQQ 20일선 안착 {sma20_days}일 (≥{sma_release}일) → 평시 적립 복귀"
                ),
                "label": "🔓 휩소 필터 해제 — 평시 적립 복귀",
            }
        # 유지
        return {**base,
            "active": True,
            "reason": (
                f"🛑 휩소 필터 유지 — VIX {vix:.1f} "
                f"(해제 기준 <{vix_release}) / 20일선 안착 {sma20_days}일 "
                f"(해제 기준 ≥{sma_release}일) → 적립금 SGOV 파킹 유지"
            ),
            "label": f"🛑 휩소 필터 발동 중 — VIX {vix:.1f} / 20일선 {sma20_days}일",
        }

    # INACTIVE → 신규 발동 체크
    gear_ok   = gear_state in gear_required
    vix_storm = vix >= vix_reentry

    if gear_ok and vix_storm:
        return {**base,
            "active":         True,
            "just_triggered": True,
            "reason": (
                f"🛑 휩소 필터 신규 발동 — 기어 '{gear_state}' (본대 투하 이력) + "
                f"VIX {vix:.1f} ≥ {vix_reentry} 재진입 → "
                "다음 적립 집행부터 SGOV 파킹 "
                "(기존 QLD/QQQ 포지션은 Hold)"
            ),
            "label": f"🛑 휩소 필터 신규 발동 — VIX {vix:.1f} / 기어 {gear_state}",
        }

    # 미발동 사유
    if not gear_ok:
        return {**base,
            "reason": (
                f"기어 '{gear_state}' — 본대 투하 이력 없음. "
                f"발동 조건 미충족 (필요: {', '.join(gear_required)})"
            ),
            "label": f"✅ 휩소 미발동 — 기어 {gear_state}",
        }
    else:
        return {**base,
            "reason": (
                f"VIX {vix:.1f} < {vix_reentry} — 태풍 재진입 없음. "
                f"기어 '{gear_state}' (본대 이력 있음, VIX 감시 중)"
            ),
            "label": f"✅ 휩소 미발동 — VIX {vix:.1f}",
        }


# ──────────────────────────────────────────────
# ★ v4.7 신규: Yellow 스냅샷 판정 (§2-B)
# ──────────────────────────────────────────────

def _judge_ammo_snapshot(macro_light: str, qqq_mdd: float | None,
                         today: str, save: bool = True) -> dict:
    """
    Yellow / Yellow 심화 진입 시 초기 실탄 총액 스냅샷 저장/해제 판정.

    방법론 §2-B 구현 규칙:
      - 신규 발동: yellow 또는 yellow_deep 진입 + 현재 활성 스냅샷 없음
      - 유지:     활성 스냅샷 있음 + 현재도 yellow/yellow_deep
      - 해제:     QQQ MDD -10% 위로 복귀 (1단계 해제)
      - 금액(snap_krw)은 사용자 수동 입력 (대시보드 UI 연동)

    Returns:
        {
            "active":        bool,
            "just_created":  bool,     # 오늘 신규 저장
            "just_released": bool,     # 오늘 해제
            "snapshot":      dict | None,  # 활성 스냅샷 (저장/해제 후 상태)
            "days_active":   int | None,
            "reason":        str,
            "label":         str,
        }
    """
    mdd = qqq_mdd if qqq_mdd is not None else 0.0
    active = get_active_ammo_snapshot()

    base = {
        "active":        False,
        "just_created":  False,
        "just_released": False,
        "snapshot":      None,
        "days_active":   None,
        "reason":        "",
        "label":         "",
    }

    # 1) MDD 복귀 해제 (활성 스냅샷 + MDD > -10%)
    if active and mdd > MDD_LEVELS["level1"]:
        if save:
            release_ammo_snapshot(today, f"MDD {mdd*100:.1f}% > -10% 복귀")
        return {**base,
            "just_released": True,
            "snapshot":      None,   # 해제 완료
            "reason": (
                f"🔓 스냅샷 해제 — QQQ MDD {mdd*100:.1f}% > -10% 복귀 → "
                f"{active['light'].upper()} 스냅샷(#{active['id']}) 종료"
            ),
            "label": "🔓 스냅샷 해제 — 평시 복귀",
        }

    # 2) 활성 스냅샷 유지
    if active:
        try:
            from datetime import date as _date
            days_active = (_date.fromisoformat(today) -
                           _date.fromisoformat(active["triggered_date"])).days
        except Exception:
            days_active = None
        snap_krw = active.get("snap_krw")
        krw_txt = f"{snap_krw:,.0f}원" if snap_krw else "금액 미입력 (대시보드에서 입력)"
        return {**base,
            "active":      True,
            "snapshot":    active,
            "days_active": days_active,
            "reason": (
                f"📸 스냅샷 유지 — {active['light'].upper()} 진입 D+{days_active}일 | "
                f"초기 실탄: {krw_txt} | 20:40:40 분할 강제"
            ),
            "label": f"📸 스냅샷 유지 ({active['light'].upper()}) D+{days_active or 0}",
        }

    # 3) 신규 발동: yellow/yellow_deep + 활성 스냅샷 없음
    if macro_light in ("yellow", "yellow_deep"):
        if save:
            save_ammo_snapshot(
                macro_light, today,
                f"{macro_light.upper()} 진입 자동 스냅샷"
            )
        new_active = get_active_ammo_snapshot() if save else None
        return {**base,
            "active":       True,
            "just_created": True,
            "snapshot":     new_active,
            "days_active":  0,
            "reason": (
                f"📸 스냅샷 신규 저장 — {macro_light.upper()} 진입 → "
                "초기 실탄 총액 기준점 고정 (20:40:40 분할 강제). "
                "대시보드에서 SGOV+달러현금 총 KRW 입력 필요"
            ),
            "label": f"📸 스냅샷 신규 저장 — {macro_light.upper()}",
        }

    # 4) 평시 (green/red)
    return {**base,
        "reason": f"평시 ({macro_light.upper()}) — 스냅샷 불필요",
        "label":  "✅ 스냅샷 없음 — 평시",
    }


# ──────────────────────────────────────────────
# ★ v4.0 신규: 극단 공포 합류 예외 판정
# ──────────────────────────────────────────────

def _judge_extreme_fear(vix: float | None, fear_greed: float | None) -> dict:
    """
    극단 공포 합류 예외 조건을 판정한다.
    세 조건 동시 충족 시 Yellow Light → Green Light 취급.

    Returns:
        {
            "active":      bool,
            "conditions":  dict,  # 각 조건 충족 여부
            "label":       str,
        }
    """
    cfg = EXTREME_FEAR
    bull_bear = _get_manual("Bull-Bear Spread")

    fg_ok = fear_greed is not None and fear_greed <= cfg["fear_greed_max"]
    bb_ok = bull_bear  is not None and bull_bear  <= cfg["bull_bear_max"]
    vx_ok = vix        is not None and vix        >= cfg["vix_min"]

    active = fg_ok and bb_ok and vx_ok

    return {
        "active": active,
        "conditions": {
            f"F&G≤{cfg['fear_greed_max']}":    fg_ok,
            f"BB≤{cfg['bull_bear_max']}%":     bb_ok,
            f"VIX≥{cfg['vix_min']}":           vx_ok,
        },
        "label": (
            "⚡ 극단공포 예외 발동 — Yellow→Green 취급 (선발대 40% QQQ 허용)"
            if active else
            f"극단공포 미발동 — F&G:{fear_greed or 'N/A'} BB:{bull_bear or 'N/A'} VIX:{vix or 'N/A'}"
        ),
    }


# ──────────────────────────────────────────────
# ★ v4.7 Phase4-① 신규: 상시 세금 추수 (Opportunistic TLH) §2-F
# ──────────────────────────────────────────────

def _judge_tlh_opportunity(qqq_mdd: float | None) -> dict:
    """
    상시 세금 추수(TLH) 판정 — 방법론 §2-F.

    트리거: 티커별 평가 손실 > max(포트 총액 × 0.5%, 250만원)
    전시 중단: QQQ MDD ≤ -10% → 전 룰 suppress (전시 매도는 딥바이 실탄 전용)

    Args:
        qqq_mdd : QQQ MDD (-0.XX 형식)

    Returns:
        {
            "active":             bool,                   # 매도-재매수 집행 필요 1건 이상
            "suppressed_by_war":  bool,                   # 전시 중단 여부
            "candidates":         [                       # 집행 후보 리스트
                {
                    "ticker": str, "qty": float,
                    "avg_buy": float, "price": float,
                    "loss_usd": float, "loss_krw": float,
                    "loss_pct": float,                     # 평단 대비 손실률 (%)
                },
                ...
            ],
            "threshold_krw":  float,                      # 판정 임계값 (원)
            "portfolio_krw":  float,                      # 현재 포트 총액 (원)
            "label":          str,                        # UI 표시 라벨
            "reason":         str,                        # 상세 사유
        }
    """
    cfg = TLH_CONFIG
    base = {
        "active":             False,
        "suppressed_by_war":  False,
        "candidates":         [],
        "threshold_krw":      cfg["threshold_krw_floor"],
        "portfolio_krw":      0.0,
        "label":              "✅ TLH 후보 없음",
        "reason":             "",
    }

    # ── 전시 체크 — MDD ≤ -10% 이면 즉시 중단 ───────────────────
    if qqq_mdd is not None and qqq_mdd <= cfg["war_mdd"]:
        return {**base,
            "suppressed_by_war": True,
            "label":  f"⚡ TLH 전시 중단 — QQQ MDD {qqq_mdd*100:.1f}% ≤ {cfg['war_mdd']*100:.0f}%",
            "reason": "전시 매도는 딥바이 실탄 확보 용도로만 허용 (§2-F)",
        }

    # ── 데이터 로드: 보유 평단(trades) + 현재가(portfolio_etf) + 환율 ─────
    try:
        with get_connection() as con:
            # 티커별 보유 수량·평단 (Phase B: FIFO 단일 진실 — position_ledger.
            # 청산 후 원가 미초기화/모듈 불일치 정정. CASH 는 엔진이 분리.)
            from analyzers.position_ledger import build_positions
            from analyzers.position_checkpoint import load_checkpoints   # P2 보유 보정
            _tr = con.execute(
                "SELECT rowid, date, action, ticker, quantity, price FROM trades "
                "WHERE date <= ?",
                (kst_today().isoformat(),),
            ).fetchall()
            from broker_native_costs import enrich
            _res = build_positions(enrich(con, [{"id": r[0], "date": r[1], "action": r[2],
                                     "ticker": r[3], "quantity": r[4], "price": r[5]}
                                    for r in _tr]), checkpoints=load_checkpoints(con))
            # S3: 승인된 over_sell 만 무해(클램핑) → TLH 계속. 미승인 over_sell·
            # invalid_action/quantity/price 등 치명 오류는 보류.
            from database import get_approved_oversell_trade_ids as _appr
            _ap = _appr()
            _fatal = [e for e in _res.errors
                      if e.get("reason") != "over_sell" or e.get("trade_id") not in _ap]
            if _fatal:
                return {**base,
                    "label":  "⚠️ TLH 보류 — 매매 데이터 오류",
                    "reason": f"FIFO 치명 오류: {_fatal}",
                    "unavailable": True,
                }
            holdings = [(tk, p.quantity, p.avg_cost_usd)
                        for tk, p in _res.positions.items() if p.quantity > 1e-9]

            # 최신 portfolio_etf 가격
            cur = con.execute("""
                SELECT ticker, price FROM portfolio_etf
                 WHERE date = (SELECT MAX(date) FROM portfolio_etf WHERE date <= ?)
            """, (kst_today().isoformat(),))
            prices = {r[0]: float(r[1]) for r in cur.fetchall() if r[1] is not None}

            # 최신 USD/KRW
            cur = con.execute(
                "SELECT value FROM market_indicators "
                "WHERE keyword='USD/KRW' AND date <= ? ORDER BY date DESC LIMIT 1",
                (kst_today().isoformat(),),
            )
            row = cur.fetchone()
            usdkrw = float(row[0]) if row and row[0] else 1400.0
    except Exception as e:
        return {**base,
            "label":  f"⚠️ TLH 조회 실패 — DB 오류",
            "reason": f"trades/portfolio_etf/market_indicators 조회 실패: {e}",
        }

    # ── 포트 총액 계산 (KRW) ─────────────────────────────────────
    total_usd = 0.0
    positions = []
    exclude = set(cfg["exclude_tickers"])
    for ticker, net_qty, avg_buy_usd in holdings:
        if not net_qty or net_qty <= 0:
            continue
        if ticker in exclude:
            continue
        if avg_buy_usd is None:
            continue
        current = prices.get(ticker, float(avg_buy_usd))
        if current is None or current <= 0:
            current = float(avg_buy_usd)
        market_val_usd = float(net_qty) * current
        total_usd += market_val_usd
        positions.append({
            "ticker":  ticker,
            "qty":     float(net_qty),
            "avg_buy": float(avg_buy_usd),
            "price":   current,
        })

    portfolio_krw = total_usd * usdkrw
    # 임계값: max(포트 총액 × 0.5%, 250만원)
    threshold_krw = max(portfolio_krw * cfg["threshold_pct"], cfg["threshold_krw_floor"])

    # ── 티커별 평가 손실 계산 및 후보 식별 ───────────────────────
    candidates = []
    for p in positions:
        loss_usd = p["qty"] * (p["price"] - p["avg_buy"])
        loss_krw = loss_usd * usdkrw
        if loss_krw <= -threshold_krw:  # 손실이 임계 이상
            loss_pct = (p["price"] / p["avg_buy"] - 1) * 100 if p["avg_buy"] > 0 else 0.0
            candidates.append({
                **p,
                "loss_usd": round(loss_usd, 2),
                "loss_krw": round(loss_krw, 0),
                "loss_pct": round(loss_pct, 2),
            })

    # 손실 큰 순서로 정렬
    candidates.sort(key=lambda c: c["loss_krw"])

    if candidates:
        total_loss_krw = sum(c["loss_krw"] for c in candidates)
        label = (
            f"💰 TLH 후보 {len(candidates)}종 — 총 손실 "
            f"{total_loss_krw/10000:+,.0f}만원 "
            f"(임계 {threshold_krw/10000:.0f}만원)"
        )
        reason = (
            f"매도-재매수로 실현 손실 {total_loss_krw/10000:+,.0f}만원 확정 → "
            f"연말 양도세 상쇄 (공제 한도 250만원 + α)"
        )
        return {
            "active":             True,
            "suppressed_by_war":  False,
            "candidates":         candidates,
            "threshold_krw":      round(threshold_krw, 0),
            "portfolio_krw":      round(portfolio_krw, 0),
            "label":              label,
            "reason":             reason,
        }

    return {**base,
        "threshold_krw":  round(threshold_krw, 0),
        "portfolio_krw":  round(portfolio_krw, 0),
        "label":          "✅ TLH 후보 없음 — 전 자산 평단 이상",
        "reason":         f"임계 {threshold_krw/10000:.0f}만원 초과 손실 종목 없음",
    }


# ──────────────────────────────────────────────
# ★ v4.7 Phase4-⑤ 신규: FIFO 실현손익 공용 헬퍼
# ──────────────────────────────────────────────

def _calc_realized_gains(year: int) -> dict:
    """
    해당 연도의 FIFO 방식 실현손익(KRW)을 집계.
    04_trades.py '세금 계산 + TLH 게이지' 로직을 공용 헬퍼로 추출.

    Args:
        year : 대상 과세연도 (한국 해외주식 양도세 1/1 리셋)

    Returns:
        {
            "year":                int,
            "realized_krw":        float,   # 연간 실현손익 합계 (KRW, 음수 가능)
            "taxable_krw":         float,   # max(realized - 250만, 0)
            "tax_krw":             float,   # taxable × 22%
            "remaining_deduction": float,   # 250만원 공제 잔여
            "row_count":           int,     # 실현 건수
        }
    """
    from config import TAX_RATE, TAX_DEDUCTION

    base = {
        "year":                year,
        "realized_krw":        0.0,
        "taxable_krw":         0.0,
        "tax_krw":             0.0,
        "remaining_deduction": float(TAX_DEDUCTION),
        "row_count":           0,
        "tax_available":       False,    # 조회 실패 시 산출 불가
        "tax_status":          "UNAVAILABLE",
        "known_gain_krw":      0.0, "upper_gain_krw": 0.0,
        "unresolved_proceeds_krw": 0.0, "coverage_ratio": None,
        "affected_tickers":    (),
    }
    # T1: 로트·매도조각 단위 추정 엔진(tax_estimator)로 위임. 종목 Boolean 영구차단 폐기.
    try:
        from analyzers.tax_estimator import load_tax_estimate
        est = load_tax_estimate(year)
    except Exception as e:
        print(f"[Warning] tax_estimate 실패 ({year}): {e}")
        return base

    known = est.known_gain_krw                     # 확실분 = 신고형 보수값
    taxable = max(0.0, known - TAX_DEDUCTION)
    tax_amt = taxable * TAX_RATE
    remaining_deduction = max(0.0, TAX_DEDUCTION - max(0.0, known))

    return {
        "year":                year,
        "realized_krw":        round(known, 0),     # 호환: 확실분
        "taxable_krw":         round(taxable, 0),
        "tax_krw":             round(tax_amt, 0),
        "remaining_deduction": round(remaining_deduction, 0),
        "row_count":           est.year_sell_count,
        # 신규(T1): 정직 표시용
        "tax_status":          est.status,
        "known_gain_krw":      round(known, 0),
        "upper_gain_krw":      round(est.upper_gain_krw, 0),
        "unresolved_proceeds_krw": round(est.unresolved_proceeds_krw, 0),
        "coverage_ratio":      est.coverage_ratio,
        "affected_tickers":    est.affected_tickers,
        # 호환: COMPLETE 일 때만 True (deprecated — tax_status 사용 권장)
        "tax_available":       est.status == "COMPLETE_INTERNAL_ESTIMATE",
    }


# ──────────────────────────────────────────────
# ★ v4.7 Phase4-⑤ 신규: 연말 리밸런싱·세금 추수 알림 §2-C #5
# ──────────────────────────────────────────────

def _judge_year_end_tlh(qqq_mdd: float | None,
                        tlh_result: dict | None = None) -> dict:
    """
    연말 세금 추수 알림 — 방법론 §2-C #5.
    "매년 12월 20일경 평가손실 종목 매도 후 즉시 재매수"

    활성화: 매년 12월 (YEAR_END_TLH.alert_month)
    권장일: 12월 20일 (recommended_day)
    마감일: 12월 31일 (final_day, 한국 해외주식 양도세 과세연도 리셋)

    Args:
        qqq_mdd    : QQQ MDD (ratio; 전시 시 상시 TLH는 중단이지만
                     연말 알림은 공제 소진율 체크/카운트다운 용도로 계속 표시)
        tlh_result : _judge_tlh_opportunity()의 결과 (후보 연동)

    Returns:
        {
            "active":               bool,       # 12월 진입 후 True
            "phase":                str,        # pre/recommended/final/closed
            "days_to_recommended":  int,        # 12월 20일까지 남은 일수
            "days_to_final":        int,        # 12월 31일까지 남은 일수
            "realized":             dict,       # _calc_realized_gains() 결과
            "candidate_count":      int,
            "estimated_tax_saving": float,      # 예상 절감 세금 (KRW)
            "label":                str,
            "reason":                str,
        }
    """
    from config import YEAR_END_TLH, TAX_RATE, TAX_DEDUCTION
    from datetime import date as _d

    today = _d.today()
    year  = today.year

    base = {
        "active":               False,
        "phase":                "pre",
        "days_to_recommended":  None,
        "days_to_final":        None,
        "realized":             None,
        "candidate_count":      0,
        "estimated_tax_saving": 0.0,
        "label":                "📅 연말 세금 추수 알림 대기 (12월 진입 시 활성)",
        "reason":               "",
    }

    # ── 12월 진입 전: 비활성 ───────────────────────────────────────
    if today.month < YEAR_END_TLH["alert_month"]:
        # 다음 12월 진입까지 카운트다운만 표시 (대시보드 숨김 권장)
        try:
            days_to_dec = (_d(year, YEAR_END_TLH["alert_month"], 1) - today).days
        except Exception:
            days_to_dec = None
        return {**base,
            "days_to_recommended": days_to_dec,
            "reason": f"12월 진입까지 D-{days_to_dec}일" if days_to_dec else "",
        }

    # ── 12월 진입 이후: 활성 ───────────────────────────────────────
    try:
        rec_date   = _d(year, YEAR_END_TLH["alert_month"], YEAR_END_TLH["recommended_day"])
        final_date = _d(year, YEAR_END_TLH["alert_month"], YEAR_END_TLH["final_day"])
    except Exception:
        return base

    days_to_rec   = (rec_date - today).days
    days_to_final = (final_date - today).days

    if days_to_final < 0:
        phase = "closed"
    elif days_to_final <= 3:
        phase = "final"
    elif days_to_rec <= 0:
        phase = "recommended"
    else:
        phase = "pre"

    # 실현손익 집계
    realized = _calc_realized_gains(year)
    remaining_deduction = realized.get("remaining_deduction", float(TAX_DEDUCTION))
    already_realized    = realized.get("realized_krw", 0.0)

    # TLH 후보 연동 → 예상 절감 세금 계산
    candidates = (tlh_result or {}).get("candidates") or []
    total_unrealized_loss_krw = sum(abs(c.get("loss_krw", 0) or 0) for c in candidates)

    if already_realized >= TAX_DEDUCTION:
        # 이미 공제 초과 실현 → TLH 전체가 세금 절감에 기여
        offsettable = total_unrealized_loss_krw
    else:
        # 공제 잔여분만큼은 절감 의미 없음 (공제로 커버)
        # TLH 실현 손실이 "과세 구간"까지 넘기는 부분만 절감 기여
        # 보수적으로: TLH가 과세 이익 상쇄한 만큼만 절감
        taxable_now = max(0.0, already_realized - TAX_DEDUCTION)
        offsettable = min(total_unrealized_loss_krw, taxable_now)

    estimated_tax_saving = offsettable * TAX_RATE

    # ── 라벨/사유 생성 ─────────────────────────────────────────────
    if phase == "closed":
        label  = f"✅ {year}년 과세연도 마감 — 다음 사이클 대기"
        reason = f"{year+1}년 1월 1일 공제 한도 리셋"
    elif phase == "final":
        label  = f"🚨 연말 세금 추수 마감 임박 — D-{max(0, days_to_final)}일 (12/31)"
        if candidates:
            reason = (f"실현손익 {already_realized/10000:+,.0f}만원 / 공제 잔여 "
                      f"{remaining_deduction/10000:,.0f}만원 | TLH 후보 {len(candidates)}종 "
                      f"→ 예상 절감세 약 {estimated_tax_saving/10000:,.0f}만원")
        else:
            reason = (f"실현손익 {already_realized/10000:+,.0f}만원 / 공제 잔여 "
                      f"{remaining_deduction/10000:,.0f}만원 | TLH 후보 없음")
    elif phase == "recommended":
        label  = f"📅 연말 세금 추수 권장일 도달 — D-{max(0, days_to_final)}일 (12/31)"
        reason = (f"실현손익 {already_realized/10000:+,.0f}만원 / 공제 잔여 "
                  f"{remaining_deduction/10000:,.0f}만원 "
                  f"| §2-C #5: 12/20 이후 평가손실 종목 매도→재매수")
    else:  # pre (12월 1~19일)
        label  = f"📅 연말 세금 추수 준비 — 권장일까지 D-{days_to_rec}일 (12/20)"
        reason = (f"실현손익 {already_realized/10000:+,.0f}만원 / 공제 잔여 "
                  f"{remaining_deduction/10000:,.0f}만원 | "
                  f"12/20 경 TLH 일괄 실행 예정")

    return {
        "active":               phase != "closed",
        "phase":                phase,
        "days_to_recommended":  max(0, days_to_rec),
        "days_to_final":        max(0, days_to_final) if phase != "closed" else 0,
        "realized":             realized,
        "candidate_count":      len(candidates),
        "estimated_tax_saving": round(estimated_tax_saving, 0),
        "label":                label,
        "reason":               reason,
    }


# ──────────────────────────────────────────────
# ★ v4.7 Phase5-① 신규: 위기 알파 모니터링 (§2-D 경보 단계)
# ──────────────────────────────────────────────

def _judge_crisis_alpha(qqq_mdd: float | None) -> dict:
    """
    방어 자산(KMLM/CTA/EDV)의 위기 알파 발현 여부 모니터링.
    방법론 §2-D 경보(-15%) 단계에서 "KMLM·CTA·EDV의 1M/3M 수익률 확인"
    및 §2-D 2단계(-20%) "방어 자산 위기 알파 수확 — 최고가 매도" 타이밍 지원.

    Args:
        qqq_mdd : QQQ MDD (ratio) — 매도 준비 단계 결정

    Returns:
        {
            "active":    bool,                        # MDD ≤ -10%에서 True
            "stage":     str,                         # peace/alert1/alert1_5/storm/polar
            "stage_label": str,
            "assets":    [
                {
                    "ticker": str, "ret_1m": float, "ret_3m": float,
                    "in_profit": bool,                # 1M 수익권 여부
                    "strong_alpha": bool,             # 3M ≥ 5% 강한 알파
                    "readiness": str,                 # 매도 준비 상태
                    "readiness_icon": str,
                },
                ...
            ],
            "label":  str,
            "reason": str,
        }
    """
    from config import CRISIS_ALPHA, MDD_LEVELS

    tickers   = CRISIS_ALPHA["tickers"]
    thr_1m    = CRISIS_ALPHA["alpha_threshold_1m"]
    thr_3m    = CRISIS_ALPHA["alpha_threshold_3m"]

    # ── 단계 결정 ─────────────────────────────────────────────────
    if qqq_mdd is None:
        stage, stage_label = "peace", "🟢 평시 — MDD 데이터 없음"
    elif qqq_mdd > MDD_LEVELS["level1"]:
        stage, stage_label = "peace", "🟢 평시 — 매도 금지"
    elif qqq_mdd > MDD_LEVELS["level_alert"]:
        stage, stage_label = "alert1", "🟡 1단계 경계 — 위기 알파 보존"
    elif qqq_mdd > MDD_LEVELS["level2"]:
        stage, stage_label = "alert1_5", "🟠 1.5단계 경보 — 매도 준비"
    elif qqq_mdd > MDD_LEVELS["level3"]:
        stage, stage_label = "storm", "🔥 2단계 태풍 — 위기 알파 수확 적기"
    else:
        stage, stage_label = "polar", "☠️ 3단계 폭풍 — 수확 완료 권장"

    # ── 최신 portfolio_etf 에서 각 자산 1M/3M 수익률 조회 ──────────
    assets = []
    try:
        with get_connection() as con:
            qmark = ",".join("?" * len(tickers))
            cur = con.execute(f"""
                SELECT ticker, ret_1m, ret_3m FROM portfolio_etf
                 WHERE ticker IN ({qmark})
                   AND date = (SELECT MAX(date) FROM portfolio_etf
                                WHERE ticker = portfolio_etf.ticker AND date <= ?)
            """, (*tickers, kst_today().isoformat()))
            rows = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
    except Exception as e:
        print(f"[Warning] crisis_alpha 조회 실패: {e}")
        rows = {}

    for t in tickers:
        r1m, r3m = rows.get(t, (None, None))
        in_profit    = (r1m is not None and r1m > thr_1m)
        strong_alpha = (r3m is not None and r3m >= thr_3m)

        # 매도 준비 판정 (stage × in_profit 교차)
        if not in_profit:
            readiness      = "수익권 아님 — 타깃 제외"
            readiness_icon = "❌"
        elif stage == "peace":
            readiness      = "평시 유지"
            readiness_icon = "🟢"
        elif stage == "alert1":
            # -10% 시점: 방어 자산 매도 자제 (위기 알파 보존)
            readiness      = "-15% 이후 수확 대기"
            readiness_icon = "⏳"
        elif stage == "alert1_5":
            readiness      = "매도 준비 — 2단계 임박"
            readiness_icon = "⚠️"
        elif stage == "storm":
            # -20% 시점: 방어 자산 최고가 매도
            readiness      = "🔥 매도 격발 — 최고가 수확"
            readiness_icon = "🔥"
        else:  # polar
            readiness      = "수확 완료 권장 — 잔량 최소"
            readiness_icon = "✅"

        assets.append({
            "ticker":         t,
            "ret_1m":         r1m,
            "ret_3m":         r3m,
            "in_profit":      in_profit,
            "strong_alpha":   strong_alpha,
            "readiness":      readiness,
            "readiness_icon": readiness_icon,
        })

    # ── 요약 ───────────────────────────────────────────────────────
    n_profit = sum(1 for a in assets if a["in_profit"])
    n_strong = sum(1 for a in assets if a["strong_alpha"])

    if stage in ("storm", "polar"):
        label = f"🛡️ 위기 알파 현황 — {stage_label} ({n_profit}/{len(tickers)}종 수익권)"
        reason = f"방어 자산 매도 격발 구간 — {n_strong}종 강한 알파(3M≥{thr_3m:.0f}%) 발현"
    elif stage == "alert1_5":
        label = f"🛡️ 위기 알파 현황 — {stage_label} ({n_profit}/{len(tickers)}종 수익권)"
        reason = f"2단계 격발 임박 — {n_strong}종 강한 알파 대기"
    elif stage == "alert1":
        label = f"🛡️ 위기 알파 현황 — {stage_label} ({n_profit}/{len(tickers)}종 수익권)"
        reason = f"위기 알파 보존 — 수익권 방어 자산 매도 자제"
    else:
        label = f"🛡️ 위기 알파 현황 — {stage_label} ({n_profit}/{len(tickers)}종 수익권)"
        reason = "평시 유지 — 방어 자산 매도 룰 비활성"

    return {
        "active":       stage != "peace",
        "stage":        stage,
        "stage_label":  stage_label,
        "assets":       assets,
        "label":        label,
        "reason":       reason,
    }


# ──────────────────────────────────────────────
# QQQ MDD 계산
# ──────────────────────────────────────────────

def _calc_qqq_mdd(*, allow_network_fallback: bool = True) -> float | None:
    """
    QQQ 52주 MDD 조회 — DB-first 캐시 전략 (v4.7 Phase3①).

    1차: portfolio_etf.mdd_52w (collect_all.py 파이프라인이 저장한 최신값)
         - DB 저장값은 % 단위 (예: -15.3 = -15.3%) 이므로 /100 → ratio 변환
         - 최근 7일 이내 값만 신선한 것으로 간주
    2차: allow_network_fallback=True인 수집 경로에서만 yfinance 직접 호출.
         UI/AI 조회 경로는 False로 호출하여 DB 데이터만 사용한다.

    Returns:
        MDD 비율 (예: -0.15 = -15%) 또는 None
    """
    # ── 1차: portfolio_etf 에서 최신 QQQ mdd_52w 조회 ──────────────
    try:
        with get_connection() as con:
            cur = con.execute("""
                SELECT date, mdd_52w FROM portfolio_etf
                 WHERE ticker = 'QQQ' AND mdd_52w IS NOT NULL
                   AND date <= ?
                 ORDER BY date DESC LIMIT 1
            """, (kst_today().isoformat(),))
            row = cur.fetchone()
        if row is not None:
            db_date = row[0]
            db_mdd_pct = finite_or_none(row[1])   # N1: 비유한이면 None → yfinance 폴백
            if db_mdd_pct is None:
                print("[Warning] portfolio_etf QQQ mdd_52w 비유한 값")
            else:
                # 스테일 체크: DB 값이 7일 이내인지 확인
                try:
                    from datetime import datetime, date as _d
                    db_dt = datetime.strptime(db_date, "%Y-%m-%d").date()
                    age_days = (_d.today() - db_dt).days
                except Exception:
                    age_days = 0  # 파싱 실패 시 캐시 신선한 것으로 간주
                if age_days <= 7:
                    # portfolio_etf.mdd_52w 는 % 단위이므로 /100 → ratio
                    return round(db_mdd_pct / 100.0, 4)
                else:
                    print(
                        f"[Info] portfolio_etf QQQ mdd_52w 스테일 "
                        f"({db_date}, {age_days}일 경과)")
                    if not allow_network_fallback:
                        # 조회 화면은 네트워크 대신 마지막 권위 값을 표시한다.
                        # 별도 data_quality 신선도 게이트가 stale 행동을 차단한다.
                        return round(db_mdd_pct / 100.0, 4)
    except Exception as e:
        print(f"[Warning] portfolio_etf 조회 실패: {e}")

    # ── 2차: 지정 수집 경로에서만 yfinance 직접 호출 ───────────────
    if not allow_network_fallback:
        return None
    try:
        import yfinance as yf
        hist = yf.Ticker("QQQ").history(period="1y")
        if hist.empty:
            return None
        # v2026.06.16: NaN 제거 — current=nan 이면 mdd=nan → 'nan<=-0.10' False
        # → 위기인데 평시(priority 4)로 오판하는 위험 차단
        closes  = hist["Close"].dropna()
        if closes.empty:
            return None
        peak    = float(closes.max())
        current = float(closes.iloc[-1])
        if peak <= 0:
            return None
        return round((current - peak) / peak, 4)
    except Exception as e:
        print(f"[Warning] yfinance 호출 실패: {e}")
        return None


# ──────────────────────────────────────────────
# 매매 지시서 생성 (v4.0 확장)
# ──────────────────────────────────────────────

# ══════════════════════════════════════════════════════════════════════
# regime_fix_patch.py
#
# analyzers/regime.py — _build_action_items() 함수 수정 패치
#
# 수정 이력:
#   v4.1  2026-04-10  [BUG FIX] 본대 1차 격발 시 Green Light → QLD 체급 미적용 버그 수정
#                     [BUG FIX] priority==0 WATCH 지시에 거시 신호등 연동 설명 추가
#                     [BUG FIX] priority==3 standby 분기에서 선발대/본대 무기 혼동 버그 수정
#   v4.8  2026-05-06  [OPTION B-②] 평시 분기 자산별 정적 Max + 동적 룰 정밀화
#                     [BUG FIX] QLD §2-C #1 Let Run 룰 무시 문제 해결
# ══════════════════════════════════════════════════════════════════════


# ──────────────────────────────────────────────────────────────────────
# v4.8 옵션 B-③ — 인플레 특수 기동 자동 판정 (§INFLATION_SPECIAL)
#
# 6-a 사전 경보: T10YIE > 2.5% AND WTI 1M > +15% → KMLM/GDE 14→17%
# 6-b 본 발동:   SPY+TLT 1M 동반 하락 AND (GLD or KMLM) 1M 양수
#                → KMLM/GDE 14→20%
# 해제: T10YIE ≤ 2.3 OR WTI 1M ≤ +5% (히스테리시스는 후속 Phase에서)
# ──────────────────────────────────────────────────────────────────────

# (v2026.06.13 死코드 제거) _calc_1m_change_from_market — 사용처 0.
# 옵션 B-④에서 WTI_1M/GLD_1M(수집기 derived) + portfolio_etf.ret_1m 으로
# 대체된 잔재였고, 주말 복제 행 윈도우 버그도 안고 있었음.


def _judge_inflation_special(
    t10yie: float | None,
    wti_1m: float | None,
    spy_1m: float | None,
    tlt_1m: float | None,
    gld_1m: float | None,
    kmlm_1m: float | None,
) -> dict:
    """§INFLATION_SPECIAL 6-a 사전 경보 / 6-b 본 발동 자동 판정.

    All 1M 인자는 decimal (-0.15 = -15%) 가정.
    Returns:
        {
            "stage": "off" | "pre_alert" | "active",
            "label": str,
            "reason": str,
            "kmlm_max": 0.14 | 0.17 | 0.20,
            "gde_max":  0.14 | 0.17 | 0.20,
            "inputs": {...}  # 디버깅용
        }
    """
    from config import INFLATION_SPECIAL as cfg

    inputs = {
        "t10yie": t10yie, "wti_1m": wti_1m, "spy_1m": spy_1m,
        "tlt_1m": tlt_1m, "gld_1m": gld_1m, "kmlm_1m": kmlm_1m,
    }

    # ── 6-b 본 발동 우선 체크 (스태그/인플레 동시 발현) ────────────
    # 조건: SPY+TLT 1M 동반 하락 AND (GLD or KMLM) 1M 양수
    if (spy_1m is not None and tlt_1m is not None
            and spy_1m < 0 and tlt_1m < 0):
        gld_pos  = gld_1m is not None and gld_1m > 0
        kmlm_pos = kmlm_1m is not None and kmlm_1m > 0
        if gld_pos or kmlm_pos:
            trigger_assets = []
            if gld_pos:  trigger_assets.append(f"GLD {gld_1m*100:+.1f}%")
            if kmlm_pos: trigger_assets.append(f"KMLM {kmlm_1m*100:+.1f}%")
            return {
                "stage": "active",
                "label": "🔥 §INFLATION 6-b 본 발동",
                "reason": (
                    f"SPY/TLT 1M 동반 하락 (SPY {spy_1m*100:+.1f}%, "
                    f"TLT {tlt_1m*100:+.1f}%) + "
                    f"방어 자산 양수 ({', '.join(trigger_assets)}) "
                    f"→ KMLM/GDE 상한 20% 일시 확장"
                ),
                "kmlm_max": cfg["full_expand"],
                "gde_max":  cfg["full_expand"],
                "inputs":   inputs,
            }

    # ── 6-a 사전 경보 ─────────────────────────────────────────────
    # 조건: T10YIE > 2.5% AND WTI 1M > +15%
    if (t10yie is not None and wti_1m is not None
            and t10yie > cfg["t10yie_trigger"]
            and wti_1m > cfg["wti_1m_trigger"]):
        return {
            "stage": "pre_alert",
            "label": "⚠️ §INFLATION 6-a 사전 경보",
            "reason": (
                f"T10YIE {t10yie:.2f}% > {cfg['t10yie_trigger']:.1f}% "
                f"AND WTI 1M {wti_1m*100:+.1f}% > "
                f"{cfg['wti_1m_trigger']*100:+.0f}% "
                f"→ KMLM/GDE 상한 17% 사전 확장 준비"
            ),
            "kmlm_max": cfg["pre_expand"],
            "gde_max":  cfg["pre_expand"],
            "inputs":   inputs,
        }

    # ── 평시 ──────────────────────────────────────────────────────
    return {
        "stage":    "off",
        "label":    "✅ §INFLATION 평시",
        "reason":   "T10YIE/WTI/SPY/TLT 모두 평시 구간",
        "kmlm_max": 0.14,
        "gde_max":  0.14,
        "inputs":   inputs,
    }


# ──────────────────────────────────────────────────────────────────────
# v4.8 옵션 B-② — 자산별 동적 밴드 헬퍼 (평시 매매 지시용)
# ──────────────────────────────────────────────────────────────────────

def _get_asset_band(
    ticker: str,
    asset_cfg: dict,
    inflation_state: str = "off",
    hourglass_active: bool = False,
    bubble_qld_max: float | None = None,
) -> tuple[float, float, str]:
    """
    티커 + 동적 룰 → (min_pct, max_pct, max_label)

    Args:
        ticker: 자산 티커
        asset_cfg: PORTFOLIO_TICKERS 단일 항목
        inflation_state: "off" / "pre_alert" (6-a) / "active" (6-b)
        hourglass_active: §HOURGLASS 모래시계 활성 여부
        bubble_qld_max: §2-E Layer 1 거품 상한 (decimal, QLD 전용) 또는 None

    Returns:
        (min_pct, max_pct, max_label)

    QLD 이중 상한 (v2026.05.01 옵션 C):
        max = min(Layer 1 거품 상한, Layer 2 컷로스/모래시계 상한)
    """
    min_pct = asset_cfg.get("min", 0.07)
    max_pct = asset_cfg.get("max", 0.14)
    max_label = "정상"

    # 1. §HOURGLASS 모래시계 활성 (QLD 15% / RSSY 15%)
    if hourglass_active:
        hg_max = asset_cfg.get("max_hourglass")
        if hg_max is not None:
            max_pct = hg_max
            max_label = "§HOURGLASS 모래시계 활성"

    # 2. §INFLATION_SPECIAL — KMLM/GDE 동적 확장
    if ticker in ("KMLM", "GDE"):
        if inflation_state == "active":
            full = asset_cfg.get("max_inflation_full")
            if full is not None:
                max_pct = full
                max_label = "§INFLATION 6-b 본 발동"
        elif inflation_state == "pre_alert":
            pre = asset_cfg.get("max_inflation_pre")
            if pre is not None:
                max_pct = pre
                max_label = "§INFLATION 6-a 사전 경보"

    # 3. (v2026.05.01 옵션 C) §2-E Layer 1 거품 상한 — QLD 전용
    if ticker == "QLD" and bubble_qld_max is not None and bubble_qld_max < max_pct:
        max_pct = bubble_qld_max
        max_label = "§2-E Layer 1 거품 사전 조정"

    return min_pct, max_pct, max_label


def _build_action_items(priority: int, qqq_mdd: float | None,
                         holdings: dict, macro_light: str,
                         vix_weather: str, semi: dict,
                         cutloss: dict, reverse_vix: dict,
                         mdd_alert: bool = False,
                         sma20_days: int = 0,
                         gear_state: str = "standby",
                         extreme_fear: dict | None = None,
                         skew_brake: dict | None = None,
                         factor_rotation: dict | None = None,
                         hourglass: dict | None = None,
                         whipsaw: dict | None = None,
                         move_band: dict | None = None,
                         inflation_special: dict | None = None,
                         bubble_layer1: dict | None = None) -> list:
    """
    현재 레짐 판정 결과를 바탕으로 매매 지시서 리스트를 생성.

    [v4.1 수정 요약]
    ─────────────────────────────────────────────────────────────────
    ① priority == 0 (1단계 MDD) WATCH 지시:
       - weapon을 "QQQ"로 고정하던 것을 제거하고 reason에 신호등 안내 추가.
       - 본대 1차 격발 시 무기는 아래 ② 규칙에 따라 달라지므로
         WATCH 단계에서 미리 고정하면 안 됨.

    ② priority == 3, gear_state == "standby" (반격 대기 → 격발) 분기:
       - 기존: weapon = "QQQ" 무조건 고정  ← BUG
       - 수정:
           · 선발대(scout)는 신호등에 무관하게 항상 QQQ (방법론 §2-D Phase1)
           · 본대 1차(main_1): Green → QLD, Yellow → QQQ (방법론 §2-D Phase2 격발1차)
           · 본대 2차(main_2): 항상 QLD (방법론 §2-D Phase2 격발2차)

    ③ priority == 3, gear_state == "scout_qqq" (선발대 집행 완료 → 본대 1차 대기):
       - 기존: "60일선 돌파 확인" 조건만 표시  ← 방법론과 다름
       - 수정: 본대 1차는 20일선 3일 안착 + VIX<45 (방법론 §2-D 격발 1차)
               Green → QLD / Yellow → QQQ 분기 추가

    ④ 모든 weapon 필드는 실제 집행할 종목명으로 통일.
       ("SGOV"는 매수 대상이 SGOV일 때만. "QLD" or "QQQ"는 매수 대상 명시)
    ─────────────────────────────────────────────────────────────────
    """
    from config import PORTFOLIO_TICKERS, MDD_LEVELS, MACRO_LIGHT_RULES

    items = []
    target = {p["ticker"]: p["weight"] * 100
              for p in PORTFOLIO_TICKERS if p["weight"] > 0}

    mdd_pct = qqq_mdd * 100 if qqq_mdd is not None else 0

    # ── ★ v4.7: 극단공포 합류 예외 승격 판정 ────────────────────────────
    # 방법론 §2-D: 선발대(40%)에만 적용. Red/yellow_deep 시 미적용.
    # Yellow + 극단공포 세 조건 충족 → 선발대만 Green 취급.
    extreme_fear_active = bool(extreme_fear and extreme_fear.get("active"))
    scout_as_green = extreme_fear_active and macro_light == "yellow"

    # yellow_deep 선발대 축소 비율 (config MACRO_LIGHT_RULES["yellow_deep"]["scout_pct"])
    yd_scout_pct = MACRO_LIGHT_RULES.get("yellow_deep", {}).get("scout_pct", 0.20)

    # ── 무기 체급 결정 헬퍼 ──────────────────────────────────────────
    # 방법론 §2-D Phase2:
    #   본대 1차(20일선 3일 안착): Green → QLD, Yellow/Red → QQQ
    #   본대 2차(60일선 돌파)    : Green/Yellow/Red → QLD
    #                              (Yellow: Yellow 해소 후 / Red: Red 해소 후)
    def _weapon_main1(light: str) -> str:
        """본대 1차 격발 무기 결정"""
        return "QLD" if light == "green" else "QQQ"

    def _weapon_main2(_light: str) -> str:
        """본대 2차 격발 무기 결정 (신호등 무관 QLD — 단 해소 조건 다름)"""
        return "QLD"

    def _reason_main1(light: str, weapon: str) -> str:
        if light == "green":
            return (
                f"🟢 본대 1차 격발 [Green Light] — "
                f"20일선 3일 안착 + VIX<45 → SGOV+달러현금 통합 풀 절반을 {weapon}(2배수) 투하 "
                f"+ 보유 QQQ 선발대 전량 {weapon}으로 스위칭"
            )
        elif light in ("yellow", "yellow_deep"):
            return (
                f"🟡 본대 1차 격발 [Yellow Light] — "
                f"20일선 3일 안착 + VIX<45 → SGOV+달러현금 통합 풀 절반을 {weapon}(1배수) 투하"
                f" (QLD 업그레이드는 Yellow 해소 + 60일선 돌파 후)"
            )
        else:  # red
            return (
                f"🔴 본대 1차 격발 불가 [Red Light] — "
                f"Red 해소 전까지 20일선 안착으로 격발 금지. 60일선 돌파 대기."
            )

    def _reason_main2(light: str) -> str:
        if light == "green":
            return (
                "🟢 본대 2차 격발 [Green Light] — "
                "60일선 돌파 + VIX<30 → SGOV+달러현금 통합 풀 전량 QLD(2배수) 최종 투하"
            )
        elif light in ("yellow", "yellow_deep"):
            return (
                "🟡 본대 2차 격발 [Yellow Light] — "
                "60일선 돌파 + VIX<30 + Yellow 해소 → 보유 QQQ 전량 QLD 스위칭 + 잔여 통합 풀 QLD 투하"
            )
        else:  # red
            return (
                "🔴 본대 2차 격발 [Red Light] — "
                "Red 해소(샴룰<0.5 AND HY<5%) 확인 후 다음 이평선 돌파 시 QLD 업그레이드"
            )

    # ── QLD 컷로스 최우선 처리 ────────────────────────────────────────
    if cutloss["status"] == "cutloss_2":
        items.append({
            "action": "SELL", "ticker": "QLD",
            "target_pct": cutloss["tier2_target"],
            "current_pct": cutloss["current_pct"],
            "reason": cutloss["label"],
            # 위기 중에는 §2-D 통합 풀로, 평시에는 시장노출 유지용 SPY로 이동.
            "weapon": "SGOV" if priority in (0, 1, 2) else "SPY",
        })
    elif cutloss["status"] == "cutloss_1":
        items.append({
            "action": "SELL", "ticker": "QLD",
            "target_pct": cutloss["tier1_target"],
            "current_pct": cutloss["current_pct"],
            "reason": cutloss["label"],
            "weapon": "SGOV" if priority in (0, 1, 2) else "SPY",
        })

    # ── 역VIX 수확 지시 ──────────────────────────────────────────────
    if reverse_vix["active"]:
        items.append({
            "action": "SELL", "ticker": "방어자산",
            "reason": f"🔥 역VIX 수확 — {reverse_vix['reason']} → 10~20% 추가 매도 후 SGOV",
            "weapon": "SGOV",
        })

    # ── SEMI 신호 지시 ────────────────────────────────────────────────
    for label in semi.get("active", []):
        items.append({
            "action": "WATCH", "ticker": "SEMI",
            "reason": f"⚡ SEMI 신호 발동: {label}",
            "weapon": "SGOV",
        })

    # ── ★ v4.7: SKEW 감속 장치 경보 (§2-B) ─────────────────────────────
    if skew_brake and skew_brake.get("active"):
        items.append({
            "action": "WATCH", "ticker": "적립",
            "reason": skew_brake["label"],
            "weapon": "SGOV",
        })

    # ── ★ v4.7: MOVE 중간 단계 (§4-1) ────────────────────────────────
    # SEMI 신호3 (MOVE≥130 + HY≥5%) 과는 별도 — 중복 지시는 reason 에서 통합 표기.
    if move_band:
        mb_band = move_band.get("band")
        cur_rssb = move_band.get("current_rssb", 20.0)
        tgt_rssb = move_band.get("target_rssb_pct", 20.0)
        if mb_band == "trigger" and move_band.get("active"):
            # RSSB 매도 지시 — 단, 이미 15% 이하면 매도 없이 적립 제외로 대체
            if cur_rssb > tgt_rssb + 0.5:
                items.append({
                    "action": "SELL", "ticker": "RSSB",
                    "target_pct": tgt_rssb,
                    "current_pct": round(cur_rssb, 1),
                    "reason": move_band["reason"],
                    "weapon": "SGOV",
                })
            else:
                items.append({
                    "action": "WATCH", "ticker": "RSSB",
                    "reason": (
                        f"⚠️ MOVE 격발이나 RSSB {cur_rssb:.1f}% ≤ "
                        f"{tgt_rssb:.0f}% — 추가 매도 없이 적립 제외로 대체 "
                        f"(MOVE<100 복귀 시까지 유지)"
                    ),
                    "weapon": None,
                })
        elif mb_band == "extreme" and move_band.get("active"):
            # 극단 + TLT<0 — SEMI 신호3 와 중복될 수 있음. 여기는 MOVE 격발 지시만.
            if cur_rssb > tgt_rssb + 0.5:
                items.append({
                    "action": "SELL", "ticker": "RSSB",
                    "target_pct": tgt_rssb,
                    "current_pct": round(cur_rssb, 1),
                    "reason": move_band["reason"] + " | SEMI 신호3 와 병행 확인",
                    "weapon": "SGOV",
                })
        elif mb_band in ("caution", "trigger_hold", "extreme"):
            # caution / trigger_hold / extreme-미발동 — 적립 제외 WATCH
            items.append({
                "action": "WATCH", "ticker": "적립",
                "reason": move_band["reason"],
                "weapon": "SGOV",
            })
        elif move_band.get("release"):
            # 해제 — RSSB 원상 복구 매수
            if cur_rssb < tgt_rssb - 0.5:
                items.append({
                    "action": "BUY", "ticker": "RSSB",
                    "target_pct": tgt_rssb,
                    "current_pct": round(cur_rssb, 1),
                    "reason": move_band["reason"],
                    "weapon": "RSSB",
                })
            else:
                items.append({
                    "action": "WATCH", "ticker": "RSSB",
                    "reason": move_band["reason"],
                    "weapon": None,
                })

    # ── ★ v4.7: 모래시계 규칙 (§4-A) ────────────────────────────────────
    if hourglass:
        if hourglass.get("active"):
            cur_qld    = hourglass["current_qld"]
            cur_rssy   = hourglass["current_rssy"]
            tgt_qld    = hourglass["target_qld_pct"]
            tgt_rssy   = hourglass["target_rssy_pct"]
            # 오차 0.5%p 허용 — 이미 목표에 도달한 경우 재지시 방지
            if cur_qld > tgt_qld + 0.5:
                items.append({
                    "action": "SELL", "ticker": "QLD",
                    "target_pct": tgt_qld,
                    "current_pct": cur_qld,
                    "reason": hourglass["reason"],
                    "weapon": "RSSY",
                })
            if cur_rssy < tgt_rssy - 0.5:
                items.append({
                    "action": "BUY", "ticker": "RSSY",
                    "target_pct": tgt_rssy,
                    "current_pct": cur_rssy,
                    "reason": f"모래시계 내부행동 — RSSY {cur_rssy:.1f}→{tgt_rssy:.0f}%",
                    "weapon": "RSSY",
                })
        elif hourglass.get("release"):
            items.append({
                "action": "SELL", "ticker": "RSSY",
                "target_pct": 10.0,
                "current_pct": hourglass.get("current_rssy", 15.0),
                "reason": hourglass["reason"],
                "weapon": "QLD",
            })
            items.append({
                "action": "BUY", "ticker": "QLD",
                "target_pct": 20.0,
                "current_pct": hourglass.get("current_qld", 15.0),
                "reason": "모래시계 해제 — SGOV 전량 QLD 융단 폭격 (평시 복귀)",
                "weapon": "QLD",
            })
        elif hourglass.get("emergency_release"):
            items.append({
                "action": "WATCH", "ticker": "QLD",
                "reason": hourglass["reason"],
                "weapon": "QLD",
            })

    # ── ★ v4.7: 팩터 순환 기동 (§2-H) ──────────────────────────────────
    if factor_rotation and factor_rotation.get("switch_needed"):
        cur_pos  = factor_rotation["current_position"]
        tgt_pos  = factor_rotation["target_position"]
        reason   = factor_rotation["reason"]
        # 매도 지시 (현 포지션 전량 매도)
        items.append({
            "action": "SELL", "ticker": cur_pos,
            "target_pct": 0.0,
            "current_pct": holdings.get(cur_pos, 10.0),
            "reason": f"팩터 순환 스위칭 — {cur_pos}→{tgt_pos}. " + reason,
            "weapon": tgt_pos,
        })
        # 매수 지시 (신규 포지션 10% 진입)
        items.append({
            "action": "BUY", "ticker": tgt_pos,
            "target_pct": 10.0,
            "current_pct": holdings.get(tgt_pos, 0.0),
            "reason": f"팩터 순환 재진입 — {tgt_pos} 10% 매수. " + reason,
            "weapon": tgt_pos,
        })
    elif factor_rotation and factor_rotation.get("gray_zone"):
        items.append({
            "action": "WATCH", "ticker": factor_rotation["current_position"],
            "reason": factor_rotation["label"] + " | " + factor_rotation["reason"],
            "weapon": None,
        })

    # ── priority == 0: 1단계 MDD (-10% ~ -20%) ───────────────────────
    if priority == 0:
        if mdd_alert:
            # -15% 경보: 모니터링만
            items.append({
                "action": "WATCH", "ticker": "방어자산",
                "reason": (
                    f"QQQ MDD {mdd_pct:.1f}% — [경보] -15% 구간. "
                    "1단계 룰 계속 유지. 위기 알파(KMLM/CTA/EDV) 수확 타이밍 모니터링. "
                    "신규 매수/매도 없음."
                ),
                "weapon": None,
            })
        else:
            # -10% 진입: 1단계 교전
            items.append({
                "action": "SELL", "ticker": "수익권자산",
                "reason": (
                    f"QQQ MDD {mdd_pct:.1f}% — [1단계 교전] "
                    "수익권 방어자산 Min까지 매도 → SGOV 실탄 확보. "
                    "Green Light 시 매도금 40% QQQ 선발대 즉시 매수, "
                    "Yellow/Red 시 100% SGOV 파킹."
                ),
                "weapon": "SGOV",
            })

            # ★ 핵심 수정: 본대 1차 대기 WATCH — 신호등 분기 명시
            # (실제 격발 시점의 weapon은 sma20_days >= 3 이 되는 시점에
            #  priority==3 counterattack 분기에서 처리됨)
            weapon_hint = _weapon_main1(macro_light)
            items.append({
                "action": "WATCH", "ticker": "QQQ",
                "reason": (
                    f"⏳ 본대 1차 격발 대기 — 20일선 3일 안착({sma20_days}/3일) + VIX<45. "
                    f"거시 신호등: {macro_light.upper()} → "
                    f"격발 시 무기: {weapon_hint}"
                    + (" (2배수)" if weapon_hint == "QLD" else " (1배수, Yellow 해소 후 QLD 업그레이드)")
                ),
                # ★ weapon은 None — 아직 격발 전이므로 매매 달력 연동 방지
                "weapon": None,
            })

    # ── priority == 1: 2단계 MDD (-20% ~ -30%) ───────────────────────
    elif priority == 1:
        edv_now  = holdings.get("EDV",  10.0)
        kmlm_now = holdings.get("KMLM", 10.0)
        if edv_now > 7.0:
            items.append({
                "action": "SELL", "ticker": "EDV",
                "target_pct": 7.0, "current_pct": edv_now,
                "reason": f"2단계 위기 알파 수확 — EDV {edv_now:.1f}%→7% 매도 → SGOV",
                "weapon": "SGOV",
            })
        if kmlm_now > 7.0:
            items.append({
                "action": "SELL", "ticker": "KMLM",
                "target_pct": 7.0, "current_pct": kmlm_now,
                "reason": f"2단계 위기 알파 수확 — KMLM {kmlm_now:.1f}%→7% 매도 → SGOV",
                "weapon": "SGOV",
            })

        # 2단계에서도 선발대는 QQQ, 본대 무기는 신호등 분기
        if macro_light == "green":
            items.append({
                "action": "BUY", "ticker": "QQQ",
                "reason": (
                    f"2단계 선발대 [Green Light] — "
                    "매도금 40% QQQ(1배수) 즉시 VWAP 매수. 나머지 60% SGOV 파킹. "
                    "이후 20일선 3일 안착 시 본대 1차 → QLD(2배수) 투하."
                ),
                "weapon": "QQQ",
            })
        elif macro_light == "yellow_deep":
            # ★ v4.7: yellow_deep — 선발대 20% QQQ (기존 40%에서 축소)
            items.append({
                "action": "BUY", "ticker": "QQQ",
                "reason": (
                    f"2단계 선발대 [Yellow 심화 — HY 5~6%] — "
                    f"초기 실탄 총액의 {int(yd_scout_pct*100)}%만 QQQ(1배수) 즉시 매수. "
                    f"나머지 {int((1-yd_scout_pct)*100)}% SGOV 파킹. "
                    "본대 1차/2차에서 각 40%p씩 회수 투하 예정."
                ),
                "weapon": "QQQ",
            })
        elif macro_light == "yellow" and scout_as_green:
            # ★ v4.7: 극단공포 합류 예외 — Yellow → Green 취급, 선발대 40% QQQ
            items.append({
                "action": "BUY", "ticker": "QQQ",
                "reason": (
                    f"⚡ 2단계 선발대 [극단공포 예외 — Yellow→Green 승격] — "
                    "F&G≤20 + BB≤-30 + VIX≥30 충족 → 매도금 40% QQQ(1배수) 즉시 매수. "
                    "본대(60%) 격발 조건은 기존 Yellow 룰 유지."
                ),
                "weapon": "QQQ",
            })
        elif macro_light == "yellow":
            items.append({
                "action": "WATCH", "ticker": "SGOV",
                "reason": (
                    f"2단계 [Yellow Light] — "
                    "선발대 없음. 100% SGOV 파킹. "
                    "20일선 3일 안착 후 QQQ(1배수) 투하. "
                    "60일선 돌파 + Yellow 해소 시 QLD(2배수) 업그레이드."
                ),
                "weapon": "SGOV",
            })
        else:  # red
            items.append({
                "action": "WATCH", "ticker": "SGOV",
                "reason": (
                    f"2단계 [Red Light] — "
                    "선발대 없음. 100% SGOV 파킹. "
                    "60일선 돌파 + VIX<30 조건 달성 시에만 QQQ(1배수) 투하 허용."
                ),
                "weapon": "SGOV",
            })

    # ── priority == 2: 3단계 MDD (-30%+) ─────────────────────────────
    elif priority == 2:
        items.append({
            "action": "BUY", "ticker": "QLD",
            "reason": (
                f"QQQ MDD {mdd_pct:.1f}% — 3단계 풀베팅. "
                "모래시계 제약 해제. SGOV 전량 QLD 투하."
            ),
            "weapon": "QLD",
        })

    # ── priority == 3: VIX 경보 / 반격 ──────────────────────────────
    elif priority == 3:
        if vix_weather == "storm":
            # 태풍: 매수 중지
            items.append({
                "action": "WATCH", "ticker": "QQQ",
                "reason": "VIX 태풍 구간. 신규 매수 중지. 딥바이 격발 조건 대기.",
                "weapon": "SGOV",
            })

        elif vix_weather == "counterattack" and macro_light == "green":
            # ────────────────────────────────────────────────────────
            # ★ 핵심 수정: gear_state별 QLD/QQQ 분기
            # ────────────────────────────────────────────────────────

            if gear_state == "standby":
                # 아직 선발대 미집행 → 선발대는 신호등 무관 항상 QQQ
                if sma20_days >= 3:
                    items.append({
                        "action": "BUY", "ticker": "QQQ",
                        "reason": (
                            "🟢 반격 격발 [선발대] — "
                            "20일선 3일 안착 + VIX<45 + 거시 Green → "
                            "SGOV 매도금 40% QQQ(1배수) 즉시 VWAP 매수"
                        ),
                        # 선발대는 신호등 무관 QQQ (방법론 §2-D Phase1)
                        "weapon": "QQQ",
                    })
                else:
                    weapon_hint = _weapon_main1(macro_light)
                    items.append({
                        "action": "WATCH", "ticker": "QQQ",
                        "reason": (
                            f"🟢 반격 격발 대기 — 20일선 안착 {sma20_days}/3일 진행 중. "
                            f"안착 완료 시 선발대 QQQ 매수 → "
                            f"이후 본대 1차 무기: {weapon_hint}"
                            + (" (QLD 2배수)" if weapon_hint == "QLD" else " (QQQ 1배수)")
                        ),
                        "weapon": None,
                    })

            elif gear_state == "scout_qqq":
                # 선발대 집행 완료 → 본대 1차 대기 (20일선 안착 후 격발)
                # ★ 수정: 기존 "60일선 돌파" 조건은 2차 격발 조건이므로 잘못됨
                weapon  = _weapon_main1(macro_light)
                reason  = _reason_main1(macro_light, weapon)
                # 실제 격발 가능 여부 확인 (sma20_days >= 3)
                if sma20_days >= 3:
                    items.append({
                        "action": "BUY", "ticker": weapon,
                        "reason": reason,
                        # ★ 핵심: Green Light면 QLD, Yellow면 QQQ
                        "weapon": weapon,
                    })
                else:
                    items.append({
                        "action": "WATCH", "ticker": weapon,
                        "reason": (
                            f"본대 1차 격발 대기 — 20일선 안착 {sma20_days}/3일 진행 중. "
                            f"안착 완료 시 {weapon} 투하 예정. | " + reason
                        ),
                        "weapon": None,
                    })

            elif gear_state == "main_qqq":
                # 본대 1차 집행 완료 → 본대 2차 대기 (60일선 돌파)
                items.append({
                    "action": "BUY", "ticker": "QLD",
                    "reason": _reason_main2(macro_light),
                    "weapon": "QLD",
                })

            else:
                # main_qld: 전 트랜치 완료
                items.append({
                    "action": "HOLD", "ticker": "ALL",
                    "reason": "✅ 전 격발 트랜치 집행 완료 — 시스템 유지",
                    "weapon": None,
                })

        elif vix_weather == "counterattack" and macro_light in ("yellow", "yellow_deep"):
            # Yellow 반격 — yellow_deep(20%)/극단공포(40% 승격)/일반 yellow(선발대 없음) 분기
            if gear_state == "standby":
                if macro_light == "yellow_deep":
                    # ★ v4.7: yellow_deep — 선발대 20% QQQ
                    if sma20_days >= 3:
                        items.append({
                            "action": "BUY", "ticker": "QQQ",
                            "reason": (
                                f"🟡 반격 선발대 [Yellow 심화 — HY 5~6%] — "
                                f"초기 실탄 총액의 {int(yd_scout_pct*100)}%만 QQQ(1배수) 즉시 VWAP 매수. "
                                f"나머지 {int((1-yd_scout_pct)*100)}% SGOV 파킹."
                            ),
                            "weapon": "QQQ",
                        })
                    else:
                        items.append({
                            "action": "WATCH", "ticker": "QQQ",
                            "reason": (
                                f"🟡 반격 선발대 대기 [Yellow 심화] — "
                                f"20일선 안착 {sma20_days}/3일 진행 중. "
                                f"안착 완료 시 초기 실탄 총액의 {int(yd_scout_pct*100)}% QQQ 매수."
                            ),
                            "weapon": None,
                        })
                elif scout_as_green:
                    # ★ v4.7: 극단공포 예외 — Yellow→Green 선발대 40% QQQ
                    if sma20_days >= 3:
                        items.append({
                            "action": "BUY", "ticker": "QQQ",
                            "reason": (
                                "⚡ 반격 선발대 [극단공포 예외 — Yellow→Green 승격] — "
                                "F&G≤20 + BB≤-30 + VIX≥30 충족 → SGOV 40% QQQ(1배수) 즉시 VWAP 매수"
                            ),
                            "weapon": "QQQ",
                        })
                    else:
                        items.append({
                            "action": "WATCH", "ticker": "QQQ",
                            "reason": (
                                "⚡ 반격 선발대 대기 [극단공포 예외] — "
                                f"20일선 안착 {sma20_days}/3일. 완료 시 QQQ 40% 매수."
                            ),
                            "weapon": None,
                        })
                else:
                    # 일반 Yellow: 선발대 없음, 본대 1차 대기
                    items.append({
                        "action": "WATCH", "ticker": "QQQ",
                        "reason": (
                            "🟡 반격 대기 [Yellow Light] — "
                            "선발대 없음. 20일선 3일 안착 + VIX<45 달성 시 SGOV 절반 QQQ(1배수) 투하. "
                            f"현재 안착 {sma20_days}/3일."
                        ),
                        "weapon": None,
                    })
            elif gear_state == "scout_qqq":
                if sma20_days >= 3:
                    items.append({
                        "action": "BUY", "ticker": "QQQ",
                        "reason": _reason_main1(macro_light, "QQQ"),
                        "weapon": "QQQ",
                    })
            elif gear_state == "main_qqq":
                items.append({
                    "action": "BUY", "ticker": "QLD",
                    "reason": _reason_main2(macro_light),
                    "weapon": "QLD",
                })
            else:
                items.append({
                    "action": "HOLD", "ticker": "ALL",
                    "reason": "✅ Yellow Light 격발 완료 — 시스템 유지",
                    "weapon": None,
                })
        else:
            # 일반 경계: 듀얼 모멘텀
            items.append({
                "action": "WATCH", "ticker": "QQQ",
                "reason": (
                    "VIX 경계 구간. 듀얼 모멘텀 자본 통제 — "
                    "1위 자산 50% 매수 / SGOV 50% 파킹"
                ),
                "weapon": "QQQ",
            })

    # ── priority == 4: 평시 밴드 리밸런싱 (v4.8 옵션 B-② + v2026.05.01 옵션 C) ─────
    # 변경점:
    #   ① 자산별 정적 Max/Min (PORTFOLIO_TICKERS의 min/max)
    #   ② QLD 특수: §2-C #1 Let Run + §2-E Layer 1(거품) + Layer 2(컷로스)
    #   ③ §HOURGLASS / §INFLATION_SPECIAL 동적 max 반영
    #   ④ QLD 초과분 → SPY 이동 (§2-E v2026.05.01 — 시장 노출 유지)
    else:
        # 동적 룰 상태
        hg_active = bool(hourglass and hourglass.get("active"))
        infl_state = (inflation_special or {}).get("stage", "off")
        # (옵션 C) Layer 1 거품 상한
        bubble_max = (bubble_layer1 or {}).get("qld_max")

        for ticker, t_pct in target.items():
            c_pct = holdings.get(ticker, t_pct)
            asset_cfg = next(
                (a for a in PORTFOLIO_TICKERS if a["ticker"] == ticker),
                None,
            )
            if not asset_cfg:
                continue

            min_dec, max_dec, max_label = _get_asset_band(
                ticker, asset_cfg, infl_state, hg_active,
                bubble_qld_max=bubble_max,
            )
            min_pct = min_dec * 100
            max_pct = max_dec * 100

            # ★ QLD 특수 처리 (§2-C #1 Let Run + §2-E 이중 상한) ─────────
            if ticker == "QLD":
                cls = (cutloss or {}).get("status", "ok")
                # 컷로스 지시는 함수 선두에서 실제 30/20 또는 25/15 목표로
                # 정확히 한 번 생성한다. 여기서 중복 생성하면 경계 목표를 덮는다.
                if cls in ("cutloss_1", "cutloss_2"):
                    continue
                if c_pct > max_pct:
                    items.append({
                        "action": "SELL", "ticker": "QLD",
                        "target_pct": max_pct, "current_pct": round(c_pct, 1),
                        "reason": f"§2-E QLD Hard Cap {max_pct:.0f}% 초과 ({max_label}) → 상한 복귀, SPY 이동",
                        "weapon": "SPY",      # v2026.05.01: 거품/컷로스 매도분 SPY로 이동 (시장 노출 유지)
                    })
                elif c_pct < min_pct:
                    items.append({
                        "action": "BUY", "ticker": "QLD",
                        "target_pct": t_pct, "current_pct": round(c_pct, 1),
                        "reason": f"§2-C #1 QLD Min {min_pct:.0f}% 미달 → 목표 비중 복귀",
                        "weapon": "QLD",
                    })
                else:
                    # 그 외 평시: Let Run — 매매 지시 미생성
                    # 단, Layer 1 거품 활성 (max < 40%) 시 정보성 알림 — 추가 매수 자제
                    if bubble_max is not None and bubble_max < 0.40:
                        items.append({
                            "action": "WATCH", "ticker": "QLD",
                            "target_pct": max_pct, "current_pct": round(c_pct, 1),
                            "reason": (
                                f"§2-E Layer 1 거품 사전 조정 발동 — QLD Hard Cap "
                                f"{max_pct:.0f}% 적용 (현재 {c_pct:.1f}% 보유). "
                                f"Hard Cap 도달 시 추가 매수 자제, 적립금 SPY 이동 권장"
                            ),
                            "weapon": None,
                        })
                continue

            # 다른 자산: 자산별 max/min 기반 ────────────────────────────
            if c_pct > max_pct:
                items.append({
                    "action": "SELL", "ticker": ticker,
                    "target_pct": max_pct, "current_pct": round(c_pct, 1),
                    "reason": f"{ticker} Max {max_pct:.0f}% 초과 ({max_label}) → 상한 복귀",
                    "weapon": "SGOV",
                })
            elif c_pct < min_pct:
                items.append({
                    "action": "BUY", "ticker": ticker,
                    "target_pct": t_pct, "current_pct": round(c_pct, 1),
                    "reason": f"{ticker} Min {min_pct:.0f}% 미달 → 목표 비중 복귀",
                    "weapon": ticker,
                })

    # ── ★ v4.7: 휩소 방지 필터 (§3-B) 후처리 ───────────────────────────
    # 발동 중: QLD/QQQ BUY 지시를 SGOV 파킹 WATCH로 전환. 기존 포지션은 Hold.
    # MDD ≤ -30% (priority==2) 긴급 3단계 풀베팅은 휩소 필터 override로 면제.
    if whipsaw and whipsaw.get("active") and priority != 2:
        filtered = []
        diverted_count = 0
        for it in items:
            is_buy_qld_qqq = (
                it.get("action") == "BUY"
                and it.get("ticker") in ("QLD", "QQQ")
            )
            if is_buy_qld_qqq:
                diverted_count += 1
                # 원 지시를 SGOV 파킹 WATCH로 치환 (기존 포지션은 Hold)
                filtered.append({
                    "action": "WATCH", "ticker": "적립",
                    "reason": (
                        f"🛑 휩소 필터 발동 — 원 지시 [BUY {it.get('ticker')}] 보류, "
                        "적립금 SGOV 파킹. 기존 QLD/QQQ 포지션은 Hold. "
                        f"(원 사유: {it.get('reason', '')[:60]}...)"
                    ),
                    "weapon": "SGOV",
                })
            else:
                filtered.append(it)
        # 맨 앞에 휩소 상태 알림 삽입
        filtered.insert(0, {
            "action": "WATCH", "ticker": "휩소",
            "reason": whipsaw["reason"] + (
                f" | 적립 지시 {diverted_count}건 → SGOV 파킹 전환"
                if diverted_count else ""
            ),
            "weapon": "SGOV",
        })
        items = filtered
    elif whipsaw and whipsaw.get("just_released"):
        # 해제 직후 — 알림만 표시 (실제 매매 지시는 정상 복귀 흐름 그대로)
        items.insert(0, {
            "action": "WATCH", "ticker": "휩소",
            "reason": whipsaw["reason"],
            "weapon": None,
        })

    if not items:
        items.append({
            "action": "HOLD", "ticker": "ALL",
            "reason": "현재 매매 지시 없음 — 시스템 유지",
            "weapon": None,
        })

    return items


# ══════════════════════════════════════════════════════════════════════
# v2026.05.22 Phase 12-② — Annex D Layer 0 / Layer 1 / 4-tier 신호등
# ══════════════════════════════════════════════════════════════════════
# 핵심 설계:
#   기존 _judge_macro_light (3단계: green/yellow/yellow_deep/red) 는 호환성 보존.
#   별도 _judge_annex_d_4tier (4단계: Green/Amber/Orange/Red) 신규 추가.
#   Layer 0 활성 시에만 Amber/Orange/Red 강화 — 거짓신호 비용 최소화.
# ══════════════════════════════════════════════════════════════════════

def _get_market_history(keyword: str, limit: int = 60) -> list[tuple]:
    """market_indicators 시계열 (date, value) 최근 limit 건, 시간 오름차순."""
    from database import get_connection
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT date, value FROM market_indicators
            WHERE keyword = ? AND value IS NOT NULL AND date <= ?
            ORDER BY date DESC LIMIT ?
        """, (keyword, kst_today().isoformat(), limit)).fetchall()
        return list(reversed(rows))
    except Exception:
        return []
    finally:
        con.close()


def _get_weekly_history(keyword: str, weeks: int = 60) -> list[tuple]:
    """주간 시계열 (date, value) — ISO 주별 최신 관측 1개 샘플링, 시간 오름차순.

    v2026.06.12 Phase 18-④ 선행 ①: Layer 0 의 '주 단위' 룰(4주 MA /
    52주 최저 / 연속 주수 / 52주 YoY)이 일간 복제 행 위에서 윈도잉되던
    버그 수정. market_indicators 에는 수집일(일간 복제) 행과 관측일
    (Phase 18-② backfill) 행이 섞여 있어도 같은 ISO 주는 1점으로 합쳐져
    백테 임계(주간 단위)의 의도가 복원된다.
    """
    from database import get_connection
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT date, value FROM market_indicators
            WHERE keyword=? AND value IS NOT NULL
              AND date >= date('now', ?)
              AND date <= ?
            ORDER BY date ASC
        """, (keyword, f"-{weeks * 7 + 21} days", kst_today().isoformat())).fetchall()
    except Exception:
        return []
    finally:
        con.close()
    weekly = {}
    for d, v in rows:
        try:
            iso = date.fromisoformat(d[:10]).isocalendar()
        except ValueError:
            continue
        weekly[(iso[0], iso[1])] = (d, float(v))   # 같은 주 → 마지막(최신) 값
    out = [weekly[k] for k in sorted(weekly.keys())]
    return out[-weeks:]


def _business_age(date_str: str | None) -> int | None:
    """최신 행 날짜 → 오늘까지 경과 영업일 수 (주말 제외). None = 데이터 없음."""
    if not date_str:
        return None
    try:
        d = date.fromisoformat(str(date_str)[:10])
    except ValueError:
        return None
    today = kst_today()
    if d > today:
        return None
    age, cur = 0, d
    while cur < today:
        cur = cur.fromordinal(cur.toordinal() + 1)
        if cur.weekday() < 5:
            age += 1
    return age


def _assess_data_quality(*, decision_at: str | None = None) -> dict:
    """Phase 19-① 데이터 신뢰도 게이트 — 룰 입력의 신선도 판정.

    레벨: ok → degraded(core 1개 stale) → hold_new_buys(core 2개+)
          → blocked(critical 1개+ — 가격·변동성 stale).
    ⚠️ 자동 차단 아님 — 지시서는 생성·표시 유지, 배너로 수동 확인 강제.
    """
    from config import DATA_QUALITY as DQ
    from analyzers.execution_lineage import (
        latest_completed_xnys_session, trading_sessions_after,
    )

    # QQQ 가격은 주문 계산기와 동일한 완료 미국 세션을 센다. 다른 지표의
    # 주간·월간 발표 주기와 기존 평일 허용 범위는 변경하지 않는다.
    decision_at = decision_at or datetime.now(ZoneInfo("Asia/Seoul")).isoformat(
        timespec="seconds")
    completed = latest_completed_xnys_session(decision_at)

    def _latest_date(keyword: str) -> str | None:
        try:
            with get_connection() as con:
                if keyword == "QQQ_PRICE":
                    try:
                        row = con.execute(
                            "SELECT COALESCE(price_asof, date) "
                            "FROM portfolio_etf "
                            "WHERE ticker='QQQ' AND price IS NOT NULL AND date <= ? "
                            "ORDER BY date DESC LIMIT 1",
                            (kst_today().isoformat(),),
                        ).fetchone()
                    except Exception:
                        # migration 전 격리 테스트/구 DB 호환.
                        row = con.execute(
                            "SELECT MAX(date) FROM portfolio_etf "
                            "WHERE ticker='QQQ' AND price IS NOT NULL AND date <= ?",
                            (kst_today().isoformat(),),
                        ).fetchone()
                else:
                    # Phase 32 lineage 정본: materialization 날짜가 아니라 실제
                    # 원천 관측일로 신선도를 판정한다. 테이블이 아예 없는 구 DB만
                    # 명시적인 레거시 폴백을 허용하고, 존재하는 lineage 테이블의
                    # 조회 실패·누락·failed/unknown source는 전부 fail-closed 한다.
                    lineage_table = con.execute(
                        "SELECT 1 FROM sqlite_master "
                        "WHERE type='table' AND name='indicator_meta'"
                    ).fetchone()
                    lineage_active = bool(
                        lineage_table and con.execute(
                            "SELECT 1 FROM indicator_meta LIMIT 1"
                        ).fetchone()
                    )
                    if lineage_active:
                        meta_row = con.execute("""
                            SELECT im.observation_date, im.fetch_status, im.source
                            FROM market_indicators mi
                            LEFT JOIN indicator_meta im
                              ON im.date=mi.date AND im.keyword=mi.keyword
                            WHERE mi.keyword=? AND mi.value IS NOT NULL
                              AND mi.date <= ?
                            ORDER BY mi.date DESC LIMIT 1
                        """, (keyword, kst_today().isoformat())).fetchone()
                        source = str((meta_row or [None, None, None])[2] or "").strip()
                        status = str((meta_row or [None, None, None])[1] or "").strip()
                        if (
                            not meta_row
                            or status not in {"ok", "degraded"}
                            or not source
                            or source.lower() == "unknown"
                        ):
                            return None
                        row = (meta_row[0],)
                    else:
                        row = con.execute(
                            "SELECT MAX(date) FROM market_indicators "
                            "WHERE keyword=? AND value IS NOT NULL AND date <= ?",
                            (keyword, kst_today().isoformat())).fetchone()
            return row[0] if row else None
        except Exception:
            return None

    def _latest_nonfinite(keyword: str) -> bool:
        """N1-c: 최신 비-NULL 값이 비유한(NaN/inf)인가 — 날짜는 신선해도 값이 죽은 경우.
        `value IS NOT NULL` 만으로는 NaN 이 '신선'으로 위장하므로 값 자체를 검사."""
        try:
            with get_connection() as con:
                if keyword == "QQQ_PRICE":
                    row = con.execute(
                        "SELECT price FROM portfolio_etf "
                        "WHERE ticker='QQQ' AND price IS NOT NULL AND date <= ? "
                        "ORDER BY date DESC LIMIT 1",
                        (kst_today().isoformat(),),
                    ).fetchone()
                else:
                    row = con.execute(
                        "SELECT value FROM market_indicators "
                        "WHERE keyword=? AND value IS NOT NULL AND date <= ? "
                        "ORDER BY date DESC LIMIT 1",
                        (keyword, kst_today().isoformat()),
                    ).fetchone()
            return row is not None and finite_or_none(row[0]) is None
        except Exception:
            return False

    detail = {}
    price_freshness = {}
    stale_critical, stale_core = [], []
    for tier, bucket in (("critical", stale_critical), ("core", stale_core)):
        for kw, max_age in DQ[tier].items():
            observed = _latest_date(kw)
            age = _business_age(observed)
            if kw == "QQQ_PRICE":
                reference = completed.get("latest_completed_session_date")
                # 미래/누락 날짜의 기존 fail-closed를 유지한다. 오늘 날짜를 쓰던
                # 구 스냅샷은 0으로 호환하며, 주문의 미완료 가격 검사는 별도 유지한다.
                age = (None if age is None or not reference else
                       0 if str(observed)[:10] >= reference else
                       trading_sessions_after(observed, reference))
                price_freshness[kw] = {
                    "observation_date": observed,
                    "age_sessions": age,
                    "max_age_sessions": max_age,
                    "decision_generated_at": decision_at,
                    "latest_completed_session_date": reference,
                    "calendar": "XNYS_COMPLETED_SESSIONS",
                }
            detail[kw] = age
            if age is None or age > max_age:
                unit = "완료 거래세션" if kw == "QQQ_PRICE" else "일"
                bucket.append(f"{kw}({'없음' if age is None else f'{age}{unit}'})")
            elif _latest_nonfinite(kw):
                # 날짜는 신선하나 최신 값이 NaN/inf — 격발 무력화 위험(정체와 동급)
                bucket.append(f"{kw}(비유한 값)")

    # 값 정체(flatline) 감지 — 날짜는 신선하나 값이 N영업일 연속 동일.
    # (MOVE/USSLIND 클래스: 수집 성공처럼 보이나 죽은 값 → 격발 무력화)
    # v2026.06.25 — critical-tier(VIX/MOVE/VIX3M) 동결은 stale 값이 today 로 저장돼
    #  날짜게이트가 무력화되는 사각지대 → blocked 격상. core(SKEW/TLT/PC_EQUITY)는 degraded.
    fl_days = DQ.get("flatline_days", 4)
    _critical_kws = set(DQ.get("critical", {}).keys())
    flatlined = []
    for kw in DQ.get("flatline_watch", []):
        vals = _get_latest(kw, fl_days, business_days_only=True)
        if len(vals) >= fl_days and len(set(vals)) == 1:
            # 이미 날짜 stale 로 잡힌 키는 중복 제외
            if not any(s.startswith(f"{kw}(") for s in stale_critical + stale_core):
                _msg = f"{kw}(정체 {fl_days}일 — 값 {vals[0]:g} 고정)"
                flatlined.append(_msg)
                (stale_critical if kw in _critical_kws else stale_core).append(_msg)

    if stale_critical:
        level = "blocked"
        label = (f"🚫 가격 데이터 stale: {', '.join(stale_critical)} — "
                 f"아래 지시는 stale 데이터 기반. 집행 전 수동 확인 필수")
    elif len(stale_core) >= 2:
        level = "hold_new_buys"
        label = f"🟠 신규 매수 보류 권고 — stale/정체: {', '.join(stale_core)}"
    elif stale_core:
        level = "degraded"
        label = f"🟡 데이터 일부 지연/정체 — {stale_core[0]}"
    else:
        level = "ok"
        label = "🟢 핵심 데이터 최신"

    return {"level": level, "label": label,
            "stale_critical": stale_critical, "stale_core": stale_core,
            "flatlined": flatlined, "detail": detail,
            "price_freshness": price_freshness}


def _judge_layer0_icsa() -> dict:
    """기존 DB 입력 범위와 판정 의미를 보존한 순수 kernel 호출."""
    return judge_icsa(_get_weekly_history("ICSA", weeks=60))


def _judge_layer0_nfci() -> dict:
    """기존 DB 입력 범위와 판정 의미를 보존한 순수 kernel 호출."""
    return judge_nfci(_get_weekly_history("NFCI_LEVERAGE", weeks=12))


def _judge_layer0_vix_term() -> dict:
    """Layer 0 ③ VIX 텀스트럭처 (VIX3M / VIX) < 1.00."""
    from config import LAYER0_THRESHOLDS
    t = LAYER0_THRESHOLDS["vix_term"]
    hist = _get_market_history("VIX_TERM_RATIO", limit=20)
    if not hist:
        # fallback: VIX3M 과 VIX 시계열 각각 조회 후 비율 계산
        v3m_h = _get_market_history("VIX3M", limit=20)
        vix_h = _get_market_history("VIX",   limit=20)
        if not v3m_h or not vix_h:
            return {"value": None, "triggered": 0, "days_inv": 0,
                     "reason": "데이터 없음"}
        # 날짜 매칭
        vix_map = {d: v for d, v in vix_h}
        hist = [(d, v3m / vix_map[d]) for d, v3m in v3m_h if d in vix_map and vix_map[d] > 0]
        if not hist:
            return {"value": None, "triggered": 0, "days_inv": 0,
                     "reason": "매칭 실패"}
    return judge_vix_term(hist)


def _judge_layer0_indeed() -> dict:
    """기존 DB 입력 범위와 판정 의미를 보존한 순수 kernel 호출."""
    return judge_indeed(_get_weekly_history("INDEED_POSTINGS", weeks=60))


# v2026.06.16: Phase 18-④ ICSA 회복 신호 **폐기 확정**. backtest_icsa_recovery.py
# 검증 결과 오격발(2002/2022 테크 주도 약세장 시그니처 84% — handover §35.3,
# PHASE18 §18-④) + 노동발 위기(2009/2020)엔 무의미 → 룰화 기각. 정보성 표시도
# 혼동만 유발해 제거. 백테 도구(backtest_icsa_recovery.py)는 기각 근거로 보존.
# (구 _judge_icsa_recovery / layer0['recovery'] / config recovery_drop_pct 삭제)


def _judge_layer0_early_warning() -> dict:
    """Annex D Layer 0 종합 — 4지표 매트릭스 + 활성 여부."""
    from config import LAYER0_THRESHOLDS
    icsa   = _judge_layer0_icsa()
    nfci   = _judge_layer0_nfci()
    vix_t  = _judge_layer0_vix_term()
    indeed = _judge_layer0_indeed()
    score = (icsa["triggered"] + nfci["triggered"]
             + vix_t["triggered"] + indeed["triggered"])
    active = 1 if score >= LAYER0_THRESHOLDS["active_threshold"] else 0
    return {
        "icsa":     icsa,
        "nfci":     nfci,
        "vix_term": vix_t,
        "indeed":   indeed,
        "score":    score,
        "active":   active,
        "label":    ("🟡 활성" if active else "🟢 비활성")
                    + f" (격발 {score}/4)",
    }


def _judge_layer1_confirmation(sahm: float | None,
                                 hy: float | None,
                                 move: float | None,
                                 qqq_sma120_status: str | None) -> dict:
    """
    Annex D Layer 1 확정판정 — 4지표 매트릭스.
    ① Sahm ≥ 0.50 / ② HY ≥ 6.0% / ③ MOVE ≥ 130 / ④ QQQ 120 SMA 하향
    """
    from config import LAYER1_THRESHOLDS
    t = LAYER1_THRESHOLDS

    s1 = 1 if (sahm is not None and sahm >= t["sahm"]["trigger"]) else 0
    s2 = 1 if (hy   is not None and hy   >= t["hy"]["trigger"])   else 0
    s3 = 1 if (move is not None and move >= t["move"]["trigger"]) else 0
    # ④ QQQ 120 SMA: status 문자열이 "🚨" 또는 "붕괴" 포함 시 격발
    sma_st_norm = (qqq_sma120_status or "").strip()
    s4 = 1 if ("붕괴" in sma_st_norm or "🚨" in sma_st_norm or "위험" in sma_st_norm) else 0

    score = s1 + s2 + s3 + s4
    active = 1 if score >= t["active_threshold"] else 0
    return {
        "sahm":         {"value": sahm, "triggered": s1},
        "hy":           {"value": hy,   "triggered": s2},
        "move":         {"value": move, "triggered": s3},
        "qqq_sma120":   {"value": qqq_sma120_status, "triggered": s4},
        "score":  score,
        "active": active,
        "label":  ("🔴 활성" if active else "🟢 비활성") + f" (격발 {score}/4)",
    }


def _judge_annex_d_4tier(layer0_active: int, layer1_active: int,
                          layer1_score: int,
                          price_layer_breached: bool = False) -> dict:
    """
    Annex D 4단계 신호등 (Green/Amber/Orange/Red).

    🟢 Green:  L0 비활성 AND L1 확정 전(점수 0~1)
               단, L1 1점은 단일 확인 관찰 오버레이로 별도 표시
    🟡 Amber:  L0 활성 AND L1 점수 0 (조기경보 — 매수 감속만, 매도 X)
    🟠 Orange: L0 활성 AND L1 점수 1
    🔴 Red:    L1 점수 ≥ 2 OR Layer 2(가격) 깨짐 (전시)
    """
    single_confirmation_watch = bool(
        not price_layer_breached
        and not layer0_active
        and layer1_score == 1
    )
    if layer1_score >= 2 or price_layer_breached:
        tier = "Red"
        label = "🔴 Red (전시) — §2-D 교전 수칙 정상 격발"
    elif layer1_score == 1 and layer0_active:
        tier = "Orange"
        label = "🟠 Orange (경계) — 선발대 동결 / QLD 신규 매수 중단"
    elif layer0_active and layer1_score == 0:
        tier = "Amber"
        label = "🟡 Amber (조기경보) — 매수 50% 감속 / 컷로스 25/15 활성"
    else:
        tier = "Green"
        label = (
            "🟢 Green (평시) — "
            f"{LIVE_STRATEGY_POLICY['display_name_kr']} 생산 판단 정상 운용"
        )
    return {
        "tier": tier,
        "label": label,
        "layer0_active": layer0_active,
        "layer1_active": layer1_active,
        "layer1_score": layer1_score,
        "single_confirmation_watch": {
            "active": single_confirmation_watch,
            "code": "L1_SINGLE_CONFIRMATION_WATCH",
            "label": (
                "🟡 단일 확인 관찰 — Green 밴드 유지"
                if single_confirmation_watch else "비활성"
            ),
            "reason": (
                "Layer 0은 비활성이지만 Layer 1 확정 신호 1개가 감지됐습니다. "
                "상태 밴드·적립·주문은 Green을 유지하고 추가 확인만 요구합니다."
                if single_confirmation_watch else None
            ),
            "changes_market_state": False,
            "forces_trade": False,
        },
    }


def _save_early_warning_to_db(date_str: str, l0: dict,
                                 vix_now: float | None,
                                 vix3m_now: float | None) -> None:
    """early_warning_log 일별 저장 (Phase 12-①)."""
    from database import save_early_warning
    row = {
        "icsa_4w_ma":     l0["icsa"].get("value"),
        "icsa_52w_low":   l0["icsa"].get("w52_low"),
        "icsa_pct_above": l0["icsa"].get("pct_above"),
        "icsa_triggered": l0["icsa"].get("triggered", 0),
        "nfci_leverage":  l0["nfci"].get("value"),
        "nfci_weeks_above": l0["nfci"].get("weeks_above", 0),
        "nfci_triggered": l0["nfci"].get("triggered", 0),
        "vix3m":          vix3m_now,
        "vix":            vix_now,
        "vix_term_ratio": l0["vix_term"].get("value"),
        "vix_term_days_inv": l0["vix_term"].get("days_inv", 0),
        "vix_term_triggered": l0["vix_term"].get("triggered", 0),
        "indeed_index":   l0["indeed"].get("value"),
        "indeed_yoy_pct": l0["indeed"].get("yoy_pct"),
        "indeed_triggered": l0["indeed"].get("triggered", 0),
        "layer0_score":   l0["score"],
        "layer0_active":  l0["active"],
    }
    save_early_warning(date_str, row)


# ══════════════════════════════════════════════════════════════════════
# v2026.05.27 Phase 13 — Crisis Type Classifier + §4-2/§4-3 + 골든 시그널
# ══════════════════════════════════════════════════════════════════════

def _calc_mdd_52w(ticker: str) -> float | None:
    """portfolio_etf 시계열에서 52주 고가 대비 MDD.

    v2026.06.13 수정: portfolio_etf 에 없는 티커(IWM 등 — Yahoo 시장지표로만
    수집)는 market_indicators 시계열 폴백. 기존엔 IWM 이 항상 None →
    Crisis Type 1 (SPY AND IWM < -10%) 조건이 구조적으로 불성립해
    위기 시 전부 Type 3 Mixed 로 빠지던 버그 (화면 "IWM MDD —" 로 적발).
    """
    from database import get_connection as _gc
    con = _gc()
    try:
        rows = con.execute("""
            SELECT price FROM portfolio_etf
            WHERE ticker=? AND date >= date('now', '-365 days')
            AND date <= ?
            AND price IS NOT NULL
            ORDER BY date ASC
        """, (ticker, kst_today().isoformat())).fetchall()
        if len(rows) < 2:
            # 폴백: market_indicators (keyword = 티커, 주말 복제 행 제외)
            rows = con.execute("""
                SELECT value FROM market_indicators
                WHERE keyword=? AND value IS NOT NULL
                  AND strftime('%w', date) NOT IN ('0','6')
                  AND date >= date('now', '-365 days')
                  AND date <= ?
                ORDER BY date ASC
            """, (ticker, kst_today().isoformat())).fetchall()
    except Exception:
        return None
    finally:
        con.close()
    # v2026.06.16: nan 제외 (r==r) — yfinance nan 가격 행이 mdd 를 nan 으로
    # 오염시켜 격발 판정이 조용히 틀어지는 것 방지
    prices = [r[0] for r in rows if r[0] and r[0] == r[0]]
    if len(prices) < 2:
        return None
    peak = max(prices)
    if peak <= 0:
        return None
    return round((prices[-1] - peak) / peak, 4)


def _count_settled_days(keyword: str, condition_fn, max_days: int = 10) -> int:
    """
    최근 max_days 영업일 시계열 가져와서 condition_fn(value)==True 인
    *연속* 일수 반환 (최신부터 거꾸로). market_indicators 시계열 사용.

    v2026.06.12: 주말 행 제외 — collect_all 이 토·일에도 금요일 값을 복제
    저장하므로, 행 개수로 세면 금요일 전환이 월요일 아침에 "3일 안착"으로
    오판된다 (실거래일 1일). strftime('%w') 0=일 / 6=토.
    """
    from database import get_connection as _gc
    con = _gc()
    try:
        rows = con.execute("""
            SELECT date, value FROM market_indicators
            WHERE keyword=? AND value IS NOT NULL
              AND date <= ?
              AND strftime('%w', date) NOT IN ('0','6')
            ORDER BY date DESC LIMIT ?
        """, (keyword, kst_today().isoformat(), max_days)).fetchall()
    except Exception:
        return 0
    finally:
        con.close()
    consec = 0
    for _, v in rows:
        if condition_fn(v):
            consec += 1
        else:
            break
    return consec


def _judge_skew_divergence(skew: float | None, vix: float | None) -> dict:
    """
    §4-2 SKEW Divergence Auto-Action (v2026.05.27).
    SKEW ≥ 140 AND VIX < 20 (3일 안착) → 격발
    """
    from config import SKEW_DIVERGENCE as T
    if skew is None or vix is None:
        return {"active": 0, "label": "데이터 부족", "skew": skew, "vix": vix}

    skew_settled = _count_settled_days(
        "SKEW", lambda v: v >= T["skew_trigger"], max_days=10,
    )
    vix_settled = _count_settled_days(
        "VIX", lambda v: v < T["vix_max"], max_days=10,
    )
    active = (skew_settled >= T["settle_days"]
              and vix_settled >= T["settle_days"])

    return {
        "active":       1 if active else 0,
        "skew":         skew,
        "vix":          vix,
        "skew_settled": skew_settled,
        "vix_settled":  vix_settled,
        "label": (
            f"🟡 §4-2 발동 — SKEW {skew:.0f} 안착 {skew_settled}d / "
            f"VIX {vix:.1f} 안착 {vix_settled}d" if active else
            f"🟢 §4-2 미발동 — SKEW {skew:.0f}/VIX {vix:.1f}"
        ),
        "action": [
            "QLD 신규 매수 중단", "QLD 컷로스 임계 60d → 20d 타이트닝",
            "신규 적립 50% SGOV 파킹",
        ] if active else [],
    }


def _judge_vix_move_joint(vix: float | None, move: float | None) -> dict:
    """
    §4-3 VIX + MOVE Joint Defense Trigger (v2026.05.27).
    발동: VIX > 30 AND MOVE > 115 (3일 안착) → QLD 50% 축소 + 적립금 60일 SGOV 파킹

    v2026.06.12 보강: **발동 후 상태 유지** (hysteresis 'VIX_MOVE_JOINT').
    이전엔 무상태라 VIX가 30 아래로 내려가는 즉시 미발동 복귀 → "60일 파킹"
    이 동작하지 않았다. 해제는 방법론 §4-3 의 두 경로만:
      ① 조기 해제: VIX < 25 AND MOVE < 110 동시 충족
      ② 60일 자동 만료 (격발일부터 달력일 기준 — 단, 발동 조건이 여전히
         3일 안착 상태면 즉시 재격발이므로 유지로 처리)
    상태 전이는 run_regime(save=True) 의 save_hysteresis 로만 영속된다
    (Phase 14-⑤ 읽기/쓰기 분리 유지 — save=False 경로는 DB 쓰기 없음).
    """
    from config import VIX_MOVE_JOINT as T
    if vix is None or move is None:
        return {"active": 0, "label": "데이터 부족", "vix": vix, "move": move}

    vix_settled = _count_settled_days(
        "VIX", lambda v: v > T["vix_trigger"], max_days=10,
    )
    move_settled = _count_settled_days(
        "MOVE", lambda v: v > T["move_trigger"], max_days=10,
    )
    entry = (vix_settled >= T["settle_days"]
             and move_settled >= T["settle_days"])

    # ── 발동 중 상태 + 경과일 ──
    prev_active = _get_hysteresis("VIX_MOVE_JOINT") == "ACTIVE"
    triggered_at = _get_hysteresis_triggered_at("VIX_MOVE_JOINT") if prev_active else None
    days_active = None
    if triggered_at:
        try:
            days_active = (date.today() - date.fromisoformat(triggered_at)).days
        except Exception:
            days_active = None

    release_reason = None
    if prev_active:
        early = (vix < T["vix_early_release"] and move < T["move_early_release"])
        expired = (days_active is not None
                   and days_active >= T["auto_release_days"])
        if early:
            active = False
            release_reason = (f"조기 해제 — VIX {vix:.1f}<{T['vix_early_release']} "
                              f"AND MOVE {move:.0f}<{T['move_early_release']}")
        elif expired and not entry:
            active = False
            release_reason = f"60일 자동 만료 (경과 {days_active}일)"
        else:
            active = True   # 유지 (만료 시점에 발동 조건 지속이면 재무장 = 유지)
    else:
        active = entry

    if active and prev_active:
        d_txt = f"D+{days_active}/{T['auto_release_days']}" if days_active is not None else "경과일 불명"
        label = (f"🔴 §4-3 유지 중 ({d_txt}) — VIX {vix:.1f}/MOVE {move:.0f} "
                 f"/ 해제: VIX<{T['vix_early_release']}+MOVE<{T['move_early_release']} "
                 f"또는 60일 만료")
    elif active:
        label = (f"🔴 §4-3 발동 — VIX {vix:.1f} 안착 {vix_settled}d + "
                 f"MOVE {move:.0f} 안착 {move_settled}d / QLD 50% 축소")
    elif release_reason:
        label = f"🟢 §4-3 해제 — {release_reason} / §2-E 컷로스 상한 재평가"
    else:
        label = f"🟢 §4-3 미발동 — VIX {vix:.1f}/MOVE {move:.0f}"

    return {
        "active":         1 if active else 0,
        # 신규 전환일에만 QLD 절반 축소 지시를 생성한다. ACTIVE 유지일에
        # 반복 매도하면 50%가 매 수집마다 재적용되는 치명적 누적 오류가 된다.
        "just_triggered": bool(active and not prev_active),
        "vix":            vix,
        "move":           move,
        "vix_settled":    vix_settled,
        "move_settled":   move_settled,
        "qld_reduce":     T["qld_reduce_pct"],
        "days_active":    days_active,
        "release_reason": release_reason,
        "label":          label,
        "action": [
            f"QLD 50% 즉시 축소 → SGOV 통합 풀",
            "적립금 60일 SGOV 파킹",
            "조기 해제: VIX<25 AND MOVE<110",
        ] if active else (
            ["§2-E 컷로스 상한 즉시 재평가 (§4-3 해제 직후)"] if release_reason else []
        ),
    }


def _compute_accumulation_split(holdings: dict) -> dict:
    """
    §2-A Step 1 (v2026.05.27 — 70/30 분산).
    portfolio_etf 1M 수익률 기준 1위 70% + 2위 30% 배분.

    1위 Max 도달 시 2위 70% + 3위 30% 순환.
    1위/2위 동률 시 비중 미달 자산 우선.
    """
    from config import ACCUMULATION_SPLIT, PORTFOLIO_TICKERS
    from database import get_connection as _gc

    # v2026.05.27 보강: 코어 자산만 후보 (weight>0)
    # QQQ/QQQM/SPY/RSP 등 모니터링 자산 제외 → QLD/RSSB/EDV/CTA/KMLM/RSSY/GDE/AVUV
    core_tickers = [p["ticker"] for p in PORTFOLIO_TICKERS
                     if p.get("weight", 0) > 0]
    target_map = {p["ticker"]: p["weight"] * 100 for p in PORTFOLIO_TICKERS
                   if p.get("weight", 0) > 0}
    max_map = {p["ticker"]: p.get("max", 0.40) * 100 for p in PORTFOLIO_TICKERS
                if p.get("weight", 0) > 0}
    base_tickers = core_tickers   # 하위 호환

    # 1M 수익률 시계열
    con = _gc()
    try:
        rows = con.execute("""
            SELECT ticker, ret_1m FROM portfolio_etf
            WHERE date=(SELECT MAX(date) FROM portfolio_etf WHERE date <= ?)
            AND ticker IN ({})
            AND ret_1m IS NOT NULL
        """.format(",".join(["?"] * len(base_tickers))),
            (kst_today().isoformat(), *base_tickers)).fetchall()
    except Exception:
        rows = []
    finally:
        con.close()

    if not rows:
        return {"available": False, "reason": "ret_1m 데이터 없음"}

    # 정렬: 1M 수익률 내림차순
    sorted_rows = sorted(rows, key=lambda r: -(r[1] or -999))
    # Max 도달 자산 제외 (현 비중 >= Max)
    candidates = [
        (t, ret) for t, ret in sorted_rows
        if holdings.get(t, 0) < max_map.get(t, 100)
    ]
    if len(candidates) < 1:
        return {"available": False, "reason": "모든 자산 Max 도달"}

    rank1 = candidates[0]
    rank2 = candidates[1] if len(candidates) >= 2 else None

    return {
        "available":   True,
        "rank1":       {"ticker": rank1[0], "ret_1m": rank1[1],
                         "pct": ACCUMULATION_SPLIT["rank1_pct"]},
        "rank2":       {"ticker": rank2[0] if rank2 else None,
                         "ret_1m": rank2[1] if rank2 else None,
                         "pct": ACCUMULATION_SPLIT["rank2_pct"] if rank2 else 0},
        "label": (
            f"💰 적립 분산 (70/30) — 1위 {rank1[0]} ({rank1[1]:+.2f}%) 70% / "
            f"2위 {rank2[0]} ({rank2[1]:+.2f}%) 30%" if rank2 else
            f"💰 적립 — 1위 {rank1[0]} ({rank1[1]:+.2f}%) 100% (2위 없음)"
        ),
    }


def _get_price_series(ticker: str, days: int = 90) -> dict[str, float]:
    """portfolio_etf 일별 종가 {date: price} — 주말 행 제외 (Phase 19-④)."""
    try:
        with get_connection() as con:
            rows = con.execute("""
                SELECT date, price FROM portfolio_etf
                WHERE ticker=? AND price IS NOT NULL
                  AND strftime('%w', date) NOT IN ('0','6')
                  AND date >= date('now', ?)
                  AND date <= ?
                ORDER BY date ASC
            """, (ticker, f"-{days + 40} days", kst_today().isoformat())).fetchall()
        return {d: float(p) for d, p in rows}
    except Exception:
        return {}


def _get_official_bubble(fallback: dict) -> dict:
    """§2-E Layer 1 — 매월 1일 '정식' 거품 판정 (v2026.06.13 정합).

    매매 격발(QLD 상한·SELL)은 정식 값 사용 (옵션 D 의도). 정식 시계열이
    없으면 일별 판정(fallback)으로 폴백 — 기존 동작과 동일해 회귀 없음.
    일별 값은 run_regime result["bubble_daily"] 로 별도 노출 (패널 표시용).
    """
    try:
        from database import get_monthly_bubble_z
        official = get_monthly_bubble_z(months_back=1)
    except Exception:
        official = []
    if not official:
        out = dict(fallback)
        out["source"] = "daily_fallback (정식 시계열 없음)"
        return out
    o = official[-1]
    tier = o.get("tier") or "—"
    emoji = {"정상": "🟢", "주의": "🟡", "위험": "🟠", "거품정점": "🔴"}.get(tier, "⚪")
    qld_max = o.get("qld_max") if o.get("qld_max") is not None else 0.40
    z = o.get("bubble_z")
    return {
        "stage":      "official",
        "source":     f"정식 {o.get('date')}",
        "composite":  z,
        "tier":       tier,
        "tier_emoji": emoji,
        "qld_max":    qld_max,
        "components": [],
        "n_used":     None,
        "label": (f"{emoji} 거품 정식({o.get('date')}): {tier} "
                  f"(Z={z:+.3f}) → QLD {qld_max*100:.0f}%"
                  if z is not None else f"{emoji} 거품 정식: {tier}"),
        "reason": "매월 1일 정식 갱신값 — 매매 격발 기준 (일별은 정보성)",
    }


def _compute_smart_split_preview(holdings: dict) -> dict:
    """Phase 19-④ — 스마트 적립 미리보기 (Phase 16 §33 A+B, **정보성**).

    현행 _compute_accumulation_split(70/30 모멘텀)은 무변경.
    A 변동성 역가중: 비율 = (1/vol₁):(1/vol₂) 정규화
    B 상관 페널티: 2위 = argmax( ret_1m − λ × max(0, corr(1위, 후보)) )
    데이터 < min_days(60거래일) 면 미표시. 룰 전환은 252일 후 사령관 결정.
    """
    from config import SMART_ACCUMULATION as SA, PORTFOLIO_TICKERS
    from database import get_connection as _gc

    base = _compute_accumulation_split(holdings)
    if not base.get("available"):
        return {"available": False, "reason": base.get("reason", "후보 없음")}
    rank1 = base["rank1"]["ticker"]

    # 후보 + ret_1m (base 와 동일 기준 재조회)
    core = [p["ticker"] for p in PORTFOLIO_TICKERS if p.get("weight", 0) > 0]
    max_map = {p["ticker"]: p.get("max", 0.40) * 100 for p in PORTFOLIO_TICKERS
               if p.get("weight", 0) > 0}
    con = _gc()
    try:
        rows = con.execute("""
            SELECT ticker, ret_1m FROM portfolio_etf
            WHERE date=(SELECT MAX(date) FROM portfolio_etf WHERE date <= ?)
            AND ticker IN ({}) AND ret_1m IS NOT NULL
        """.format(",".join(["?"] * len(core))),
            (kst_today().isoformat(), *core)).fetchall()
    except Exception:
        rows = []
    finally:
        con.close()
    ret_map = {t: r for t, r in rows
               if holdings.get(t, 0) < max_map.get(t, 100)}
    if rank1 not in ret_map or len(ret_map) < 2:
        return {"available": False, "reason": "후보 부족"}

    # 가격 시계열 → 일별 수익률 (날짜 정렬 — 자산 간 상관용)
    series = {t: _get_price_series(t) for t in ret_map}

    def _rets_on(dates: list[str], s: dict) -> list[float]:
        out = []
        for i in range(1, len(dates)):
            p0, p1 = s.get(dates[i - 1]), s.get(dates[i])
            out.append((p1 / p0 - 1) if (p0 and p1) else 0.0)
        return out

    def _vol(t: str) -> float | None:
        ds = sorted(series[t].keys())[-(SA["vol_window"] + 1):]
        if len(ds) < SA["min_days"]:
            return None
        rets = _rets_on(ds, series[t])
        n = len(rets)
        mu = sum(rets) / n
        var = sum((r - mu) ** 2 for r in rets) / n
        return (var ** 0.5) * (252 ** 0.5)

    def _corr_with_rank1(t: str) -> float | None:
        common = sorted(set(series[rank1]) & set(series[t]))[-(SA["corr_window"] + 1):]
        if len(common) < SA["min_days"]:
            return None
        a = _rets_on(common, series[rank1])
        b = _rets_on(common, series[t])
        n = len(a)
        ma, mb = sum(a) / n, sum(b) / n
        cov = sum((x - ma) * (y - mb) for x, y in zip(a, b)) / n
        sa_ = (sum((x - ma) ** 2 for x in a) / n) ** 0.5
        sb_ = (sum((y - mb) ** 2 for y in b) / n) ** 0.5
        return cov / (sa_ * sb_) if sa_ and sb_ else None

    vol1 = _vol(rank1)
    if vol1 is None:
        n_have = len(series.get(rank1, {}))
        return {"available": False,
                "reason": f"가격 이력 부족 ({n_have}/{SA['min_days']}일)"}

    # B — 상관 페널티로 2위 선정
    cand2 = []
    for t, ret in ret_map.items():
        if t == rank1:
            continue
        corr = _corr_with_rank1(t)
        v = _vol(t)
        if corr is None or v is None:
            continue
        adjusted = ret - SA["lambda_corr"] * max(0.0, corr)
        cand2.append((t, ret, corr, v, adjusted))
    if not cand2:
        return {"available": False, "reason": "2위 후보 데이터 부족"}
    cand2.sort(key=lambda x: -x[4])
    t2, ret2, corr2, vol2, _adj = cand2[0]

    # A — 변동성 역가중
    w1 = (1 / vol1) / ((1 / vol1) + (1 / vol2))
    w2 = 1 - w1

    base_r2 = (base.get("rank2") or {}).get("ticker")
    differs = (t2 != base_r2) or abs(w1 - 0.70) > 0.05
    note_parts = []
    if t2 != base_r2 and base_r2:
        note_parts.append(f"2위 상이 ({base_r2}→{t2}, corr {corr2:+.2f} 페널티)")
    if abs(w1 - 0.70) > 0.05:
        note_parts.append(f"비율 {w1*100:.0f}/{w2*100:.0f} (변동성 역가중)")
    return {
        "available": True,
        "rank1": {"ticker": rank1, "pct": round(w1, 2), "vol": round(vol1, 3)},
        "rank2": {"ticker": t2, "pct": round(w2, 2), "vol": round(vol2, 3),
                   "corr_with_rank1": round(corr2, 2)},
        "differs_from_current": differs,
        "note": " · ".join(note_parts) if note_parts else "현행 70/30과 유사",
    }


def _judge_panic_release(vix: float | None,
                           qqq_mdd: float | None) -> dict:
    """
    패닉 해소 격발 — Bullish Re-entry (§1 2순위, v2026.05.27).
    VIX < 26 (3일 안착) + (MDD < -10% 시 즉시격발 / 아니면 3일 대기)

    v2026.06.10 보강: **선행 패닉 전제** — 직전에 패닉(최근 VIX 스파이크 ≥26
    또는 현재 MDD ≤ -10%)이 있었을 때만 "해소"가 의미. 평시(저VIX 지속)
    오격발 방지. 선행 패닉 없으면 미격발.
    """
    from config import PANIC_RELEASE as T
    if vix is None:
        return {"triggered": 0, "label": "데이터 부족"}

    # ── 선행 패닉 전제: 최근 lookback 영업일 내 VIX 스파이크 OR 현재 깊은 MDD ──
    # 스파이크 '존재' 확인은 시계열 최댓값 사용 (연속성 무관).
    # business_days_only: 주말 행 제외 → prior_lookback 이 영업일 수로 동작.
    _vix_hist = _get_latest("VIX", T["prior_lookback"], business_days_only=True)
    had_vix_spike = bool(_vix_hist) and max(_vix_hist) >= T["prior_vix_spike"]
    had_mdd = qqq_mdd is not None and qqq_mdd <= T["prior_mdd"]
    prior_panic = had_vix_spike or had_mdd

    vix_settled = _count_settled_days(
        "VIX", lambda v: v < T["vix_threshold"], max_days=10,
    )
    fast_track = (qqq_mdd is not None and qqq_mdd < T["fast_track_mdd"]
                  and vix < T["vix_threshold"])
    normal = vix_settled >= T["settle_days"]
    # 선행 패닉이 없으면 격발하지 않음 (핵심 수정)
    triggered = prior_panic and (fast_track or normal)

    if not prior_panic:
        label = (f"⚪ 패닉 없음 — 평시 (VIX {vix:.1f}, 최근 스파이크 없음) "
                 f"→ 해소 격발 대상 아님")
    elif triggered:
        label = (f"🟢 패닉 해소 격발 — VIX {vix:.1f} (안착 {vix_settled}d) "
                 + ("즉시격발 (MDD<-10%)" if fast_track else "3일 안착 통과"))
    else:
        label = (f"🟡 패닉 해소 대기 — 선행 패닉 O / VIX {vix:.1f} "
                 f"안착 {vix_settled}d/{T['settle_days']}d")

    return {
        "triggered":   1 if triggered else 0,
        "vix":         vix,
        "vix_settled": vix_settled,
        "qqq_mdd":     qqq_mdd,
        "fast_track":  fast_track,
        "prior_panic": prior_panic,
        "label":       label,
    }


def _judge_golden_signal(vix: float | None,
                           qqq_mdd: float | None,
                           scenario_type: str | None,
                           boundary_alert: bool = False) -> dict:
    """
    위기 알파 골든 시그널 (§2-D, v2026.05.27).
    VIX<26 AND MDD<-10% AND scenario_type in (Type 1, Type 2)
    → SGOV 풀 50% QLD 즉시 투하 (본대 가속).

    Phase 20-⓪ (v2026.06.13 사령관 확정): Crisis Type **경계 불안정**
    (임계 ±1.5%p) 이면 격발 보류 — 분류가 값 하나로 점프할 수 있는 구간에서
    본대 가속 금지 (Type 3 준용). 선발대(MDD 격발 사다리)는 영향 없음.
    """
    from config import GOLDEN_SIGNAL as T
    if vix is None or qqq_mdd is None:
        return {"triggered": 0, "label": "데이터 부족"}

    cond_vix = vix < T["vix_max"]
    cond_mdd = qqq_mdd < T["mdd_max"]
    cond_type = scenario_type in T["allowed_types"]
    triggered = cond_vix and cond_mdd and cond_type

    if triggered and boundary_alert:
        return {
            "triggered":     0,
            "vix":           vix,
            "qqq_mdd":       qqq_mdd,
            "scenario_type": scenario_type,
            "blocked_by_boundary": True,
            "label": (f"🟠 골든 시그널 보류 (20-⓪) — Crisis Type 경계 불안정 "
                      f"(임계 ±1.5%p) → 본대 가속 금지, Type 3 준용. "
                      f"선발대만 허용 (VIX {vix:.1f}/MDD {qqq_mdd*100:+.1f}%/{scenario_type})"),
        }

    return {
        "triggered":     1 if triggered else 0,
        "vix":           vix,
        "qqq_mdd":       qqq_mdd,
        "scenario_type": scenario_type,
        "qld_inject":    T["qld_inject_pct"],
        "label": (
            f"⚡ 골든 시그널 격발 — SGOV 풀 50% QLD 즉시 투하 "
            f"(VIX {vix:.1f}/MDD {qqq_mdd*100:+.1f}%/{scenario_type})"
            if triggered else
            f"🟡 골든 시그널 미격발 — VIX<26:{cond_vix} / MDD<-10%:{cond_mdd} / Type1·2:{cond_type}"
        ),
    }


def _systemic_stress(crisis_type: str | None, stlfsi4: float | None) -> dict:
    """Phase 22-A-① (정보성 — 룰 미연결). STLFSI4(금융스트레스 표준화 지수)로
    가격 기반 Crisis Type 1 을 '시스템 리스크' 측면에서 확증/반증한다.
    분류(type)·행동·regime_log 무변경 — 보조 표시 필드일 뿐.

    state: confirmed/partial/unconfirmed/lead_warning/elevated/calm/unknown
    """
    from config import SYSTEMIC_STRESS_THRESHOLDS as S
    if stlfsi4 is None:
        return {"value": None, "state": "unknown",
                "label": "시스템 스트레스: STLFSI4 미수집"}
    hi, lo = S["confirm"], S["low"]
    v = f"STLFSI4 {stlfsi4:+.2f}"
    if crisis_type == "Type1_Systemic":
        if stlfsi4 >= hi:
            return {"value": stlfsi4, "state": "confirmed",
                    "label": f"✅ 금융스트레스 확증 — 진성 시스템 위기 ({v} ≥ +{hi})"}
        if stlfsi4 >= lo:
            return {"value": stlfsi4, "state": "partial",
                    "label": f"🟡 부분 확증 — 금융스트레스 상승 중 ({v})"}
        return {"value": stlfsi4, "state": "unconfirmed",
                "label": (f"⚠️ 확증 부재 — 가격은 시스템급이나 금융스트레스 낮음 "
                          f"(밸류 조정 의심, {v} < +{lo})")}
    if crisis_type is None:
        if stlfsi4 >= hi:
            return {"value": stlfsi4, "state": "lead_warning",
                    "label": (f"🟡 선행 경보 — 가격 평온하나 금융스트레스 상승 "
                              f"({v} ≥ +{hi}, Layer 0 보조 후보)")}
        return {"value": stlfsi4, "state": "calm",
                "label": f"🟢 시스템 평온 ({v})"}
    # Type 2 / Type 3 (가격 격발이나 Systemic 아님)
    if stlfsi4 >= hi:
        return {"value": stlfsi4, "state": "elevated",
                "label": f"🟡 시스템 스트레스 동반 — 확대 경계 ({v})"}
    return {"value": stlfsi4, "state": "calm",
            "label": f"🟢 시스템 평온 ({v})"}


def _classify_crisis_type(qqq_mdd: float | None) -> dict:
    """
    Crisis Type Classifier (§2-D v2026.05.27).
    Type 1 (Systemic) / Type 2 (TechSolo) / Type 3 (Mixed).

    QQQ MDD > -10% 이면 미격발 (None).
    """
    from config import CRISIS_TYPE_THRESHOLDS as T
    if qqq_mdd is None or qqq_mdd > T["qqq_mdd_trigger"]:
        # v2026.06.12: 미격발이어도 SPY/IWM MDD 는 계산해 표시
        # (None 을 대시보드가 +0.0% 로 보여주던 오표기 수정 — 정보성)
        return {"type": None, "label": "🟢 격발 미진입 (QQQ MDD > -10%)",
                 "qqq_mdd": qqq_mdd,
                 "spy_mdd": _calc_mdd_52w("SPY"),
                 "iwm_mdd": _calc_mdd_52w("IWM"),
                 "qqq_spy_30d": None,
                 "systemic_stress": _systemic_stress(None, _get("STLFSI4"))}

    spy_mdd = _calc_mdd_52w("SPY")
    iwm_mdd = _calc_mdd_52w("IWM")
    qqq_spy_30d_pct = _get("QQQ_SPY_30D_CHANGE")
    qqq_spy_30d = qqq_spy_30d_pct / 100 if qqq_spy_30d_pct is not None else None

    # Type 1: Systemic (광범위 위기)
    if (spy_mdd is not None and iwm_mdd is not None
        and spy_mdd < T["type1_spy_mdd"]
        and iwm_mdd < T["type1_iwm_mdd"]):
        ttype = "Type1_Systemic"
        label = "🔴 Type 1 (Systemic) — 광범위 위기 / 정상 격발"

    # Type 2: TechSolo (빅테크 단독)
    elif (qqq_mdd < T["type2_qqq_mdd"]
          and spy_mdd is not None and spy_mdd > T["type2_spy_mdd_max"]
          and qqq_spy_30d is not None and qqq_spy_30d < T["type2_qqq_spy_30d"]):
        ttype = "Type2_TechSolo"
        label = "🟠 Type 2 (TechSolo) — 빅테크 단독 / GLD·TLT 우선 매도 + QQQ 가속"

    # Type 3: Mixed (모호 — 가장 위험)
    else:
        ttype = "Type3_Mixed"
        label = "⚠️ Type 3 (Mixed) — 모호 / 매수 보류 + SGOV 100%"

    # ── Phase 19-⑤b/20-⓪ — 경계 불안정 검출 ──
    # 임계 ±margin 이내면 값 하나로 Type 이 점프할 수 있음.
    # 20-⓪ (v2026.06.13 사령관 확정): 불안정 시 **본대 가속 금지** —
    # 골든 시그널 차단 (Type 3 준용). 분류 자체는 하드 룰 유지.
    _margin = T.get("boundary_margin", 0.015)
    _near = []
    if spy_mdd is not None and abs(spy_mdd - T["type1_spy_mdd"]) <= _margin:
        _near.append(f"SPY MDD {spy_mdd*100:+.1f}% (Type1 경계 "
                     f"{abs(spy_mdd - T['type1_spy_mdd'])*100:.1f}%p)")
    if iwm_mdd is not None and abs(iwm_mdd - T["type1_iwm_mdd"]) <= _margin:
        _near.append(f"IWM MDD {iwm_mdd*100:+.1f}% (Type1 경계)")
    if abs(qqq_mdd - T["type2_qqq_mdd"]) <= _margin:
        _near.append(f"QQQ MDD {qqq_mdd*100:+.1f}% (Type2 경계)")
    if (qqq_spy_30d is not None
            and abs(qqq_spy_30d - T["type2_qqq_spy_30d"]) <= _margin):
        _near.append(f"QQQ/SPY 30d {qqq_spy_30d*100:+.1f}% (Type2 경계)")

    return {
        "type": ttype, "label": label,
        "qqq_mdd": qqq_mdd, "spy_mdd": spy_mdd, "iwm_mdd": iwm_mdd,
        "qqq_spy_30d": qqq_spy_30d,
        "boundary_alert": bool(_near),
        "boundary_detail": _near,
        "systemic_stress": _systemic_stress(ttype, _get("STLFSI4")),
    }


# ──────────────────────────────────────────────────────────────────────
# N3: action_affecting judge fail-closed 기본값 (판정 실패 시 위험회피=미발동).
# 모든 gated 플래그를 inactive 로 둬 _build_action_items 가 BUY/SELL·직접 키 접근을
# 전부 건너뛰게 한다(KeyError 차단). 실제 BUY/SELL 제거·권위 저장 거부는 run_regime 후단.
# ──────────────────────────────────────────────────────────────────────
def _fc_hourglass() -> dict:
    return {"active": False, "release": False, "emergency_release": False,
            "reason": "판정 실패 — 미발동(fail-closed)", "label": "⚠️ 모래시계 판정 실패"}


def _fc_whipsaw() -> dict:
    return {"active": False, "just_released": False,
            "reason": "판정 실패 — 미발동(fail-closed)", "label": "⚠️ 휩소 필터 판정 실패"}


def _fc_move_band() -> dict:
    return {"band": "stable", "active": False, "release": False,
            "reason": "판정 실패 — 미발동(fail-closed)", "label": "⚠️ MOVE 밴드 판정 실패"}


def _fc_inflation_special() -> dict:
    return {"stage": "off", "reason": "판정 실패 — 미발동(fail-closed)",
            "label": "⚠️ 인플레 특수 판정 실패"}


def _fc_factor_rotation() -> dict:
    try:
        cur = (get_current_factor_position() or {}).get("position") or "AVUV"
    except Exception:
        cur = "AVUV"
    return {"switch_needed": False, "gray_zone": False, "war_block": False,
            "override": False, "current_position": cur, "target_position": cur,
            "reason": "판정 실패 — 현상 유지(fail-closed)",
            "label": f"⚠️ 팩터 순환 판정 실패 — {cur} 유지"}


def _fc_bubble() -> dict:
    return {"stage": "error", "composite": None, "tier": "오류", "tier_emoji": "⚪",
            "qld_max": 0.40, "components": [], "n_used": 0,
            "label": "⚪ 거품 판정 실패 — QLD 40% 안전 폴백",
            "reason": "판정 실패(fail-closed)"}


# ──────────────────────────────────────────────
# 레짐 판정 메인
# ──────────────────────────────────────────────

def run_regime(
    save: bool = True,
    *,
    allow_network_fallback: bool | None = None,
) -> dict:
    """
    전체 레짐 판정을 실행하고 결과 딕셔너리를 반환.

    Args:
        save : True(기본) 면 판정 결과를 DB에 저장(regime_log/hysteresis/
               early_warning/scenario_log/factor_position/ammo_snapshot).
               False 면 **DB 쓰기 없이 판정만** 수행 (AI 컨텍스트·조회용).
               조회성 호출은 evaluate_regime() (= run_regime(save=False)) 권장.
        allow_network_fallback : None이면 save와 동일. 따라서 권위 수집 저장 경로만
               QQQ MDD yfinance 폴백을 허용하고 조회 경로는 DB-only로 동작한다.
        ※ save=True 경로는 v2026.05.27 동작과 완전히 동일하다 (회귀 방지).

    Returns:
        {
            "date", "priority", "label", "active_rule",
            "qqq_mdd", "vix", "macro_light",
            "vix_weather", "gear_state",
            "semi_signals", "cutloss", "reverse_vix",
            "extreme_fear", "mdd_alert",
            "action_items", "hysteresis", ...
        }
    """
    today = kst_today().isoformat()
    if allow_network_fallback is None:
        allow_network_fallback = save

    # ── Phase 19-①: 데이터 신뢰도 게이트 (룰 입력 신선도 — 표시용) ──
    data_quality = _assess_data_quality()

    # ── 지표 수집 ──────────────────────────────
    vix        = _get("VIX")
    vix_ma5    = _get("VIX_MA5")
    move       = _get("MOVE")
    hy         = _get("HY_SPREAD")
    ig         = _get("IG_SPREAD")
    sahm       = _get("SAHM_RULE")
    real_rate  = _get("REAL_RATE")
    t10y2y     = _get("T10Y2Y")
    tnx        = _get("TNX")
    skew       = _get("SKEW")
    pc_equity  = _get("PC_EQUITY")
    fear_greed = _get("GRID")
    usdkrw_z   = _get("USDKRW_ZSCORE")
    qqq_mdd    = _calc_qqq_mdd(
        allow_network_fallback=allow_network_fallback)

    sma_info   = _get_qqq_sma()
    sma20_st   = sma_info.get("status", "데이터 없음")
    sma20_days = sma_info.get("consec_days", 0)

    # QQQ SMA 위/아래 여부 (portfolio_etf에서 조회)
    try:
        con = get_connection()
        cur = con.execute("""
            SELECT sma20_st, sma60_st FROM portfolio_etf
            WHERE ticker='QQQ'
            AND date = (SELECT MAX(date) FROM portfolio_etf
                        WHERE ticker='QQQ' AND date <= ?)
        """, (today,))
        row = cur.fetchone()
        con.close()
        sma60_st       = row[1] if row else ""
        qqq_above_sma20 = "추세 유지" in (row[0] or "") if row else False
        qqq_above_sma60 = "추세 유지" in (row[1] or "") if row else False
    except Exception:
        sma60_st = ""
        qqq_above_sma20 = False
        qqq_above_sma60 = False

    # ── 히스테리시스 판정 ──────────────────────
    hysteresis = {}
    for ind in BUFFER_INDICATORS:
        kw  = ind["keyword"]
        val = _get(kw)
        if val is not None:
            tiers = (_adaptive_tiers(kw, ind["direction"], ind["tiers"])
                     if ind.get("adaptive") else ind["tiers"])
            hysteresis[kw] = _judge_hysteresis(
                kw, val, ind["direction"], tiers
            )
        else:
            hysteresis[kw] = "INACTIVE"

    # ── ★ v4.0: 거시 신호등 세분화 ────────────
    macro_light = _judge_macro_light(hy, sahm)
    # 대시보드 표시용으로 green/yellow_deep/yellow/red 그대로 사용
    # Annex D 판정에서 yellow_deep은 yellow로 집계
    macro_light_simple = "yellow" if macro_light == "yellow_deep" else macro_light

    # ── ★ v2026.05.22 Phase 12: Annex D Layer 0 (VIX 기상도 직전 계산) ─
    # Layer 0 결과는 VIX caution(20~28) 단계 격발 조건에 사용됨
    layer0 = _judge_layer0_early_warning()

    # ── ★ v4.0 + v2026.05.22: VIX 기상도 판정 (Layer 0 교차) ─────
    # caution 단계는 Layer 0 활성 시에만 격발 (VIX 단독 격발 방지)
    vix_weather = _judge_vix_weather(
        vix, qqq_above_sma20, qqq_above_sma60,
        layer0_active=layer0["active"],
    )

    # Layer 1 확정판정 (Sahm/HY/MOVE/QQQ_SMA120) — portfolio_etf 에서 직접 조회
    try:
        _con = get_connection()
        _row = _con.execute("""
            SELECT sma120_st FROM portfolio_etf
            WHERE ticker='QQQ'
            AND date = (SELECT MAX(date) FROM portfolio_etf
                        WHERE ticker='QQQ' AND date <= ?)
        """, (today,)).fetchone()
        _con.close()
        sma120_status = _row[0] if _row else None
    except Exception:
        sma120_status = None
    layer1 = _judge_layer1_confirmation(sahm, hy, move, sma120_status)
    # 4단계 신호등
    annex_d_4tier = _judge_annex_d_4tier(
        layer0_active=layer0["active"],
        layer1_active=layer1["active"],
        layer1_score=layer1["score"],
        price_layer_breached=(qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level2"]),
    )
    # 컷로스 모드 결정 (peacetime / guarded)
    cutloss_mode = "guarded" if layer0["active"] else "peacetime"
    # early_warning_log 일별 저장 (save=False 면 생략)
    if save:
        try:
            vix3m_now = _get("VIX3M")
            _save_early_warning_to_db(today, layer0, vix_now=vix, vix3m_now=vix3m_now)
        except Exception as _ew_e:
            print(f"  ⚠️ early_warning_log 저장 실패: {_ew_e}")

    # ── 현재 보유 비중 ─────────────────────────
    holdings = _get_current_holdings()

    # ── ★ v4.0: SEMI 신호 판정 ─────────────────
    semi = _judge_semi_signals(vix, sahm, move, hy, qqq_above_sma60)

    # ── ★ v4.0 + v2026.05.22 Phase 12-③: QLD 컷로스 (조건부 임계값) ──
    # cutloss_mode 는 Layer 0 활성 여부에 따라 결정됨 (위에서 계산)
    cutloss = _judge_qld_cutloss(holdings, cutloss_mode=cutloss_mode)
    adaptive_cutloss = _judge_adaptive_qld_cutloss(data_quality, today=today)

    # ── ★ v2026.05.27 Phase 13-③: §4-2 SKEW Divergence + §4-3 VIX+MOVE Joint ──
    skew_divergence = _judge_skew_divergence(skew, vix)
    vix_move_joint  = _judge_vix_move_joint(vix, move)
    # v2026.06.12: §4-3 상태 영속 — ACTIVE 전환일이 triggered_at 으로 기록되어
    # 60일 자동 만료/조기 해제의 기준점이 된다 (save=True 시에만 저장).
    hysteresis["VIX_MOVE_JOINT"] = "ACTIVE" if vix_move_joint["active"] else "INACTIVE"

    # ── ★ v2026.05.27 Phase 13-②: Crisis Type Classifier ──
    crisis_scenario = _classify_crisis_type(qqq_mdd)

    # ── ★ v2026.05.27 Phase 13-④: 패닉 해소 + 위기 알파 골든 시그널 ──
    panic_release = _judge_panic_release(vix, qqq_mdd)
    golden_signal = _judge_golden_signal(
        vix, qqq_mdd, crisis_scenario.get("type"),
        boundary_alert=bool(crisis_scenario.get("boundary_alert")))

    # ── ★ v2026.05.27 Phase 13-⑥: §2-A Step 1 70/30 분산 적립 ──
    accumulation_split = _compute_accumulation_split(holdings)
    # Phase 19-④ — 스마트 미리보기 (정보성 — 현행 70/30 무변경)
    try:
        smart_split_preview = _compute_smart_split_preview(holdings)
    except Exception as _sp_e:
        smart_split_preview = {"available": False, "reason": f"계산 실패: {_sp_e}"}
    # scenario_log 저장 (시나리오 신규 진입/전환 시; save=False 면 생략)
    try:
        if save and crisis_scenario.get("type"):
            from database import save_scenario_log, get_latest_scenario
            prev = get_latest_scenario()
            prev_type = prev.get("scenario_type") if prev else None
            cur_type = crisis_scenario["type"]
            # 신규 진입 또는 전환 시 저장
            if prev_type != cur_type:
                save_scenario_log(
                    today, cur_type,
                    crisis_scenario.get("qqq_mdd"),
                    crisis_scenario.get("spy_mdd"),
                    crisis_scenario.get("iwm_mdd"),
                    crisis_scenario.get("qqq_spy_30d"),
                    trigger_event="initial" if prev_type is None else "transition",
                    prev_type=prev_type,
                )
    except Exception as _sc_e:
        print(f"  ⚠️ scenario_log 저장 실패: {_sc_e}")

    # ── ★ v4.0: 역VIX 트리거 판정 ─────────────
    reverse_vix = _judge_reverse_vix(vix, pc_equity)

    # ── ★ v4.0: 극단 공포 합류 예외 판정 ───────
    extreme_fear = _judge_extreme_fear(vix, fear_greed)

    # ── ★ v4.7: SKEW 감속 장치 판정 (§2-B) ─────
    skew_brake = _judge_skew_brake(skew, qqq_mdd)
    # 자체 히스테리시스 키 저장 (다음 판정 시 연속성 유지)
    hysteresis["SKEW_BRAKE"] = "ACTIVE" if skew_brake["active"] else "INACTIVE"

    # ── ★ v4.7: 팩터 순환 기동 판정 (§2-H) — priority 계산 후 실행 ─

    # ── 0~4순위 룰 판정 ────────────────────────
    priority    = 4
    label       = "🟢 평시 순항"
    active_rule = "4순위 — 평시 유지 (승자독식 보급)"
    mdd_alert   = False   # -15% 경보 단계 여부

    # 1단계: QQQ MDD -10% 돌파
    if qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level1"]:
        priority = 0
        label = "🟡 경계 — Level 1 (-10%)"
        active_rule = f"0순위 — QQQ MDD {qqq_mdd*100:.1f}% (1단계 전시체제)"

    # 1.5단계 경보 체크 (P0 유지하되 라벨만 변경)
        if qqq_mdd <= MDD_LEVELS["level_alert"]:
            mdd_alert = True
            label = "🟠 경보 — Level 1.5 (-15%)"
            active_rule = f"경보 — QQQ MDD {qqq_mdd*100:.1f}% (1단계 룰 유지 + 위기 알파 모니터링. 신규 룰 없음)"
            
    # 2단계: QQQ MDD -20% 돌파
    if qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level2"]:
        priority    = 1
        mdd_alert   = False
        label       = "🔴 태풍 — Level 2 (-20%)"
        active_rule = f"1순위 — QQQ MDD {qqq_mdd*100:.1f}% (2단계 방어자산 수확 + 본대)"

    # 3단계: QQQ MDD -30% 돌파
    if qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level3"]:
        priority    = 2
        label       = "🔴 폭풍 — Level 3 (-30%)"
        active_rule = f"2순위 — QQQ MDD {qqq_mdd*100:.1f}% (3단계 풀베팅)"

    # VIX 급등 or 거시 red (평시일 때만 적용)
    if priority == 4:
        vix_active = hysteresis.get("VIX") == "ACTIVE"
        if vix_active or macro_light_simple == "red":
            priority = 3
            label    = "🟠 주의 — VIX/거시 경보"
            if vix_weather == "counterattack":
                vix_desc = "VIX 반격 중 (이전 급등 히스테리시스 유지)"
            elif vix_weather == "storm":
                vix_desc = "VIX 태풍"
            elif vix_weather == "caution":
                vix_desc = "VIX 경계"
            elif vix_active and vix_weather == "cruise":
                # v2026.06.12: 기상도는 순항인데 3순위인 이유를 명시
                # ("VIX cruise"라는 무의미 표기 → 히스테리시스 해제 대기)
                vix_desc = (f"VIX 급등 히스테리시스 해제 대기 "
                            f"(현재 {vix:.1f} 순항 — 해제 조건 미충족)")
            else:
                vix_desc = f"VIX {vix_weather}"
            active_rule = f"3순위 — {vix_desc} / 거시 {macro_light.upper()}"

    # ── ★ v4.0: gear_state 판정 ────────────────
    # action_log에서 최근 기어 상태 조회 (없으면 standby)
    gear_state = _get_gear_state(
        allow_network_fallback=allow_network_fallback)

    # ── N3: 판정 격리(fail-closed) — action_affecting judge 예외 시 위험회피 기본값.
    # 단일 판정 크래시가 run_regime 전체(→ 전황판)를 죽이던 cascade 차단. 실패는
    # _degraded 에 누적 → 후단에서 BUY/SELL 제거 + actions_usable=False + 권위 저장 거부.
    _degraded: list = []

    def _safe(name, grade, fn, default_factory):
        try:
            return fn()
        except Exception as _je:
            _degraded.append((name, grade))
            print(f"⚠️ regime: {name} 판정 실패 — {_je}")
            return default_factory()

    # ── ★ v4.7: 모래시계 규칙 판정 (§4-A) ─────
    hourglass = _safe("hourglass", "action_affecting",
                      lambda: _judge_hourglass(qqq_mdd, holdings), _fc_hourglass)
    hysteresis["HOURGLASS"] = "ACTIVE" if hourglass["active"] else "INACTIVE"

    # ── ★ v4.7: 휩소 방지 필터 판정 (§3-B) ─────
    whipsaw = _safe("whipsaw", "action_affecting",
                    lambda: _judge_whipsaw_filter(vix, sma20_days, gear_state, qqq_mdd),
                    _fc_whipsaw)
    hysteresis["WHIPSAW_FILTER"] = "ACTIVE" if whipsaw["active"] else "INACTIVE"

    # ── ★ v4.7 Phase4-①: 상시 세금 추수 판정 (§2-F) ─────
    tlh = _judge_tlh_opportunity(qqq_mdd)
    hysteresis["TLH"] = "ACTIVE" if tlh["active"] else "INACTIVE"

    # ── ★ v4.7 Phase4-⑤: 연말 리밸런싱·세금 추수 알림 (§2-C #5) ─────
    year_end_tlh = _judge_year_end_tlh(qqq_mdd, tlh)
    hysteresis["YEAR_END_TLH"] = "ACTIVE" if year_end_tlh["active"] else "INACTIVE"

    # ── ★ v4.7 Phase5-①: 위기 알파 모니터링 (§2-D -15% 경보) ─────
    crisis_alpha = _judge_crisis_alpha(qqq_mdd)
    hysteresis["CRISIS_ALPHA"] = "ACTIVE" if crisis_alpha["active"] else "INACTIVE"

    # ── ★ v4.7: MOVE 중간 단계 판정 (§4-1) ─────
    tlt_1m    = _get_tlt_1m()
    move_band = _safe("move_band", "action_affecting",
                      lambda: _judge_move_band(move, tlt_1m, holdings), _fc_move_band)
    # 히스테리시스: caution/trigger/trigger_hold/extreme 상태를 ACTIVE로 기록
    # (release/stable만 INACTIVE)
    move_active = move_band["band"] not in ("stable",) and not move_band.get("release")
    hysteresis["MOVE_BAND"] = "ACTIVE" if move_active else "INACTIVE"

    # ── ★ v4.7: Yellow 스냅샷 판정 (§2-B) ─────
    # A judge already known to have failed cannot authorize partial legacy state
    # writes. This does not roll back writes before a later judge failure.
    ammo_save = save and not any(grade == "action_affecting" for _, grade in _degraded)
    ammo_snap = _judge_ammo_snapshot(macro_light, qqq_mdd, today, save=ammo_save)

    # ── ★ v4.8 옵션 B-③: 인플레 특수 기동 자동 판정 (§INFLATION_SPECIAL) ──
    # 데이터 조달:
    #   T10YIE / WTI_1M / GLD_1M: market_indicators 직접 조회
    #   SPY_1M / KMLM_1M: portfolio_etf.ret_1m (% → /100 decimal 변환)
    #   TLT_1M: _get_tlt_1m() % → /100 decimal 변환
    def _fetch_decimal(keyword: str) -> float | None:
        try:
            con = get_connection()
            r = con.execute(
                "SELECT value FROM market_indicators WHERE keyword=? AND date <= ? "
                "ORDER BY date DESC LIMIT 1",
                (keyword, today),
            ).fetchone()
            con.close()
            return float(r[0]) if r and r[0] is not None else None
        except Exception:
            return None

    def _fetch_etf_ret_1m_decimal(ticker: str) -> float | None:
        """portfolio_etf.ret_1m (% 단위) → decimal 변환"""
        try:
            con = get_connection()
            r = con.execute(
                "SELECT ret_1m FROM portfolio_etf WHERE ticker=? "
                "AND ret_1m IS NOT NULL AND date <= ? ORDER BY date DESC LIMIT 1",
                (ticker, today),
            ).fetchone()
            con.close()
            if r and r[0] is not None:
                return float(r[0]) / 100.0   # % → decimal
            return None
        except Exception:
            return None

    _t10yie  = _fetch_decimal("T10YIE")
    _wti_1m  = _fetch_decimal("WTI_1M")        # 이미 decimal
    _gld_1m  = _fetch_decimal("GLD_1M")        # 이미 decimal
    _spy_1m  = _fetch_etf_ret_1m_decimal("SPY")
    _kmlm_1m = _fetch_etf_ret_1m_decimal("KMLM")
    _tlt_1m_pct = _get_tlt_1m()                 # % 단위 반환
    _tlt_1m  = (_tlt_1m_pct / 100.0) if _tlt_1m_pct is not None else None

    inflation_special = _safe(
        "inflation_special", "action_affecting",
        lambda: _judge_inflation_special(
            _t10yie, _wti_1m, _spy_1m, _tlt_1m, _gld_1m, _kmlm_1m),
        _fc_inflation_special)
    hysteresis["INFLATION_SPECIAL"] = (
        "ACTIVE" if inflation_special["stage"] != "off" else "INACTIVE"
    )

    # ── ★ v2026.05.01 옵션 C: §2-E Layer 1 거품 Composite Z-score 자동 판정 ──
    try:
        from analyzers.bubble_zscore import judge_bubble_layer1
        bubble_daily = judge_bubble_layer1()
    except Exception as _be:
        _degraded.append(("bubble", "action_affecting"))   # N3: 거품 판정 실패 추적
        bubble_daily = {
            "stage": "error", "composite": None, "tier": "오류",
            "tier_emoji": "⚪", "qld_max": 0.40, "components": [],
            "n_used": 0, "label": f"⚪ 거품 판정 오류: {_be}",
            "reason": "예외 발생 — QLD 40% 안전 폴백",
        }
    # v2026.06.13 정합 수정: **매매 격발(QLD 상한)은 매월 1일 '정식' 값 사용**
    # (옵션 D 의도 — 인수인계 "정식 = AI 컨텍스트 + 매매 격발 사용".
    #  기존엔 일별 정보성 값이 상한·SELL 에 직결돼 패널 문구와 모순)
    bubble_layer1 = _safe("bubble", "action_affecting",
                          lambda: _get_official_bubble(fallback=bubble_daily), _fc_bubble)
    hysteresis["BUBBLE_LAYER1"] = (
        "ACTIVE" if (bubble_layer1.get("qld_max") or 0.40) < 0.40 else "INACTIVE"
    )

    # ── ★ v4.7: 팩터 순환 기동 판정 (§2-H) — priority 결정 후 실행 ──
    factor_rotation = _safe("factor_rotation", "action_affecting",
                            lambda: _judge_factor_rotation(priority, today),
                            _fc_factor_rotation)
    _known_action_failure = any(grade == "action_affecting" for _, grade in _degraded)
    # 스위칭 발동 시 factor_position 테이블 갱신 (switched_at = 오늘; save=False 면 생략).
    # N3: 이미 알려진 action_affecting 실패가 있으면 부분 포지션 저장도 보류.
    if save and not _known_action_failure:
        if factor_rotation["switch_needed"]:
            save_factor_position(
                today,
                factor_rotation["target_position"],
                today,                          # 새 switched_at
                factor_rotation["reason"],
            )
        else:
            # 유지 — 기존 switched_at 보존
            save_factor_position(
                today,
                factor_rotation["current_position"],
                None,                           # COALESCE로 기존값 유지
                factor_rotation["reason"],
            )

    # ── 매매 지시서 ────────────────────────────
    # macro_light_simple(yellow/green/red)는 단순화 표시용 — 지시서에는
    # yellow_deep도 구별해야 하므로 원본 macro_light를 전달
    action_items = _build_action_items(
        priority, qqq_mdd, holdings,
        macro_light, vix_weather,
        semi, cutloss, reverse_vix,
        mdd_alert,
        sma20_days,
        gear_state,
        extreme_fear,
        skew_brake,
        factor_rotation,
        hourglass,
        whipsaw,
        move_band,
        inflation_special,   # v4.8 옵션 B-④
        bubble_layer1,       # v2026.05.01 옵션 C-②
    )

    # Phase 13 판정을 카드/라벨에만 두지 않고 매매 지시서에 합성한다.
    # 임계값은 바꾸지 않으며, Phase 29에서 미채택된 SKEW→SMA20 컷로스
    # 강화는 의도적으로 포함하지 않는다.
    from analyzers.strategy_controls import apply_declared_action_overrides
    action_items = apply_declared_action_overrides(
        action_items,
        priority=priority,
        qqq_mdd=qqq_mdd,
        holdings=holdings,
        crisis_scenario=crisis_scenario,
        golden_signal=golden_signal,
        skew_divergence=skew_divergence,
        vix_move_joint=vix_move_joint,
        cutloss=cutloss,
        macro_light=macro_light,
        sma20_days=sma20_days,
        gear_state=gear_state,
        hourglass=hourglass,
        whipsaw=whipsaw,
        annex_tier=(annex_d_4tier or {}).get("tier"),
    )

    # ── Phase A: 보유 데이터 권위/신선도 게이트 ──────────────────────────
    # 신호(레짐·Crisis·VIX/MOVE 경보·골든·4분면)는 유지하되, **현재 보유 비중을
    # 필요로 하는 실행 지시**(적립 70/30·컷로스·리밸런싱 등)는 권위 스냅샷이
    # 신선할 때만. dirty/stale/blocked 면 환상 포지션 위 판정을 막기 위해 보류.
    portfolio_status = holdings_snapshot_status()
    # 보유 의존 자동 태깅(권위 불변식 ②): ① current_pct(현재 비중) 참조 항목,
    # ② **모든 실제 매매 지시 BUY/SELL** — "SGOV 전량 QLD 투하"(3단계 풀베팅)·반격
    #    BUY 처럼 current_pct 없어도 현재 보유를 알아야 안전한 실행 지시이므로 보류 대상.
    #    WATCH·HOLD·신호성 항목은 태깅 안 함(유지).
    for _a in action_items:
        if isinstance(_a, dict) and (
                "current_pct" in _a or _a.get("action") in ("BUY", "SELL")):
            _a.setdefault("requires_holdings", True)
    if not portfolio_status.get("usable_for_actions"):
        _gr = portfolio_status.get("reason", "권위 스냅샷 미갱신")
        accumulation_split = {"gated": True, "blocked_by": "portfolio_snapshot",
                              "reason": _gr}
        if isinstance(smart_split_preview, dict):
            smart_split_preview = {"gated": True, "blocked_by": "portfolio_snapshot",
                                   "reason": _gr}
        action_items = [a for a in action_items
                        if not (isinstance(a, dict) and a.get("requires_holdings"))]
        action_items.insert(0, {
            "action": "HOLD", "ticker": None, "priority": -1,
            "requires_holdings": False, "blocked_by": "portfolio_snapshot",
            "label": "⚠️ 비중·적립 지시 보류",
            "reason": f"거래 변경 후 권위 스냅샷 미갱신 — 다음 수집까지 보류 ({_gr})"})
    else:
        # Phase 36: 적립도 매수다. 데이터 blocked/hold_new_buys 인데 Step 1
        # 70/30 후보를 executable처럼 노출하던 공백을 닫는다. 방향 후보는
        # conditional_split에 보존하되 화면·AI의 정식 적립 지시는 gated 처리.
        _dq_level = data_quality.get("level")
        if _dq_level in ("blocked", "hold_new_buys"):
            _raw_accumulation = accumulation_split
            accumulation_split = {
                "available": False,
                "gated": True,
                "blocked_by": "data_quality",
                "level": _dq_level,
                "reason": data_quality.get("label") or "데이터 신뢰도 저하",
                "conditional_split": _raw_accumulation,
            }
            if isinstance(smart_split_preview, dict):
                smart_split_preview = {
                    "gated": True,
                    "blocked_by": "data_quality",
                    "level": _dq_level,
                    "reason": data_quality.get("label") or "데이터 신뢰도 저하",
                }

    # ── N3 fail-closed: action_affecting judge 가 하나라도 degraded 면 불완전 판정 →
    #    모든 BUY/SELL 제거 + actions_usable=False(권위 저장은 후단에서 거부). ──
    _aa_degraded = sorted({n for n, g in _degraded if g == "action_affecting"})
    actions_usable = not _aa_degraded
    if _aa_degraded:
        action_items = [a for a in action_items
                        if not (isinstance(a, dict) and a.get("action") in ("BUY", "SELL"))]
        action_items.insert(0, {
            "action": "HOLD", "ticker": None, "priority": -1,
            "requires_holdings": False, "blocked_by": "judge_degraded",
            "label": "⚠️ 일부 판정 실패 — 매매 지시 보류",
            "reason": f"판정 실패: {', '.join(_aa_degraded)} — fail-closed(매수/매도 제거·집행 보류)"})

    # ── P23: 룰 계보 태깅 (사후 분류 — regime 판정 무영향, 실패 무시) ──
    try:
        from analyzers.shadow_portfolio import classify_rule_id as _clf_rule
        for _it in action_items:
            if isinstance(_it, dict) and "rule_id" not in _it:
                _rid = _clf_rule(_it)
                if _rid:
                    _it["rule_id"] = _rid
    except Exception as _e:
        print(f"[regime] rule_id 태깅 실패(무시): {_e}")

    # ── Phase 35: 집행 가능성 메타데이터 (관찰 전용) ──────────────────
    # 방향 신호는 유지하되 데이터·보유·자금 출처가 확인되기 전에는 실제 주문
    # 준비 상태로 승격하지 않는다. 실패해도 기존 판정을 바꾸지 않는 fail-open
    # 표시 계층이며 자동 입금·짝매도·주문은 절대 만들지 않는다.
    try:
        from analyzers.execution_feasibility import evaluate_action_items
        execution_feasibility = evaluate_action_items(
            action_items,
            data_quality=data_quality,
            portfolio_status=portfolio_status,
        )
    except Exception as _ef_e:
        execution_feasibility = {
            "observation_only": True,
            "trade_linked": False,
            "available": False,
            "reason": f"집행 가능성 계산 실패: {_ef_e}",
            "states": {},
            "items": [],
        }

    # ── 결과 딕셔너리 ──────────────────────────
    result = {
        "portfolio_status":  portfolio_status,   # Phase A 권위/신선도 게이트
        "date":              today,
        "priority":          priority,
        "label":             label,
        "active_rule":       active_rule,
        "qqq_mdd":           qqq_mdd,
        "vix":               vix,
        "vix_ma5":           vix_ma5,
        "vix_weather":       vix_weather,       # ★ v4.0
        "move":              move,
        "hy_spread":         hy,
        "ig_spread":         ig,
        "sahm":              sahm,
        "real_rate":         real_rate,
        "t10y2y":            t10y2y,
        "tnx":               tnx,
        "skew":              skew,
        "pc_equity":         pc_equity,
        "fear_greed":        fear_greed,
        "usdkrw_zscore":     usdkrw_z,
        "qqq_sma20_status":  sma20_st,
        "qqq_sma20_days":    sma20_days,
        "qqq_sma60_status":  sma60_st,
        "macro_light":       macro_light,        # 세분화 포함 (yellow_deep)
        "gear_state":        gear_state,         # ★ v4.0
        "semi_signals":      semi,               # ★ v4.0
        "cutloss":           cutloss,            # ★ v4.0
        "adaptive_cutloss":  adaptive_cutloss,
        "reverse_vix":       reverse_vix,        # ★ v4.0
        "extreme_fear":      extreme_fear,       # ★ v4.0
        "skew_brake":        skew_brake,         # ★ v4.7 (§2-B)
        "factor_rotation":   factor_rotation,    # ★ v4.7 (§2-H)
        "hourglass":         hourglass,          # ★ v4.7 (§4-A)
        "whipsaw":           whipsaw,            # ★ v4.7 (§3-B)
        "tlh":               tlh,                # ★ v4.7 Phase4-① (§2-F)
        "year_end_tlh":      year_end_tlh,       # ★ v4.7 Phase4-⑤ (§2-C #5)
        "crisis_alpha":      crisis_alpha,       # ★ v4.7 Phase5-① (§2-D)
        "move_band":         move_band,          # ★ v4.7 (§4-1)
        "ammo_snapshot":     ammo_snap,          # ★ v4.7 (§2-B)
        "inflation_special": inflation_special,  # ★ v4.8 옵션 B (§INFLATION 6-a/6-b)
        "bubble_layer1":     bubble_layer1,      # ★ §2-E 거품 — 룰 기준 (정식 우선, v2026.06.13)
        "bubble_daily":      bubble_daily,       # 일별 정보성 (패널 표시 전용)
        # ── ★ v2026.05.22 Phase 12 — Annex D Layer 0/1 + 4단계 신호등 ──
        "layer0":            layer0,             # 조기경보 4지표 매트릭스
        "layer1":            layer1,             # 확정판정 4지표 매트릭스
        "annex_d_4tier":     annex_d_4tier,      # Green/Amber/Orange/Red
        "cutloss_mode":      cutloss_mode,       # peacetime / guarded
        # ── ★ v2026.05.27 Phase 13 — Crisis Type / §4-2/§4-3 / 골든 시그널 ──
        "crisis_scenario":   crisis_scenario,    # Type 1/2/3 + 데이터
        "skew_divergence":   skew_divergence,    # §4-2
        "vix_move_joint":    vix_move_joint,     # §4-3
        "panic_release":     panic_release,      # §1 2순위 패닉 해소
        "golden_signal":     golden_signal,      # §2-D 위기 알파 골든
        "accumulation_split": accumulation_split,  # §2-A Step 1 70/30
        "smart_split_preview": smart_split_preview,  # Phase 19-④ 정보성 미리보기
        "mdd_alert":         mdd_alert,          # ★ v4.0 (-15% 경보)
        "data_quality":      data_quality,       # Phase 19-① 신뢰도 게이트
        "action_items":      action_items,
        "execution_feasibility": execution_feasibility,  # Phase 35 관찰 전용
        "hysteresis":        hysteresis,
        "degraded_judges":   _aa_degraded,        # N3: 실패한 action_affecting 판정 목록
        "actions_usable":    actions_usable,      # N3: 매매 지시 신뢰 가능 여부(fail-closed)
    }

    # 히스테리시스 상태 + regime_log 저장 (save=False 면 생략)
    if save:
        if not actions_usable:
            # N3 fail-closed: 불완전 판정을 권위 로그로 박제하지 않음(히스테리시스 포함 보류).
            result["save_ok"] = False
            result["save_refused"] = (
                f"action_affecting 판정 실패({', '.join(_aa_degraded)}) — 권위 저장 거부")
            print(f"⚠️ regime: 권위 저장 거부(fail-closed) — {_aa_degraded}")
        else:
            result["save_ok"] = _persist_regime_authority(result, hysteresis)
            if result["save_ok"]:
                # Phase 20-② — 스마트 적립 관찰 로그 (현행 vs 미리보기 괴리 축적)
                try:
                    from database import save_smart_split_log
                    save_smart_split_log(today, accumulation_split, smart_split_preview)
                except Exception as _ssl_e:
                    print(f"  ⚠️ smart_split_log 저장 실패: {_ssl_e}")
                # P23 — 룰 격발 귀속 원장 (에피소드 단위, 관찰 전용 — 격발 미연결)
                try:
                    from analyzers.shadow_portfolio import record_attributions
                    record_attributions(today, action_items)
                except Exception as _ra_e:
                    print(f"  ⚠️ rule_attribution 기록 실패: {_ra_e}")
            else:
                result["save_refused"] = (
                    "hysteresis/regime_log 원자 저장 실패 — 후속 관찰 로그 저장 보류")

    return result


def evaluate_regime() -> dict:
    """레짐 판정만 수행 (DB 쓰기·네트워크 없음). AI 컨텍스트·조회용.

    run_regime(save=False)의 DB-only 경로와 동일하다.
    """
    return run_regime(save=False)


# ──────────────────────────────────────────────
# ★ v4.8 Phase 8-⑦ — 회고 판정 (regime_log + period_snapshot 시점 조회)
# ──────────────────────────────────────────────

def get_regime_at(date_str: str | None = None,
                   include_quadrant: bool = True) -> dict | None:
    """
    임의 시점의 regime 판정 결과를 회고적으로 조회.

    핵심 원칙:
        - 새 판정 X (이미 매일 collect_all에서 자동 저장된 결과 활용)
        - regime_log + period_snapshot 두 테이블에서 dict 복원
        - run_regime()과 동등한 인터페이스 (action_items / hysteresis 등 그대로)

    Args:
        date_str         : 'YYYY-MM-DD' 또는 None(오늘 KST = DB-only 조회)
        include_quadrant : True면 4분면 좌표(period_snapshot)도 합치기

    Returns:
        dict (run_regime과 동일 구조 + 'quadrant_snapshot' 키 추가)
        또는 None (해당 날짜에 데이터 없음)

    Phase 9-④ 주간 회고 평가:
        for d in week_dates:
            r = get_regime_at(d)
            label_freq[r['label']] += 1
            ...
    """
    from database import load_regime_at, get_period_snapshot_at

    today = kst_today().isoformat()
    target = date_str or today

    # 1. regime_log 조회
    regime = load_regime_at(target)
    if regime is None:
        # 조회의 저장 자료 누락은 DB-only 계산으로 보완한다. 상태 저장은
        # 명시 기록자 경계에서만 하며 과거 조회·앱 로드가 원장을 쓰지 않는다.
        if date_str is None or date_str == today:
            return evaluate_regime()
        return None

    # 2. period_snapshot 합치기 (선택)
    if include_quadrant:
        snap = get_period_snapshot_at(target)
        regime["quadrant_snapshot"] = snap   # None일 수 있음 (그날 좌표 미저장)

    return regime


# ──────────────────────────────────────────────
# ★ v4.0: gear_state 조회
# ──────────────────────────────────────────────

def _gear_cycle_window() -> tuple[str | None, str | None]:
    """딥바이 사이클 경계 (v2026.06.13).

    Returns:
        (last_crisis_date, pre_streak_peace_date)
        last_crisis_date      : regime_log 마지막 qqq_mdd ≤ -10% 일
        pre_streak_peace_date : 그 스트릭 직전 평시일 — action_log 탐색 하한
    """
    try:
        with get_connection() as con:
            row = con.execute(
                "SELECT MAX(date) FROM regime_log WHERE qqq_mdd <= ? AND date <= ?",
                (MDD_LEVELS["level1"], kst_today().isoformat())).fetchone()
            last_crisis = row[0] if row and row[0] else None
            pre_peace = None
            if last_crisis:
                row2 = con.execute(
                    "SELECT MAX(date) FROM regime_log "
                    "WHERE qqq_mdd > ? AND date < ?",
                    (MDD_LEVELS["level1"], last_crisis)).fetchone()
                pre_peace = row2[0] if row2 and row2[0] else None
        return last_crisis, pre_peace
    except Exception:
        return None, None


def _get_gear_state(*, allow_network_fallback: bool = True) -> str:
    """
    action_log에서 최근 매수 이행 기록을 확인해 gear_state를 판정.
    선발대(scout) 이행 여부 → 본대 1차(main_1) → 본대 2차(main_2) 순서로 추적.

    v2026.06.13 사이클 경계: 격발 이력은 **현재(또는 직전 GRACE 30일 이내)
    딥바이 사이클의 기록만** 유효. 기존엔 시효가 없어 ① 두 달 전 완료된
    사이클이 반격 국면마다 부활하고 ② 다음 새 위기 1일차에 낡은 main_qld
    이력으로 격발 사다리(선발대→본대)를 건너뛰는 위험이 있었다.

    Returns:
        "standby" / "scout_qqq" / "main_qqq" / "main_qld"
    """
    from config import GEAR_CYCLE_GRACE_DAYS

    last_crisis, pre_peace = _gear_cycle_window()

    def _days_since(d: str | None) -> int | None:
        if not d:
            return None
        try:
            return (date.today() - date.fromisoformat(str(d)[:10])).days
        except ValueError:
            return None

    crisis_age = _days_since(last_crisis)
    cycle_fresh = crisis_age is not None and crisis_age <= GEAR_CYCLE_GRACE_DAYS

    # MDD가 -10% 위로 복귀하면 gear_state 자동 리셋
    mdd_now = None
    try:
        mdd_now = _calc_qqq_mdd(
            allow_network_fallback=allow_network_fallback)
        if mdd_now is not None and mdd_now > MDD_LEVELS["level1"]:
            # 반격(counterattack) 국면 중에는 리셋 보류
            # — 단, 직전 위기가 GRACE 이내일 때만 (사이클 시효)
            from analyzers.regime import _judge_vix_weather
            vix_now = _get("VIX")
            try:
                con = get_connection()
                cur = con.execute("""
                    SELECT sma20_st, sma60_st FROM portfolio_etf
                    WHERE ticker='QQQ'
                    AND date = (SELECT MAX(date) FROM portfolio_etf
                                WHERE ticker='QQQ' AND date <= ?)
                """, (kst_today().isoformat(),))
                row = cur.fetchone()
                con.close()
                above20 = "추세 유지" in (row[0] or "") if row else False
                above60 = "추세 유지" in (row[1] or "") if row else False
            except Exception:
                above20 = above60 = False
            weather = _judge_vix_weather(vix_now, above20, above60)
            if weather != "counterattack":
                return "standby"
            if not cycle_fresh:
                return "standby"   # 지난 사이클 (>30일) — 반격이어도 부활 금지
    except Exception:
        pass

    # action_log 탐색 하한 — 현 사이클 시작 직전 평시일.
    # 위기 중인데 regime_log 의 마지막 위기가 낡았다면(새 위기 — GRACE 초과)
    # **직전 사이클 전체**(스트릭 + 반등 중 집행 포함)를 제외 —
    # 컷오프 = 마지막 위기일 + GRACE. 구사이클 집행은 위기일 ± 수주 안에
    # 몰려 있으므로 그 이후 기록만 현 사이클로 인정.
    in_crisis = mdd_now is not None and mdd_now <= MDD_LEVELS["level1"]
    if in_crisis and not cycle_fresh and last_crisis:
        try:
            cutoff = (date.fromisoformat(str(last_crisis)[:10])
                      + timedelta(days=GEAR_CYCLE_GRACE_DAYS)).isoformat()
        except ValueError:
            cutoff = last_crisis
    else:
        cutoff = pre_peace

    try:
        # New user narratives may quote gear words; only legacy execution logs feed this reader.
        from record_taxonomy import USER_ACTION_NOTE_PREFIX
        con = get_connection()
        if cutoff:
            cur = con.execute("""
                SELECT suggested_action, memo FROM action_log
                WHERE executed = 1 AND date > ? AND date <= ?
                  AND substr(COALESCE(reason,''),1,?) != ?
                ORDER BY date DESC LIMIT 10
            """, (cutoff, kst_today().isoformat(), len(USER_ACTION_NOTE_PREFIX), USER_ACTION_NOTE_PREFIX))
        else:
            cur = con.execute("""
                SELECT suggested_action, memo FROM action_log
                WHERE executed = 1 AND date <= ?
                  AND substr(COALESCE(reason,''),1,?) != ?
                ORDER BY date DESC LIMIT 10
            """, (kst_today().isoformat(), len(USER_ACTION_NOTE_PREFIX), USER_ACTION_NOTE_PREFIX))
        rows = cur.fetchall()
        con.close()

        actions = [(r[0] or "", r[1] or "") for r in rows]

        # 본대 2차 집행 여부
        for suggested_action, memo in actions:
            if "본대 2차" in memo or "main_qld" in memo:
                return "main_qld"

        # 본대 1차 집행 여부
        for suggested_action, memo in actions:
            if "본대 1차" in memo or "main_qqq" in memo:
                return "main_qqq"

        # 선발대 집행 여부
        for suggested_action, memo in actions:
            if "선발대" in memo or "scout" in memo or "BUY QQQ" in suggested_action:
                return "scout_qqq"

    except Exception:
        pass
    return "standby"


# ──────────────────────────────────────────────
# regime_log 저장 (v4.0 확장)
# ──────────────────────────────────────────────

def _save_regime_log(r: dict, *, con=None) -> bool:
    """
    regime_log 테이블에 오늘 판정 결과를 저장(UPSERT). **성공 여부 반환**.
    SQL에 없는 v4.0 신규 키는 별도 추출해서 바인딩.
    v2026.06.17 Phase A: 예외를 삼키지 않고 False 반환 → collect_all 이 저장 실패를
    'success' 로 오보하지 못하게 한다(busy_timeout 은 get_connection 으로 이미 적용).
    """
    owns_connection = con is None
    try:
        if owns_connection:
            con = get_connection()
        # v2026.05.22 Phase 12 + v2026.05.27 Phase 13: 시나리오 + Layer 0/1
        l0  = r.get("layer0") or {}
        l1  = r.get("layer1") or {}
        a4t = r.get("annex_d_4tier") or {}
        cs  = r.get("crisis_scenario") or {}
        con.execute("""
            INSERT INTO regime_log (
                date, priority, label, active_rule,
                qqq_mdd, vix, vix_ma5, vix_weather,
                move, hy_spread, ig_spread, sahm, real_rate,
                t10y2y, tnx, skew, pc_equity,
                fear_greed, usdkrw_zscore,
                qqq_sma20_status, qqq_sma60_status,
                macro_light, gear_state, action_items,
                layer0_score, layer1_score, light_4tier, cutloss_mode,
                scenario_type, panic_release, golden_signal,
                skew_divergence, vix_move_joint
            ) VALUES (
                :date, :priority, :label, :active_rule,
                :qqq_mdd, :vix, :vix_ma5, :vix_weather,
                :move, :hy_spread, :ig_spread, :sahm, :real_rate,
                :t10y2y, :tnx, :skew, :pc_equity,
                :fear_greed, :usdkrw_zscore,
                :qqq_sma20_status, :qqq_sma60_status,
                :macro_light, :gear_state, :action_items,
                :layer0_score, :layer1_score, :light_4tier, :cutloss_mode,
                :scenario_type, :panic_release, :golden_signal,
                :skew_divergence, :vix_move_joint
            )
            ON CONFLICT(date) DO UPDATE SET
                created_at=datetime('now','localtime'),
                priority=excluded.priority,
                label=excluded.label,
                active_rule=excluded.active_rule,
                qqq_mdd=excluded.qqq_mdd,
                vix=excluded.vix,
                vix_ma5=excluded.vix_ma5,
                vix_weather=excluded.vix_weather,
                move=excluded.move,
                hy_spread=excluded.hy_spread,
                ig_spread=excluded.ig_spread,
                sahm=excluded.sahm,
                real_rate=excluded.real_rate,
                t10y2y=excluded.t10y2y,
                tnx=excluded.tnx,
                skew=excluded.skew,
                pc_equity=excluded.pc_equity,
                fear_greed=excluded.fear_greed,
                usdkrw_zscore=excluded.usdkrw_zscore,
                qqq_sma20_status=excluded.qqq_sma20_status,
                qqq_sma60_status=excluded.qqq_sma60_status,
                macro_light=excluded.macro_light,
                gear_state=excluded.gear_state,
                action_items=excluded.action_items,
                layer0_score=excluded.layer0_score,
                layer1_score=excluded.layer1_score,
                light_4tier=excluded.light_4tier,
                cutloss_mode=excluded.cutloss_mode,
                scenario_type=excluded.scenario_type,
                panic_release=excluded.panic_release,
                golden_signal=excluded.golden_signal,
                skew_divergence=excluded.skew_divergence,
                vix_move_joint=excluded.vix_move_joint
        """, {
            "date":             r["date"],
            "priority":         r["priority"],
            "label":            r["label"],
            "active_rule":      r["active_rule"],
            "qqq_mdd":          r["qqq_mdd"],
            "vix":              r["vix"],
            "vix_ma5":          r["vix_ma5"],
            "vix_weather":      r["vix_weather"],
            "move":             r["move"],
            "hy_spread":        r["hy_spread"],
            "ig_spread":        r["ig_spread"],
            "sahm":             r["sahm"],
            "real_rate":        r["real_rate"],
            "t10y2y":           r["t10y2y"],
            "tnx":              r["tnx"],
            "skew":             r["skew"],
            "pc_equity":        r["pc_equity"],
            "fear_greed":       r["fear_greed"],
            "usdkrw_zscore":    r["usdkrw_zscore"],
            "qqq_sma20_status": r["qqq_sma20_status"],
            "qqq_sma60_status": r["qqq_sma60_status"],
            "macro_light":      r["macro_light"],
            "gear_state":       r["gear_state"],
            "action_items":     json.dumps(r["action_items"], ensure_ascii=False),
            "layer0_score":     l0.get("score"),
            "layer1_score":     l1.get("score"),
            "light_4tier":      a4t.get("tier"),
            "cutloss_mode":     r.get("cutloss_mode"),
            # Phase 13 (v2026.05.27)
            "scenario_type":    cs.get("type"),
            "panic_release":    1 if (r.get("panic_release") or {}).get("triggered") else 0,
            "golden_signal":    1 if (r.get("golden_signal") or {}).get("triggered") else 0,
            "skew_divergence":  1 if (r.get("skew_divergence") or {}).get("active") else 0,
            "vix_move_joint":   1 if (r.get("vix_move_joint") or {}).get("active") else 0,
        })
        if owns_connection:
            con.commit()
        return True
    except Exception as e:
        if not owns_connection:
            raise
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[regime] regime_log 저장 실패: {e}")
        return False
    finally:
        if owns_connection and con is not None:
            con.close()


def _persist_regime_authority(r: dict, hysteresis: dict) -> bool:
    """히스테리시스와 당일 regime 권위를 한 transaction으로 발행한다."""
    try:
        with db_session(write=True) as con:
            save_hysteresis(r["date"], hysteresis, con=con)
            _save_regime_log(r, con=con)
        return True
    except Exception as exc:
        print(f"[regime] 권위 묶음 저장 실패(전체 rollback): {exc}")
        return False


# ──────────────────────────────────────────────
# 단독 실행 테스트
# ──────────────────────────────────────────────

if __name__ == "__main__":
    result = run_regime()
    print(f"\n{'='*55}")
    print(f"  {result['label']}")
    print(f"  {result['active_rule']}")
    print(f"{'='*55}")
    print(f"  QQQ MDD    : {result['qqq_mdd']}")
    print(f"  VIX        : {result['vix']}")
    print(f"  VIX 기상도 : {result['vix_weather']}")
    print(f"  거시신호등 : {result['macro_light']}")
    print(f"  기어 상태  : {result['gear_state']}")
    print(f"  -15% 경보  : {result['mdd_alert']}")
    print(f"\n[SEMI 신호]")
    for label in result["semi_signals"]["active"] or ["없음"]:
        print(f"  {label}")
    print(f"\n[QLD 컷로스] {result['cutloss']['label']}")
    print(f"[역VIX]      {result['reverse_vix']['label']}")
    print(f"[극단공포]   {result['extreme_fear']['label']}")
    print(f"[SKEW 감속]  {result['skew_brake']['label']}")
    print(f"[팩터 순환]  {result['factor_rotation']['label']}")
    print(f"             {result['factor_rotation']['reason']}")
    print(f"[모래시계]   {result['hourglass']['label']}")
    print(f"             {result['hourglass']['reason']}")
    print(f"[휩소필터]   {result['whipsaw']['label']}")
    print(f"             {result['whipsaw']['reason']}")
    print(f"[MOVE밴드]   {result['move_band']['label']}")
    print(f"             {result['move_band']['reason']}")
    print(f"[Yellow스냅샷] {result['ammo_snapshot']['label']}")
    print(f"             {result['ammo_snapshot']['reason']}")
    print(f"\n[매매 지시서]")
    for item in result["action_items"]:
        print(f"  [{item['action']}] {item['ticker']} — {item['reason']}")
    print(f"\n[히스테리시스 ACTIVE]")
    for k, v in result["hysteresis"].items():
        if v == "ACTIVE":
            print(f"  ⚠️  {k}")
