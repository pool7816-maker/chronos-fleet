# ══════════════════════════════════════════════════════════════════════
# backtest_systemic_stress.py — Phase 22-A-② STLFSI4 시스템 리스크 확증 백테
#
# 목적: 가격 기반 Crisis Type 1(Systemic: SPY+IWM 52주 MDD 동반 <-10%) 구간을
#       STLFSI4(금융스트레스)가 얼마나 확증하는지 + STLFSI4 스파이크가 가격
#       위기를 선행하는지(vs 오격발) 다년 표본으로 측정 → 확증 임계 calibrate.
#
# 측정 (임계 +0.5/+1.0/+1.5 별):
#   ① 확증율: 가격 Type1 일(day) 중 STLFSI4 ≥ 임계 비율 (높을수록 신뢰).
#   ② 선행 가용율: Type1 에피소드 시작 시점에 이미 STLFSI4 ≥ 임계였던 비율
#      (조기경보가 미리 떠 있었나).
#   ③ 스트레스 오격발율: STLFSI4 ≥ 임계 에피소드 중 향후 horizon 내 Type1 이
#      안 온 비율 (선행경보 룰의 헛경보 위험).
#
# 사용 (사령관 PC — FRED 키 + 네트워크):
#   python -X utf8 backtest_systemic_stress.py
#
# 룰 미연결 — 순수 분석 (DB 쓰기 0). 임계 확정·룰화는 사령관 검토 후 별도.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys


# ── 순수 계산 (네트워크/DB 무관 — pytest 대상) ─────────────────────────

def rolling_mdd(closes: list[tuple[str, float]], window: int = 252) -> dict:
    """closes=[(date, close)] 오름차순 → {date: mdd}. mdd = close/직전 window
    고점 - 1 (52주 MDD). 라이브 _calc_mdd_52w 와 동일 의미(252거래일)."""
    out = {}
    vals = [c for _, c in closes]
    for i in range(len(closes)):
        peak = max(vals[max(0, i - window + 1):i + 1])
        if peak > 0:
            out[closes[i][0]] = vals[i] / peak - 1
    return out


def is_type1(qqq_mdd, spy_mdd, iwm_mdd, T) -> bool:
    """가격 Crisis Type 1(Systemic) 판정 — regime._classify_crisis_type 와 동일.
    QQQ MDD ≤ trigger AND SPY MDD < type1 AND IWM MDD < type1."""
    if qqq_mdd is None or qqq_mdd > T["qqq_mdd_trigger"]:
        return False
    return (spy_mdd is not None and iwm_mdd is not None
            and spy_mdd < T["type1_spy_mdd"] and iwm_mdd < T["type1_iwm_mdd"])


def as_of(pairs_desc: list[tuple[str, float]], ymd: str):
    """pairs_desc=[(date,val)] 최신순(fetch_observations) → ymd 이하 최신 val."""
    for d, v in pairs_desc:
        if d <= ymd:
            return v
    return None


def confirmation_rate(values: list, thr: float):
    """STLFSI4 값 리스트 → ≥ thr 비율 (%). None 제외."""
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    return round(sum(1 for v in vals if v >= thr) / len(vals) * 100, 1)


def runs_ge(daily: list[tuple[str, float]], thr: float) -> list[tuple[str, str]]:
    """daily=[(date,val)] 오름차순 → val≥thr 연속 구간 [(start,end)]."""
    runs, in_run, start, prev = [], False, None, None
    for d, v in daily:
        hot = v is not None and v >= thr
        if hot and not in_run:
            in_run, start = True, d
        elif not hot and in_run:
            in_run = False
            runs.append((start, prev))
        prev = d
    if in_run:
        runs.append((start, prev))
    return runs


def episode_runs(flags: list[tuple[str, bool]]) -> list[tuple[str, str]]:
    """[(date, bool)] 오름차순 → True 연속 구간 [(start,end)] (Type1 에피소드용)."""
    return runs_ge([(d, 1.0 if f else 0.0) for d, f in flags], 1.0)


# ── 실행부 (네트워크 — FRED + yfinance) ─────────────────────────────────

def _yf_closes(ticker: str) -> list[tuple[str, float]]:
    import yfinance as yf
    hist = yf.Ticker(ticker).history(period="max")["Close"].dropna()
    return [(d.strftime("%Y-%m-%d"), float(v)) for d, v in hist.items()]


