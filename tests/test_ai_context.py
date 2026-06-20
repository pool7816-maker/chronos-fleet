# ══════════════════════════════════════════════════════════════════════
# tests/test_ai_context.py — H: AI/UI 숫자 경계 공통화 (순수 함수)
#
# None/NaN/inf 를 직접 포맷하지 않고, yfinance 마지막 종가는 dropna+nan 가드.
# 컨텍스트 생성이 전 숫자 None/NaN 이어도 예외 없이 성공해야 한다.
# ══════════════════════════════════════════════════════════════════════

import math

from analyzers.ai_context import (
    finite_or_none, fmt_number, format_etf_perf, safe_last_close,
)


# ── finite_or_none ──────────────────────────────────────────────
def test_finite_or_none():
    assert finite_or_none(3.14) == 3.14
    assert finite_or_none(0) == 0.0
    assert finite_or_none(None) is None
    assert finite_or_none(float("nan")) is None
    assert finite_or_none(float("inf")) is None
    assert finite_or_none("abc") is None
    assert finite_or_none("12.5") == 12.5      # 숫자 문자열은 허용


# ── fmt_number: None/NaN/inf 무예외 ─────────────────────────────
def test_fmt_number_safe():
    assert fmt_number(3.14159, ".1f", "%") == "3.1%"
    assert fmt_number(-2.5, "+.2f", "%") == "-2.50%"
    assert fmt_number(None, ".1f", "%") == "N/A"
    assert fmt_number(float("nan"), ".2f") == "N/A"
    assert fmt_number(float("inf"), ".2f") == "N/A"
    assert fmt_number(None, ".1f", "%", default="—") == "—"
    # 0 은 결측이 아님 — 정상 포맷
    assert fmt_number(0, ".2f", "%") == "0.00%"


# ── format_etf_perf: 전 값 None 이어도 생성 성공(N/A) ───────────
def test_format_etf_perf_handles_none():
    assert format_etf_perf("QLD", {"ret_1m": 2.5, "mdd_52w": -10.0}) == \
        "- QLD: 1M 2.5% / MDD -10.0%"
    line = format_etf_perf("EDV", {"ret_1m": None, "mdd_52w": float("nan")})
    assert "N/A" in line and line.startswith("- EDV:")     # 크래시 없이 N/A
    assert format_etf_perf("X", None).startswith("- X:")   # row None 도 안전


# ── safe_last_close: dropna + nan 가드 (yfinance monkeypatch) ───
def test_safe_last_close_drops_nan(monkeypatch):
    import sys, types
    import pandas as pd

    class _FakeTicker:
        def __init__(self, sym): pass
        def history(self, period="5d"):
            idx = pd.to_datetime(["2026-06-17", "2026-06-18", "2026-06-19"])
            # 마지막 종가가 NaN — dropna 후 직전 유효값(2026-06-18, 200) 사용해야
            return pd.DataFrame({"Close": [180.0, 200.0, float("nan")]}, index=idx)

    monkeypatch.setitem(sys.modules, "yfinance",
                        types.SimpleNamespace(Ticker=_FakeTicker))
    px, asof = safe_last_close("ANY")
    assert px == 200.0 and asof == "2026-06-18"


def test_safe_last_close_failure_returns_none(monkeypatch):
    import sys, types
    class _Boom:
        def __init__(self, sym): pass
        def history(self, period="5d"):
            raise RuntimeError("network")
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=_Boom))
    assert safe_last_close("ANY") == (None, None)
