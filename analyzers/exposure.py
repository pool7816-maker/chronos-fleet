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

from database import get_connection
from config import EXPOSURE_FACTORS


def _load_latest_weights() -> tuple[dict, str | None]:
    """portfolio_daily_state 최신일 비중 {ticker: weight_pct} + 기준일."""
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT ticker, weight_pct FROM portfolio_daily_state
            WHERE date = (SELECT MAX(date) FROM portfolio_daily_state)
              AND weight_pct IS NOT NULL
        """).fetchall()
        d = con.execute(
            "SELECT MAX(date) FROM portfolio_daily_state").fetchone()
    except Exception:
        return {}, None
    finally:
        con.close()
    return {t: w for t, w in rows}, (d[0] if d else None)


def compute_exposure(weights: dict | None = None) -> dict:
    """실질 노출 합산 — weights 미지정 시 최신 함대 비중 사용.

    Returns:
        {"available": bool, "asof": str|None,
         "equity_beta": float,   # Σ(w×β) — 실질 주식시장 노출 배수
         "gross": float,         # Σ(w×gross) — 총노출 (레버리지 합)
         "duration_yr": float,   # Σ(w×dur) — 포트 듀레이션 기여 (년)
         "gold_pct": float, "trend_pct": float, "cash_pct": float,
         "unknown_tickers": [..] # _DEFAULT 폴백 적용된 티커 (위성 등)
        }
    """
    asof = None
    if weights is None:
        weights, asof = _load_latest_weights()
    if not weights:
        return {"available": False, "reason": "portfolio_daily_state 비중 없음"}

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

    return {
        "available": True,
        "asof": asof,
        "equity_beta": round(out["equity_beta"], 2),
        "gross":       round(out["gross"], 2),
        "duration_yr": round(out["duration_yr"], 1),
        "gold_pct":    round(out["gold_pct"], 1),
        "trend_pct":   round(out["trend_pct"], 1),
        "cash_pct":    round(out["cash_pct"], 1),
        "unknown_tickers": unknown,
    }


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