def main() -> int:
    from collectors.fred import fetch_observations
    from config import CRISIS_TYPE_THRESHOLDS as T, SYSTEMIC_STRESS_THRESHOLDS as S

    print("═" * 70)
    print("  STLFSI4 시스템 리스크 확증 백테 (Phase 22-A-②)")
    print("  가격 Type1(SPY+IWM MDD<-10%) vs 금융스트레스 확증/선행")
    print("═" * 70)

    stl = fetch_observations("STLFSI4", limit=4000)   # 주간, 최신순
    if len(stl) < 100:
        print("❌ STLFSI4 관측 부족 — FRED 키/네트워크 확인")
        return 1
    print(f"  STLFSI4: {len(stl)}주 ({stl[-1][0]} ~ {stl[0][0]})")

    try:
        mdd = {t: rolling_mdd(_yf_closes(t)) for t in ("QQQ", "SPY", "IWM")}
    except Exception as e:
        print(f"❌ 시세 수집 실패 ({e})")
        return 1

    days = sorted(set(mdd["QQQ"]) & set(mdd["SPY"]) & set(mdd["IWM"]))
    rows = []     # (date, is_type1, stlfsi4)
    for d in days:
        t1 = is_type1(mdd["QQQ"][d], mdd["SPY"][d], mdd["IWM"][d], T)
        rows.append((d, t1, as_of(stl, d)))
    print(f"  공통 거래일: {len(rows)} ({days[0]} ~ {days[-1]})")

    type1_stl = [s for _, t1, s in rows if t1 and s is not None]
    t1_eps = episode_runs([(d, t1) for d, t1, _ in rows])
    stl_by_day = {d: s for d, _, s in rows}
    print(f"\n  가격 Type1 일수: {len(type1_stl)} / 에피소드: {len(t1_eps)}회")
    if t1_eps:
        print("  Type1 에피소드(시작~끝, 그날 STLFSI4):")
        for s, e in t1_eps:
            print(f"    {s} ~ {e}  (시작 STLFSI4 {stl_by_day.get(s)})")

    # 임계별 ①확증율 ②선행가용율 ③오격발율
    HORIZON = 60   # 거래일 ~3개월
    print(f"\n{'임계':>6} {'①확증율':>9} {'②선행가용':>10} {'③오격발율':>10}")
    for thr in (S["low"], S["confirm"], 1.5):
        conf = confirmation_rate(type1_stl, thr)
        # ② 에피소드 시작 시점 STLFSI4 ≥ thr 비율
        lead_avail = (round(sum(1 for s, _ in t1_eps
                                if (stl_by_day.get(s) or -9) >= thr)
                            / len(t1_eps) * 100, 1) if t1_eps else None)
        # ③ STLFSI4 ≥ thr 에피소드 중 horizon 내 Type1 미발생 비율
        stl_eps = runs_ge([(d, s) for d, _, s in rows], thr)
        false_n = 0
        for s, _e in stl_eps:
            i0 = days.index(s)
            window = rows[i0:i0 + HORIZON]
            if not any(t1 for _, t1, _ in window):
                false_n += 1
        false_rate = round(false_n / len(stl_eps) * 100, 1) if stl_eps else None
        c = f"{conf}%" if conf is not None else "—"
        la = f"{lead_avail}%" if lead_avail is not None else "—"
        fr = f"{false_rate}%" if false_rate is not None else "—"
        print(f"{thr:>6} {c:>9} {la:>10} {fr:>10}  (스트레스 에피 {len(stl_eps)}회)")

    print("\n── 해석 ──")
    print("  ①확증율↑ = 가격 Type1 때 STLFSI4 신뢰. ②선행가용↑ = 조기경보 유효.")
    print("  ③오격발율↑ = 선행경보 룰(b) 헛경보 위험. 임계↑일수록 ①↓③↓ 절충.")
    print("  → 확증용(Type1 보강)은 ①·② 보는 낮은 임계, 선행경보(Layer0)는 ③ 낮은")
    print("     높은 임계가 유리. 표 보고 confirm 임계 확정 + 룰화(b/a) 결정.")
    print("\n※ 룰 미연결 분석 — 채택은 사령관 검토 후 별도 Phase(22-A-③).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
