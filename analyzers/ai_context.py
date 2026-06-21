# ══════════════════════════════════════════════════════════════════════
# analyzers/ai_context.py — H: AI/UI 숫자 경계 공통화 (순수 함수 — 단위 테스트 가능)
#
# None/NaN/inf 를 f-string 에 직접 넣어 크래시하던 것을 차단하고, yfinance 마지막
# 종가 로딩(dropna+price_asof)을 한 곳으로 통일한다.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import math


def finite_or_none(v):
    """유한 숫자면 float, 아니면(None/NaN/inf/비수치) None."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def fmt_number(v, spec: str = "", suffix: str = "", default: str = "N/A") -> str:
    """None/NaN/inf 안전 포맷. 유한 숫자만 format(spec)+suffix, 아니면 default.

    예: fmt_number(3.14159, ".1f", "%") -> "3.1%" / fmt_number(None, ".1f", "%") -> "N/A"
    """
    f = finite_or_none(v)
    if f is None:
        return default
    try:
        return format(f, spec) + suffix
    except (ValueError, TypeError):
        return f"{f}{suffix}"


def format_etf_perf(ticker: str, row: dict | None) -> str:
    """ETF 수익률 1줄 컨텍스트 — 값이 None/NaN 이어도 예외 없이 생성(N/A)."""
    row = row or {}
    return (f"- {ticker}: 1M {fmt_number(row.get('ret_1m'), '.1f', '%')} / "
            f"MDD {fmt_number(row.get('mdd_52w'), '.1f', '%')}")


def safe_last_close(ticker: str, period: str = "5d"):
    """yfinance 마지막 **유효** 종가 + 실제 종가일. dropna+nan 가드.

    Returns (price, asof) — 실패 시 (None, None). 04/05/portfolio_state 공용 로더.
    """
    try:
        import yfinance as yf
        hist = yf.Ticker(ticker).history(period=period)
        if not hist.empty:
            closes = hist["Close"].dropna()
            if not closes.empty:
                v = float(closes.iloc[-1])
                if math.isfinite(v) and v > 0:      # S2: 0·음수 차단
                    return v, closes.index[-1].strftime("%Y-%m-%d")
    except Exception:
        pass
    return None, None
