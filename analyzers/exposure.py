# ══════════════════════════════════════════════════════════════════════
# analyzers/exposure.py — Phase 19-② 실질 위험노출 (v2026.06.12)
#
# "명목 비중 100%"가 숨기는 레버리지·듀레이션·성격 중첩을 가시화.
# 실질 주식β = Σ(비중 × 자산별 β 팩터) 등 — config.EXPOSURE_FACTORS
# 정적 추정치 기반 (⚠️ 모델 가정 — 격발 룰 미연결, 표시 전용).
#
# 사용법:
#   from analyzers.exposure import compute_exposure, fx_zone
#   exp = compute_exposure()          # 최신 portfolio_daily_state 비중
#
# DB 읽기 전용. 외부 API 무관 → pytest 가능.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

from database import get_connection, kst_today
from config import EXPOSURE_FACTORS


def _load_latest_market_values() -> tuple[dict, str | None]:
    """권위 스냅샷 평가액 {ticker: mv_usd} + 기준일.

    Phase E 불변식2: portfolio_daily_state MAX(date) 직접 조회 폐기 →
    load_authoritative_portfolio_snapshot 의 daily_rows(전량 매도 시 빈 결과).
    """
    from database import load_authoritative_portfolio_snapshot
    try:
        auth = load_authoritative_portfolio_snapshot()
    except Exception:
        return {}, None
    if not auth.get("found"):
        return {}, None
    mv = {r["ticker"]: float(r["market_value_usd"])
          for r in auth.get("daily_rows", [])
          if r.get("market_value_usd") is not None}
    return mv, auth.get("date")


def _load_cash_usd() -> float | None:
    """달러현금(trades CASH 순잔고, USD) — SGOV 통합 풀의 달러현금과 동일 산식.

    정상 0달러(조회 성공·행 없음)는 0.0을 반환하고, DB 조회 오류는 None을 반환한다.
    """
    con = None
    try:
        con = get_connection()
        row = con.execute("""
            SELECT SUM(CASE WHEN action='BUY' THEN quantity ELSE -quantity END)
            FROM trades WHERE ticker='CASH' AND date <= ?
        """, (kst_today().isoformat(),)).fetchone()
        # R1b(2026-07-05): max(…,0) 클램프 제거 — 미수(음수 현금)를 0으로
        # 올리면 실질 탄약이 과대 표시(공격 여력 과대평가 방향 왜곡).
        return float(row[0] or 0.0)
    except Exception:
        return None
    finally:
        if con is not None:
            con.close()


def compute_exposure(weights: dict | None = None,
                      cash_pct: float | None = None) -> dict:
    """실질 노출 합산 — weights 미지정 시 최신 함대 평가액 + 달러현금 사용.

    v2026.06.12 보강: 달러현금(trades CASH)을 분모와 탄약에 포함 —
    전체 자금 기준 비중으로 환산 (자산 노출은 현금만큼 희석).
    weights 직접 주입 시(테스트) cash_pct 로 현금 비중(%)을 더할 수 있다.

    Returns:
        {"available": bool, "asof": str|None,
         "equity_beta": float,   # Σ(w×β) — 실질 주식시장 노출 배수
         "gross": float,         # Σ(w×gross) — 총노출 (레버리지 합)
         "duration_yr": float,   # Σ(w×dur) — 포트 듀레이션 기여 (년)
         "gold_pct": float, "trend_pct": float,
         "cash_pct": float,      # 탄약 = SGOV + 달러현금
         "cash_usd": float|None, # 달러현금 잔고 (DB 경로일 때)
         "unknown_tickers": [..] # _DEFAULT 폴백 적용된 티커 (위성 등)
        }
    """
    asof = None
    cash_usd = None
    if weights is None:
        mvs, asof = _load_latest_market_values()
        if not mvs:
            return {"available": False,
                    "reason": "portfolio_daily_state 평가액 없음"}
        cash_usd = _load_cash_usd()
        if cash_usd is None:
            return {"available": False, "asof": asof,
                    "reason": "현금 원장 조회 오류 — 정상 0달러와 구분",
                    "cash_status": "UNAVAILABLE", "cash_usd": None}
        total = sum(mvs.values()) + cash_usd
        if total <= 0:
            return {"available": False, "reason": "총 평가액 0"}
        weights = {t: mv / total * 100 for t, mv in mvs.items()}
        cash_pct = cash_usd / total * 100
    if not weights:
        return {"available": False, "reason": "비중 없음"}

    out = {"equity_beta": 0.0, "gross": 0.0, "duration_yr": 0.0,
           "gold_pct": 0.0, "trend_pct": 0.0, "cash_pct": 0.0}
    unknown = []
    for ticker, w_pct in weights.items():
        if w_pct is None:
            continue
        w = w_pct / 100.0
        f = EXPOSURE_FACTORS.get(ticker)
        if f is None:
            f = EXPOSURE_FACTORS["_DEFAULT"]
            unknown.append(ticker)
        out["equity_beta"] += w * f["beta"]
        out["gross"]       += w * f["gross"]
        out["duration_yr"] += w * f["dur"]
        out["gold_pct"]    += w * f["gold"] * 100
        out["trend_pct"]   += w * f["trend"] * 100
        out["cash_pct"]    += w * f["cash"] * 100

    # 달러현금 — 탄약에 합산 (SGOV 팩터분 + 현금 잔고)
    if cash_pct:
        out["cash_pct"] += cash_pct

    return {
        "available": True,
        "asof": asof,
        "equity_beta": round(out["equity_beta"], 2),
        "gross":       round(out["gross"], 2),
        "duration_yr": round(out["duration_yr"], 1),
        "gold_pct":    round(out["gold_pct"], 1),
        "trend_pct":   round(out["trend_pct"], 1),
        "cash_pct":    round(out["cash_pct"], 1),
        "cash_usd":    round(cash_usd, 2) if cash_usd is not None else None,
        "unknown_tickers": unknown,
    }


