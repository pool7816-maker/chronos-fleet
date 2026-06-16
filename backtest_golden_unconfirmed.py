# ══════════════════════════════════════════════════════════════════════
# backtest_golden_unconfirmed.py — Phase 22-A-③(a) 검증 백테
#
# 질문: 골든 시그널(본대 가속) 적격일 — VIX<26 AND QQQ 52주 MDD<-10% AND
#       가격 Type1(SPY+IWM MDD<-10%) — 을 STLFSI4 확증(≥+1.0) vs 반증(<+0.5)
#       으로 나누면, 본대 투입의 +60/+120 거래일 전방 수익이 갈리는가?
#
# 가설: 확증군(진성 시스템위기 — 2008/2020) > 반증군(밸류 조정 — 2022형).
#       성립하면 "(a) 확증부재 시 본대 가속 보류"가 정량 정당화.
#       ⚠️ 2020(STLFSI4 후행) 포함 순효과 확인 — 후행 비용 vs 2022 회피 이득.
#
# 사용 (사령관 PC — FRED 키 + 네트워크):
#   python -X utf8 backtest_golden_unconfirmed.py
#
# 룰 미연결 — 순수 분석 (DB 쓰기 0). 채택은 사령관 검토 후 별도(22-A-③).
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import bisect
import sys

# 22-A-② 순수 함수 재사용 (단일 출처)
from backtest_systemic_stress import rolling_mdd, is_type1, as_of, episode_runs


# ── 순수 계산 (네트워크/DB 무관 — pytest 대상) ─────────────────────────

def forward_return(closes: list[tuple[str, float]], start_date: str,
                   n: int) -> float | None:
    """closes=[(date,close)] 오름차순. start_date 이후(포함) 첫 거래일 대비
    +n 거래일 수익률(%). 범위 밖이면 None."""
    dates = [d for d, _ in closes]
    i = bisect.bisect_left(dates, start_date)
    if i >= len(closes) or i + n >= len(closes):
        return None
    base = closes[i][1]
    fwd = closes[i + n][1]
    return round((fwd / base - 1) * 100, 2) if base else None


def eligible(vix, qqq_mdd, type1: bool, vix_max: float, mdd_max: float) -> bool:
    """골든 시그널 적격 = VIX<vix_max AND QQQ MDD<mdd_max AND 가격 Type1."""
    if vix is None or qqq_mdd is None:
        return False
    return vix < vix_max and qqq_mdd < mdd_max and type1


def summarize(vals: list[float]) -> dict:
    """전방 수익 요약 — 표본수/승률/평균/중앙."""
    vals = [v for v in vals if v is not None]
    if not vals:
        return {"n": 0}
    s = sorted(vals)
    mid = len(s) // 2
    median = s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2
    return {"n": len(vals),
            "win": round(sum(1 for v in vals if v > 0) / len(vals) * 100, 1),
            "avg": round(sum(vals) / len(vals), 2),
            "median": round(median, 2)}


# ── 실행부 (네트워크 — FRED + yfinance) ─────────────────────────────────

def _yf_closes(ticker: str) -> list[tuple[str, float]]:
    import yfinance as yf
    hist = yf.Ticker(ticker).history(period="max")["Close"].dropna()
    return [(d.strftime("%Y-%m-%d"), float(v)) for d, v in hist.items()]


def main() -> int:
    from collectors.fred import fetch_observations
    from config import (CRISIS_TYPE_THRESHOLDS as T,
                        SYSTEMIC_STRESS_THRESHOLDS as S, GOLDEN_SIGNAL as G)

    print("═" * 70)
    print("  골든 시그널 확증부재 검증 백테 (Phase 22-A-③a)")
    print("  적격일(VIX<26+QQQ MDD<-10%+Type1) STLFSI4 확증 vs 반증 → 전방수익")
    print("═" * 70)

    stl = fetch_observations("STLFSI4", limit=4000)
    if len(stl) < 100:
        print("❌ STLFSI4 부족 — FRED 키/네트워크 확인")
        return 1
    try:
        qqq = _yf_closes("QQQ")
        mdd = {"QQQ": rolling_mdd(qqq),
               "SPY": rolling_mdd(_yf_closes("SPY")),
               "IWM": rolling_mdd(_yf_closes("IWM"))}
        vix = dict(_yf_closes("^VIX"))
    except Exception as e:
        print(f"❌ 시세 실패 ({e})")
        return 1

    days = sorted(set(mdd["QQQ"]) & set(mdd["SPY"]) & set(mdd["IWM"]) & set(vix))
    flags = []
    for d in days:
        t1 = is_type1(mdd["QQQ"][d], mdd["SPY"][d], mdd["IWM"][d], T)
        flags.append((d, eligible(vix.get(d), mdd["QQQ"][d], t1,
                                  G["vix_max"], G["mdd_max"])))
    eps = episode_runs(flags)
    print(f"\n  골든 적격 에피소드: {len(eps)}회 (공통 {days[0]}~{days[-1]})")

    conf, unconf, mid = [], [], []   # 에피소드 시작 (date, stl, fwd60, fwd120)
    print(f"\n{'시작':12s} {'STLFSI4':>8s} {'+60d':>8s} {'+120d':>8s}  군")
    for s, _e in eps:
        sv = as_of(stl, s)
        f60 = forward_return(qqq, s, 60)
        f120 = forward_return(qqq, s, 120)
        if sv is None:
            grp = "?"
        elif sv >= S["confirm"]:
            grp = "확증"; conf.append((f60, f120))
        elif sv < S["low"]:
            grp = "반증"; unconf.append((f60, f120))
        else:
            grp = "중간"; mid.append((f60, f120))
        _sv = f"{sv:+.2f}" if sv is not None else "—"
        _f6 = f"{f60:+.1f}%" if f60 is not None else "—"
        _f12 = f"{f120:+.1f}%" if f120 is not None else "—"
        print(f"{s:12s} {_sv:>8s} {_f6:>8s} {_f12:>8s}  {grp}")

    print("\n── 군별 전방수익 (QQQ, 딥바이 기초) ──")
    for name, grp in [("확증 (STLFSI4≥+1.0)", conf),
                      ("반증 (STLFSI4<+0.5)", unconf),
                      ("중간 (0.5~1.0)", mid)]:
        s60 = summarize([x[0] for x in grp])
        s120 = summarize([x[1] for x in grp])
        if s60.get("n"):
            print(f"{name}: n={s60['n']} | +60d 승률 {s60['win']}% "
                  f"평균 {s60['avg']:+.2f}% 중앙 {s60['median']:+.2f}% | "
                  f"+120d 평균 {s120.get('avg', 0):+.2f}%")
        else:
            print(f"{name}: 표본 없음")

    # 판정
    c60, u60 = summarize([x[0] for x in conf]), summarize([x[0] for x in unconf])
    print("\n── 판정 ──")
    if c60.get("n") and u60.get("n"):
        gap = c60["avg"] - u60["avg"]
        verdict = ("✅ 확증군 본대 투입 우위 — (a) 확증부재 보류 정당화"
                   if gap > 0 else
                   "⏸️ 확증군 우위 불명확 — (a) 보류 효과 재검 (표본/임계)")
        print(f"  +60d 평균 격차(확증−반증): {gap:+.2f}%p → {verdict}")
        print(f"  (반증군이 음(-)/저조일수록 2022형 조기투입 회피 이득 큼)")
    else:
        print("  표본 부족 — 한쪽 군 비어 비교 불가")
    print("\n※ 룰 미연결 분석 — 채택은 사령관 검토 후 별도(22-A-③ 구현).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
