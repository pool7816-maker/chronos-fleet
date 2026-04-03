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
# ══════════════════════════════════════════════════════════════════════

import sqlite3
import json
from datetime import date
from config import DB_PATH, MDD_LEVELS, PORTFOLIO_TICKERS, BUFFER_INDICATORS


# ──────────────────────────────────────────────
# 내부 헬퍼: DB에서 최신값 단건 조회
# ──────────────────────────────────────────────

def _get(keyword: str) -> float | None:
    """
    market_indicators 테이블에서 keyword의 최신값을 반환.

    Args:
        keyword : DB 저장 키워드 (예: VIX, HY_SPREAD)

    Returns:
        float 값 또는 None (데이터 없음)
    """
    try:
        con = sqlite3.connect(DB_PATH)
        cur = con.execute(
            "SELECT value FROM market_indicators WHERE keyword=? ORDER BY date DESC LIMIT 1",
            (keyword,)
        )
        row = cur.fetchone()
        con.close()
        return float(row[0]) if row else None
    except Exception:
        return None


def _get_qqq_sma() -> dict:
    """
    qqq_sma 테이블에서 최신 판정 결과를 반환.

    Returns:
        {"status": str, "consec_days": int, "diff_pct": float} 또는 빈 dict
    """
    try:
        con = sqlite3.connect(DB_PATH)
        cur = con.execute(
            "SELECT status, consec_days, diff_pct FROM qqq_sma ORDER BY date DESC LIMIT 1"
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
        con = sqlite3.connect(DB_PATH)
        cur = con.execute(
            "SELECT state FROM hysteresis_state WHERE indicator=? ORDER BY date DESC LIMIT 1",
            (indicator,)
        )
        row = cur.fetchone()
        con.close()
        return row[0] if row else "INACTIVE"
    except Exception:
        return "INACTIVE"


def _get_current_holdings() -> dict:
    """
    portfolio_holdings 테이블에서 최신 보유 비중을 반환.

    Returns:
        {"QLD": 20.0, "RSSB": 20.0, ...} 형태의 딕셔너리
    """
    try:
        con = sqlite3.connect(DB_PATH)
        cur = con.execute(
            """SELECT ticker, weight_pct FROM portfolio_holdings
               WHERE date = (SELECT MAX(date) FROM portfolio_holdings)"""
        )
        rows = cur.fetchall()
        con.close()
        if rows:
            return {r[0]: r[1] for r in rows}
    except Exception:
        pass
    # 보유 데이터 없으면 config 기본값 사용
    return {p["ticker"]: p["weight"] * 100 for p in PORTFOLIO_TICKERS if p["weight"] > 0}


# ──────────────────────────────────────────────
# 히스테리시스 판정
# ──────────────────────────────────────────────

def _judge_hysteresis(keyword: str, value: float, direction: str, tiers: list) -> str:
    """
    히스테리시스 버퍼 로직으로 지표 상태를 판정.
    이전 상태(ACTIVE/INACTIVE)를 참조해 enter/exit 기준을 다르게 적용.

    Args:
        keyword   : 지표 키워드
        value     : 현재값
        direction : "above" (값이 클수록 위험) / "below" (값이 작을수록 위험)
        tiers     : config의 tiers 리스트

    Returns:
        "ACTIVE" 또는 "INACTIVE"
    """
    prev_state = _get_hysteresis(keyword)

    # 가장 위험한 tier부터 순서대로 판정
    for tier in tiers:
        enter = tier["enter"]
        exit_ = tier["exit"]

        if direction == "above":
            if prev_state == "ACTIVE":
                triggered = value >= exit_   # 해제 기준
            else:
                triggered = value >= enter   # 진입 기준
        else:  # below
            if prev_state == "ACTIVE":
                triggered = value <= exit_
            else:
                triggered = value <= enter

        if triggered:
            return "ACTIVE"

    return "INACTIVE"


# ──────────────────────────────────────────────
# 거시 신호등 판정
# ──────────────────────────────────────────────

def _judge_macro_light(hy: float | None, sahm: float | None) -> str:
    """
    거시 신호등을 green / yellow / red 로 판정.

    Args:
        hy   : HY 스프레드
        sahm : 샴룰 값

    Returns:
        "red" / "yellow" / "green"
    """
    danger = 0
    if hy is not None and hy >= 5.0:
        danger += 2
    elif hy is not None and hy >= 4.0:
        danger += 1

    if sahm is not None and sahm >= 0.50:
        danger += 2
    elif sahm is not None and sahm >= 0.30:
        danger += 1

    if danger >= 3:
        return "red"
    elif danger >= 1:
        return "yellow"
    return "green"


# ──────────────────────────────────────────────
# QQQ MDD 계산
# ──────────────────────────────────────────────

def _calc_qqq_mdd() -> float | None:
    """
    Yahoo Finance에서 QQQ 1년치 데이터를 직접 가져와 52주 MDD를 계산.

    Returns:
        MDD 비율 (예: -0.15 = -15%) 또는 None
    """
    try:
        import yfinance as yf
        hist = yf.Ticker("QQQ").history(period="1y")
        if hist.empty:
            return None
        closes = hist["Close"]
        peak   = float(closes.max())
        current = float(closes.iloc[-1])
        return round((current - peak) / peak, 4)
    except Exception:
        return None


# ──────────────────────────────────────────────
# 매매 지시서 생성
# ──────────────────────────────────────────────

def _build_action_items(priority: int, qqq_mdd: float | None,
                        holdings: dict, macro_light: str) -> list:
    """
    현재 레짐 판정 결과를 바탕으로 매매 지시서 리스트를 생성.

    Args:
        priority    : 현재 발동 룰 순위 (0~4)
        qqq_mdd     : QQQ MDD 비율
        holdings    : 현재 보유 비중 딕셔너리
        macro_light : 거시 신호등 상태

    Returns:
        매매 지시서 딕셔너리 리스트
    """
    items = []
    target = {p["ticker"]: p["weight"] * 100
              for p in PORTFOLIO_TICKERS if p["weight"] > 0}

    if priority == 0:
        # 딥바이 1단계: EDV → QLD 전환 준비
        items.append({
            "action": "HOLD",
            "ticker": "EDV",
            "reason": f"QQQ MDD {qqq_mdd*100:.1f}% — Level 1 경계. EDV 유지, 추가 하락 모니터링"
        })

    elif priority == 1:
        # 딥바이 2단계: EDV 매도 → QLD 매수
        edv_now = holdings.get("EDV", 10.0)
        if edv_now > 5.0:
            items.append({
                "action": "SELL",
                "ticker": "EDV",
                "target_pct": 5.0,
                "current_pct": edv_now,
                "reason": f"QQQ MDD {qqq_mdd*100:.1f}% — 2단계 교전 수칙. EDV {edv_now:.1f}% → 5.0% 축소"
            })
            items.append({
                "action": "BUY",
                "ticker": "QLD",
                "target_pct": holdings.get("QLD", 20.0) + (edv_now - 5.0),
                "reason": "EDV 매도 대금 QLD 추가 매수"
            })

    elif priority == 2:
        # 딥바이 3단계
        items.append({
            "action": "BUY",
            "ticker": "QLD",
            "reason": f"QQQ MDD {qqq_mdd*100:.1f}% — 3단계 풀베팅 구역"
        })

    elif priority == 3:
        # VIX 급등: 관망 또는 소량 매수
        items.append({
            "action": "WATCH",
            "ticker": "QQQ",
            "reason": "VIX 급등 구간. QQQ SMA 안착 확인 후 행동"
        })

    else:
        # 평시: 밴드 이탈 종목 리밸런싱
        for ticker, t_pct in target.items():
            c_pct = holdings.get(ticker, t_pct)
            diff = c_pct - t_pct
            band = 5.0  # ±5% 밴드
            if diff > band:
                items.append({
                    "action": "SELL",
                    "ticker": ticker,
                    "target_pct": t_pct,
                    "current_pct": round(c_pct, 1),
                    "reason": f"밴드 이탈 (+{diff:.1f}%) → 목표 비중 복귀"
                })
            elif diff < -band:
                items.append({
                    "action": "BUY",
                    "ticker": ticker,
                    "target_pct": t_pct,
                    "current_pct": round(c_pct, 1),
                    "reason": f"밴드 이탈 ({diff:.1f}%) → 목표 비중 복귀"
                })

    if not items:
        items.append({"action": "HOLD", "ticker": "ALL", "reason": "현재 매매 지시 없음 — 유지"})

    return items


# ──────────────────────────────────────────────
# 레짐 판정 메인
# ──────────────────────────────────────────────

def run_regime() -> dict:
    """
    전체 레짐 판정을 실행하고 결과 딕셔너리를 반환.
    결과는 regime_log 테이블에도 저장된다.

    Returns:
        {
            "date": str,
            "priority": int,
            "label": str,
            "active_rule": str,
            "qqq_mdd": float,
            "vix": float,
            "macro_light": str,
            "action_items": list,
            "hysteresis": dict,
            ...
        }
    """
    today = date.today().isoformat()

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
    fear_greed = _get("FEAR_GREED")
    usdkrw_z   = _get("USDKRW_ZSCORE")
    qqq_mdd    = _calc_qqq_mdd()

    sma_info   = _get_qqq_sma()
    sma20_st   = sma_info.get("status", "데이터 없음")
    sma60_st   = "데이터 없음"  # 60일선은 sma.py 확장 시 추가

    # ── 거시 신호등 ────────────────────────────
    macro_light = _judge_macro_light(hy, sahm)

    # ── 히스테리시스 판정 ──────────────────────
    hysteresis = {}
    for ind in BUFFER_INDICATORS:
        kw  = ind["keyword"]
        val = _get(kw)
        if val is not None:
            hysteresis[kw] = _judge_hysteresis(
                kw, val, ind["direction"], ind["tiers"]
            )
        else:
            hysteresis[kw] = "INACTIVE"

    # ── 0~4순위 룰 판정 ────────────────────────
    priority  = 4
    label     = "🟢 평시 순항"
    active_rule = "4순위 — 평시 유지 (승자독식 보급)"

    # 0순위: QQQ MDD -10% 돌파
    if qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level1"]:
        priority = 0
        label = "🟡 경계 — Level 1"
        active_rule = f"0순위 — QQQ MDD {qqq_mdd*100:.1f}% (Level 1 발동)"

    # 1순위: QQQ MDD -20% 돌파
    if qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level2"]:
        priority = 1
        label = "🔴 태풍 — Level 2"
        active_rule = f"1순위 — QQQ MDD {qqq_mdd*100:.1f}% (Level 2 딥바이)"

    # 2순위: QQQ MDD -30% 돌파
    if qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level3"]:
        priority = 2
        label = "🔴 폭풍 — Level 3"
        active_rule = f"2순위 — QQQ MDD {qqq_mdd*100:.1f}% (Level 3 풀베팅)"

    # 3순위: VIX 급등 or 거시 red
    if priority == 4:
        vix_active = hysteresis.get("VIX") == "ACTIVE"
        if vix_active or macro_light == "red":
            priority = 3
            label = "🟠 주의 — VIX/거시 경보"
            active_rule = "3순위 — VIX 급등 또는 거시 red"

    # ── 현재 보유 비중 ─────────────────────────
    holdings = _get_current_holdings()

    # ── 매매 지시서 ────────────────────────────
    action_items = _build_action_items(priority, qqq_mdd, holdings, macro_light)

    # ── 결과 딕셔너리 ──────────────────────────
    result = {
        "date":             today,
        "priority":         priority,
        "label":            label,
        "active_rule":      active_rule,
        "qqq_mdd":          qqq_mdd,
        "vix":              vix,
        "vix_ma5":          vix_ma5,
        "move":             move,
        "hy_spread":        hy,
        "ig_spread":        ig,
        "sahm":             sahm,
        "real_rate":        real_rate,
        "t10y2y":           t10y2y,
        "tnx":              tnx,
        "skew":             skew,
        "pc_equity":        pc_equity,
        "fear_greed":       fear_greed,
        "usdkrw_zscore":    usdkrw_z,
        "qqq_sma20_status": sma20_st,
        "qqq_sma60_status": sma60_st,
        "macro_light":      macro_light,
        "action_items":     action_items,
        "hysteresis":       hysteresis,
    }

    # ── regime_log 저장 ────────────────────────
    _save_regime_log(result)

    return result


# ──────────────────────────────────────────────
# regime_log 저장
# ──────────────────────────────────────────────

def _save_regime_log(r: dict) -> None:
    """
    regime_log 테이블에 오늘 판정 결과를 저장(UPSERT).

    Args:
        r : run_regime() 반환 딕셔너리
    """
    try:
        con = sqlite3.connect(DB_PATH)
        con.execute("""
            INSERT INTO regime_log (
                date, priority, label, active_rule,
                qqq_mdd, vix, vix_ma5, move,
                hy_spread, ig_spread, sahm, real_rate,
                t10y2y, tnx, skew, pc_equity,
                fear_greed, usdkrw_zscore,
                qqq_sma20_status, qqq_sma60_status,
                macro_light, action_items
            ) VALUES (
                :date, :priority, :label, :active_rule,
                :qqq_mdd, :vix, :vix_ma5, :move,
                :hy_spread, :ig_spread, :sahm, :real_rate,
                :t10y2y, :tnx, :skew, :pc_equity,
                :fear_greed, :usdkrw_zscore,
                :qqq_sma20_status, :qqq_sma60_status,
                :macro_light, :action_items
            )
            ON CONFLICT(date) DO UPDATE SET
                priority=excluded.priority,
                label=excluded.label,
                active_rule=excluded.active_rule,
                qqq_mdd=excluded.qqq_mdd,
                vix=excluded.vix,
                macro_light=excluded.macro_light,
                action_items=excluded.action_items
        """, {**r, "action_items": json.dumps(r["action_items"], ensure_ascii=False)})
        con.commit()
        con.close()
    except Exception as e:
        print(f"[regime] regime_log 저장 실패: {e}")


# ──────────────────────────────────────────────
# 단독 실행 테스트
# ──────────────────────────────────────────────

if __name__ == "__main__":
    result = run_regime()
    print(f"\n{'='*50}")
    print(f"  {result['label']}")
    print(f"  {result['active_rule']}")
    print(f"{'='*50}")
    print(f"  QQQ MDD   : {result['qqq_mdd']}")
    print(f"  VIX       : {result['vix']}")
    print(f"  거시신호등 : {result['macro_light']}")
    print(f"\n[매매 지시서]")
    for item in result["action_items"]:
        print(f"  {item}")
    print(f"\n[히스테리시스]")
    for k, v in result["hysteresis"].items():
        if v == "ACTIVE":
            print(f"  ⚠️  {k}: {v}")