def ammo_floor_verdict(cash_pct: float | None, qqq_mdd: float | None,
                       gear_state: str | None) -> dict | None:
    """P29-K4: 평시 탄약 하한 판정 (정보성 캡션 전용 — 격발 룰 아님).

    평시(qqq_mdd > MDD level1(-10%) AND gear standby)에만 판정.
    딥바이 사다리/기어 사이클 진행 중 탄약 소진은 정상 작동 → 무조건 None.
    qqq_mdd 는 decimal(-0.12 = -12%), cash_pct 는 % 단위 (compute_exposure).
    반환 {"warn": bool, "msg": str} 또는 None(침묵 — 전시/판정 불가).
    """
    from config import AMMO_FLOOR, MDD_LEVELS
    if cash_pct is None or qqq_mdd is None:
        return None
    if qqq_mdd <= MDD_LEVELS["level1"]:
        return None                      # 전시 — 탄약 투하가 정상
    if (gear_state or "standby") != "standby":
        return None                      # 기어 사이클 진행 중
    floor_pct = AMMO_FLOOR["min_pct"] * 100.0
    if cash_pct >= floor_pct:
        return {"warn": False,
                "msg": f"평시 탄약 {cash_pct:.1f}% ≥ 하한 {floor_pct:.0f}% "
                       f"(§2-B 통합 풀)"}
    msg = (f"🟡 평시 탄약 {cash_pct:.1f}% < {floor_pct:.0f}% — 기동력 저하 "
           f"(§2-B 통합 풀 · 정보성, 격발 아님)")
    if cash_pct < 0:
        msg += " ⚠️ 미수/증거금 상태 (음수 실탄)"
    return {"warn": True, "msg": msg}


def fleet_volatility_63d() -> float | None:
    """함대 63거래일 연율 변동성 (%) — Phase 15 게이팅 재사용. 부족 시 None."""
    try:
        from analyzers.performance import load_fleet_returns, MIN_DAYS
        rets = load_fleet_returns(scope="all", normalize=True)
        if len(rets) < MIN_DAYS["volatility"]:
            return None
        vol = float(rets.tail(63).std()) * (252 ** 0.5) * 100
        return round(vol, 1)
    except Exception:
        return None


# ── Phase 20-③ — 동적 노출 (설계 vs 실현) ──────────────────────────────

def realized_beta_63d() -> dict:
    """함대 실현 β (63거래일, vs SPY) — 정적 EXPOSURE_FACTORS 와 대조용.

    Phase 15 데이터 게이팅 재사용 — 63거래일 미만이면 unavailable.
    """
    try:
        from analyzers.performance import (
            load_fleet_returns, load_benchmark_returns, align, MIN_DAYS,
        )
        df = align(load_fleet_returns(), load_benchmark_returns("SPY"))
        if len(df) < MIN_DAYS["volatility"]:
            return {"available": False, "n_days": len(df)}
        tail = df.tail(63)
        var = float(tail["SPY"].var())
        if not var:
            return {"available": False, "n_days": len(df)}
        beta = float(tail["fleet"].cov(tail["SPY"])) / var
        return {"available": True, "beta": round(beta, 2), "n_days": len(df)}
    except Exception:
        return {"available": False, "n_days": 0}


def defensive_role_drift(threshold: float = 0.6) -> list[dict]:
    """방어자산(KMLM/CTA/EDV)의 최근 63d SPY 상관 — '설계상 방어'와
    '최근 실제 방어'의 구분 (기존 corr_63d 수집 재활용, 신규 수집 0).

    Returns: [{"ticker", "corr", "drift": corr > threshold}]
    """
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT p.ticker, p.corr_63d FROM portfolio_etf p
            WHERE p.ticker IN ('KMLM','CTA','EDV') AND p.corr_63d IS NOT NULL
              AND p.date = (SELECT MAX(date) FROM portfolio_etf
                            WHERE ticker = p.ticker AND corr_63d IS NOT NULL)
        """).fetchall()
    except Exception:
        return []
    finally:
        con.close()
    return [{"ticker": t, "corr": round(float(c), 2),
             "drift": float(c) > threshold} for t, c in rows]


# ── Phase 19-③/⑤c — §5 환율 정책 구간 매핑 (의사결정 보조 라벨) ──────────

def fx_zone(z: float | None) -> tuple[str, str]:
    """USD/KRW z-score → §5 구간 (아이콘, 라벨). 집행 룰 아님 — 표시 전용."""
    if z is None:
        return "⚪", "z 데이터 없음"
    if z <= -2.0:
        return "🟢", f"§5 과강세 구간 (z {z:+.2f}) — 즉시 환전 비중 확대 검토"
    if z <= -1.0:
        return "🟢", f"§5 원화 강세 우위 (z {z:+.2f}) — 환전 유리"
    if z < 1.0:
        return "⚪", f"§5 정상 구간 (z {z:+.2f}) — 기본 집행"
    if z < 1.5:
        return "🟡", f"§5 약세 주의 (z {z:+.2f})"
    if z < 2.0:
        return "🟠", f"§5 분할 환전 구간 (z {z:+.2f})"
    return "🔴", f"§5 과약세 구간 (z {z:+.2f}) — 기존 달러/SGOV 우선, 신규 환전 감속"
