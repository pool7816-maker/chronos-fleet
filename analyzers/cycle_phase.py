# ══════════════════════════════════════════════════════════════════════
# analyzers/cycle_phase.py — Phase 18-③ 경기 사이클 국면 라벨러
#
# NH 프레임(선행/동행/후행 시차 → 회복/성장/둔화/침체) 이식.
# 축별 월간 추세 다수결 → 국면 라벨. **정보성 한정 — 매매 격발 연결 ❌**
# (헌법 4: 레짐은 SIZE 조정, DIRECTION 불가. 최종 트리거는 Layer 2 가격.)
#
# 사용법:
#   from analyzers.cycle_phase import classify_cycle_phase
#   out = classify_cycle_phase()   # {"phase": "둔화", "lead": {...}, ...}
#
# DB 읽기 전용 (쓰기 0). 외부 API 무관 → pytest 가능.
# 데이터 원천: Phase 18-② 관측 이력 backfill (INDPRO_YOY 등 월간 시계열).
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

from database import get_connection, kst_today
from analyzers.bubble_zscore import _get_monthly_history

# 축 구성 (keyword, invert) — invert=True 면 상승이 경기 하강 의미 (실업률 등)
AXIS_MEMBERS = {
    "lead": [   # 선행 — 서베이·기대·금리 구조
        ("CFNAI",           False),
        ("NY_FED_EMPIRE",   False),
        ("PHILLY_FED_MFG",  False),
        ("T10Y2Y",          False),
    ],
    "coin": [   # 동행 — 실물 현재 상태 (Phase 18-①② 산출)
        ("INDPRO_YOY",      False),
        ("RSAFS_YOY",       False),
        ("TCU",             False),
    ],
    "lag": [    # 후행 — 노동·임금
        ("WAGE_YOY",        False),
        ("NFP_3M_CHG",      False),
        ("UNRATE",          True),
    ],
}

TREND_WINDOW = 3        # 최근 3개월 vs 직전 3개월
MIN_VOTES    = 2        # 축 방향 확정에 필요한 최소 유효 투표 수
STAG_WAGE    = 4.5      # 둔화 + 임금 YoY ≥ 4.5% → 스태그형 둔화 부기

_ARROW = {"up": "⬆", "down": "⬇", "mixed": "↔", None: "·"}


def judge_labor_deterioration(values: dict) -> dict:
    """Phase 22-B (정보성 — 룰 미연결). 노동 4종 현재값으로 '노동시장 악화'
    복합 카운트. SAHM(침체 확정)보다 이른 둔화 포착 목적. 매매/레짐 미연결.

    values: {NFP_3M_CHG, UNRATE, JOLTS_OPENINGS, CONT_CLAIMS} (없는 키는 점검 제외).
    각 조건 1점 → score(0~4). tier: ≥alert 악화 / ≥warn 주의 / else 양호.
    순수 함수(외부 무관) — 백테에서도 동일 로직 재사용.
    """
    from config import LABOR_DETERIORATION as C
    triggers, checked = [], 0
    nfp = values.get("NFP_3M_CHG")
    if nfp is not None:
        checked += 1
        if nfp < C["nfp_3m_weak"]:
            triggers.append(f"고용 3M {nfp:+,.0f}천<{C['nfp_3m_weak']}")
    ur = values.get("UNRATE")
    if ur is not None:
        checked += 1
        if ur >= C["unrate_elevated"]:
            triggers.append(f"실업률 {ur:.1f}%≥{C['unrate_elevated']}")
    jo = values.get("JOLTS_OPENINGS")
    if jo is not None:
        checked += 1
        if jo < C["jolts_weak"]:
            triggers.append(f"JOLTS {jo:,.0f}<{C['jolts_weak']:,}")
    cc = values.get("CONT_CLAIMS")
    if cc is not None:
        checked += 1
        if cc >= C["cont_claims_high"]:
            triggers.append(f"연속청구 {cc/1e6:.2f}M≥{C['cont_claims_high']/1e6:.1f}M")
    score = len(triggers)
    if checked and score >= C["alert_count"]:
        tier, emoji = "악화", "🔴"
    elif score >= C["warn_count"]:
        tier, emoji = "주의", "🟡"
    else:
        tier, emoji = "양호", "🟢"
    return {"score": score, "checked": checked, "triggers": triggers,
            "tier": tier, "emoji": emoji,
            "label": f"{emoji} 노동시장 {tier} (악화 조건 {score}/{checked})"
                     + (" — " + " · ".join(triggers) if triggers else "")}


def _trend(keyword: str, k: int = TREND_WINDOW) -> str | None:
    """월간 시계열 추세 — 최근 k개월 평균 vs 직전 k개월 평균.

    데드존: 시계열 표준편차의 10% 미만 변화는 'flat' (스케일 무관 동작).
    데이터 2k개월 미만이면 None (판정 불가).
    """
    series = _get_monthly_history(keyword, max_months=k * 2 + 2)
    if len(series) < k * 2:
        return None
    recent = series[-k:]
    prev   = series[-2 * k:-k]
    mean_r = sum(recent) / k
    mean_p = sum(prev) / k
    n = len(series)
    mu = sum(series) / n
    std = (sum((v - mu) ** 2 for v in series) / n) ** 0.5
    dead = std * 0.10
    diff = mean_r - mean_p
    if abs(diff) <= dead:
        return "flat"
    return "up" if diff > 0 else "down"


def _latest_layer0_score() -> int | None:
    """regime_log 최신 layer0_score (조기경보 활성 수, 0~4)."""
    try:
        con = get_connection()
        row = con.execute(
            "SELECT layer0_score FROM regime_log "
            "WHERE layer0_score IS NOT NULL AND date<=? ORDER BY date DESC LIMIT 1",
            (kst_today().isoformat(),),
        ).fetchone()
        con.close()
        return int(row[0]) if row and row[0] is not None else None
    except Exception:
        return None


def _axis_direction(axis: str) -> dict:
    """축 방향 다수결 — up/down 투표 집계.

    선행축은 Layer 0 활성수(≥2 → down 1표)를 추가 반영 (조기경보 = 선행 악화).
    """
    votes = {"up": 0, "down": 0}
    detail = {}
    for kw, invert in AXIS_MEMBERS[axis]:
        t = _trend(kw)
        detail[kw] = t
        if t in ("up", "down"):
            v = t if not invert else ("down" if t == "up" else "up")
            votes[v] += 1

    if axis == "lead":
        l0 = _latest_layer0_score()
        detail["LAYER0_SCORE"] = l0
        if l0 is not None and l0 >= 2:
            votes["down"] += 1   # 경보 다발 = 선행 악화 (역방향)

    n_valid = votes["up"] + votes["down"]
    if n_valid < MIN_VOTES or votes["up"] == votes["down"]:
        direction = "mixed" if n_valid else None
    else:
        direction = "up" if votes["up"] > votes["down"] else "down"

    return {"direction": direction, "votes": votes, "detail": detail}


def classify_cycle_phase() -> dict:
    """NH 4국면 라벨 — 정보성 (매매 연결 ❌).

    판정 (우선순위 순):
      3축 모두 ↑                → 성장
      3축 모두 ↓                → 침체
      선행↑ + 후행↓             → 회복   (선행만 먼저 턴)
      선행↓ + 후행↑             → 둔화   (late-cycle 다이버전스, §29-B (마) 연계)
      그 외                     → 혼조   (무리한 라벨링 금지)
    """
    lead = _axis_direction("lead")
    coin = _axis_direction("coin")
    lag  = _axis_direction("lag")
    ld, cd, gd = lead["direction"], coin["direction"], lag["direction"]

    if ld == "up" and cd == "up" and gd == "up":
        phase, phase_en = "성장", "expansion"
        note = "3축 동반 상승 — 풀 익스팬션"
    elif ld == "down" and cd == "down" and gd == "down":
        phase, phase_en = "침체", "recession"
        note = "3축 동반 하락"
    elif ld == "up" and gd == "down":
        phase, phase_en = "회복", "recovery"
        note = "선행 반등 + 후행(노동) 악화 공존 — 회복 초기 전형 괴리"
    elif ld == "down" and gd == "up":
        phase, phase_en = "둔화", "slowdown"
        note = "선행 하락 + 후행(임금·고용) 상승 공존 — late-cycle 다이버전스"
    else:
        phase, phase_en = "혼조", "mixed"
        none_axes = [n for n, d in
                     (("선행", ld), ("동행", cd), ("후행", gd)) if d is None]
        note = ("데이터 부족: " + "/".join(none_axes) + "축 판정 불가"
                if none_axes else "축 방향 불일치 — 판정 보류")

    # 스태그형 둔화 부기 — 둔화 + 임금 YoY ≥ 4.5% (갭④ 다이버전스 명시)
    stag = False
    if phase == "둔화":
        try:
            con = get_connection()
            row = con.execute(
                "SELECT value FROM market_indicators WHERE keyword='WAGE_YOY' "
                "AND date<=? ORDER BY date DESC LIMIT 1",
                (kst_today().isoformat(),)).fetchone()
            con.close()
            stag = bool(row and row[0] is not None and row[0] >= STAG_WAGE)
        except Exception:
            stag = False

    label = (f"{phase}" + (" (스태그형)" if stag else "")
             + f" — 선행{_ARROW[ld]} 동행{_ARROW[cd]} 후행{_ARROW[gd]}")

    return {
        "phase":     phase,
        "phase_en":  phase_en,
        "stagflation_flag": stag,
        "lead": lead, "coin": coin, "lag": lag,
        "label": label,
        "note":  note,
    }


def check_quadrant_mismatch(phase_en: str) -> str | None:
    """4분면 좌표(성장 점수)와 사이클 국면의 불일치 검출 — 불일치 자체가 경보.

    예: 4분면 Q1(성장+)인데 사이클은 둔화 진입 → ⚠️ 표시.
    period_snapshot 최신 growth_score 사용. 비교 불가 시 None.
    """
    try:
        con = get_connection()
        row = con.execute(
            "SELECT quadrant, growth_score FROM period_snapshot "
            "WHERE growth_score IS NOT NULL AND date<=? ORDER BY date DESC LIMIT 1",
            (kst_today().isoformat(),),
        ).fetchone()
        con.close()
    except Exception:
        return None
    if not row:
        return None
    quadrant, g = row[0], row[1]
    cycle_up = phase_en in ("recovery", "expansion")
    cycle_dn = phase_en in ("slowdown", "recession")
    if g is None or not (cycle_up or cycle_dn):
        return None
    if g > 0 and cycle_dn:
        return (f"⚠️ 불일치 — 4분면 {quadrant}(성장 {g:+.2f})인데 "
                f"사이클은 하강 국면. 전환 초입 가능성 주시")
    if g < 0 and cycle_up:
        return (f"⚠️ 불일치 — 4분면 {quadrant}(성장 {g:+.2f})인데 "
                f"사이클은 상승 국면. 바닥 통과 가능성 주시")
    return None
