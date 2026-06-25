# ══════════════════════════════════════════════════════════════════════
# backtest_type2_monitor.py — Phase 3: L2 Type 2 선행 모니터 백테 (정보성 검증)
#
# 가설: "반도체 리더십 꺾임(SOXX/SPY 모멘텀↓) + 집중도 고점(QQQ/SPY 분위수)"이
#       QQQ 드로다운을 *선행*하나 — 무작위보다 나은가(lift)? 거짓경보율은?
#
# 가격 기반(SOXX/QQQ/SPY) — 2001~ 장기·수정없음·point-in-time 깨끗. capex 2층(분기·
# 발표지연·짧은 이력)은 장기 백테 부적합이라 제외 — *시장 1층* 핵심 신호만 검증.
# ⚠️ 정보성 — 통과해도 룰화 전까지 매매 격발 미연결(헌법). 사건 희소 → 검정력 한계 정직 보고.
#
# 사용: python -X utf8 backtest_type2_monitor.py
# ══════════════════════════════════════════════════════════════════════

import sys

CONC_HIGH_PCT = 0.80     # QQQ/SPY 24개월 분위수 ≥ 0.80 → 집중 고점
EVENT_MDD = -10.0        # 향후 H개월 QQQ MDD ≤ -10% → 사건
FWD_MONTHS = 2           # 선행 지평(≈ 8주)
CONC_WINDOW = 24         # 집중도 분위수 트레일링(개월)


def pct_change(series: list[float], i: int, k: int):
    """series[i] vs series[i-k] 변화율(%). 범위 밖/0분모 → None."""
    if i - k < 0 or series[i - k] == 0:
        return None
    return round((series[i] / series[i - k] - 1) * 100, 2)


def trailing_pctrank(vals: list[float], i: int, window: int):
    """vals[i] 의 트레일링 window 분위수(0~1). 데이터<2 → None."""
    lo = max(0, i - window + 1)
    w = vals[lo:i + 1]
    if len(w) < 2:
        return None
    cur = vals[i]
    return round(sum(1 for v in w if v <= cur) / len(w), 3)


def forward_mdd(prices: list[float], i: int, horizon: int):
    """prices[i] 기준 향후 horizon 구간 최대 드로다운(%). 데이터 부족 → None."""
    fwd = prices[i + 1:i + 1 + horizon]
    if not fwd or prices[i] == 0:
        return None
    return round((min(fwd) / prices[i] - 1) * 100, 2)


def semi_label(c3, c6):
    """반도체 리더십(1층) — liquidity_capex 와 동일 규약."""
    if c3 is None or c6 is None:
        return "축적중"
    if c3 > 0 and c6 > 0:
        return "강화"
    if c3 < 0 and c6 < 0:
        return "피로"
    return "약화"


def type2_signal(semi, conc_pct):
    """시장 1층 선행경보 — 집중 고점 전제 하 반도체 꺾임 등급."""
    if conc_pct is None or conc_pct < CONC_HIGH_PCT:
        return "없음"
    if semi == "피로":
        return "경계"
    if semi == "약화":
        return "관찰"
    return "없음"


def evaluate(rows: list[tuple], event_mdd: float = EVENT_MDD):
    """rows: [(signal, fwd_mdd), ...] → 신호별 사건률/평균MDD/lift. fwd_mdd None 제외.
    event_mdd: 사건 정의 임계(기본 -10%) — 강건성 스윕에서 가변."""
    rows = [(s, m) for s, m in rows if m is not None]
    base_n = len(rows)
    base_event = sum(1 for _, m in rows if m <= event_mdd)
    base_rate = base_event / base_n if base_n else None
    out = {"base_rate": round(base_rate, 3) if base_rate is not None else None,
           "base_n": base_n, "signals": {}}
    for sig in ("관찰", "경계"):
        sub = [m for s, m in rows if s == sig]
        if not sub:
            out["signals"][sig] = {"n": 0}
            continue
        ev = sum(1 for m in sub if m <= event_mdd)
        rate = ev / len(sub)
        out["signals"][sig] = {
            "n": len(sub), "events": ev, "event_rate": round(rate, 3),
            "avg_fwd_mdd": round(sum(sub) / len(sub), 2),
            "worst": round(min(sub), 2),
            "lift": round(rate / base_rate, 2) if base_rate else None,
        }
    return out


def _fetch_daily(ticker: str) -> dict:
    import yfinance as yf
    h = yf.Ticker(ticker).history(period="max")["Close"].dropna()
    h.index = h.index.normalize().tz_localize(None)
    return {d.strftime("%Y-%m-%d"): float(v) for d, v in h.items()}


def _monthly(daily: dict) -> dict:
    """{date:close} → {YYYY-MM: 월말 close}."""
    m = {}
    for d in sorted(daily):
        m[d[:7]] = daily[d]
    return m


def main(argv: list[str]) -> int:
    print("═" * 70)
    print("  Phase 3 — L2 Type 2 선행 모니터 백테 (시장 1층: 반도체+집중도 → QQQ DD)")
    print("═" * 70)
    try:
        soxx_d = _fetch_daily("SOXX")
        qqq_d = _fetch_daily("QQQ")
        spy_d = _fetch_daily("SPY")
    except Exception as e:
        print(f"  ❌ yfinance 실패: {e}")
        return 1

    soxx_m, qqq_m, spy_m = _monthly(soxx_d), _monthly(qqq_d), _monthly(spy_d)
    months = sorted(set(soxx_m) & set(qqq_m) & set(spy_m))
    print(f"  월 표본: {len(months)} ({months[0]} ~ {months[-1]})")

    soxx_spy = [soxx_m[mo] / spy_m[mo] for mo in months]   # 반도체 리더십 비율
    qqq_spy = [qqq_m[mo] / spy_m[mo] for mo in months]     # 집중도 비율
    qqq_lvl = [qqq_m[mo] for mo in months]

    # 신호(없음/관찰/경계)는 지평·임계 무관 — 1회만 산출
    signals = []
    counts = {"없음": 0, "관찰": 0, "경계": 0}
    for i in range(len(months)):
        c3 = pct_change(soxx_spy, i, 3)
        c6 = pct_change(soxx_spy, i, 6)
        conc = trailing_pctrank(qqq_spy, i, CONC_WINDOW)
        sig = type2_signal(semi_label(c3, c6), conc)
        signals.append(sig)
        counts[sig] += 1
    print(f"  신호 분포: 없음 {counts['없음']} / 관찰 {counts['관찰']} / 경계 {counts['경계']}")

    # ── 강건성 스윕 (지평 × MDD 임계) — 경계 lift 가 스펙 전반 안정적인지 ──
    if "--sweep" in argv:
        horizons, thrs = (1, 2, 3), (-7.0, -10.0, -15.0)
        print("\n  [강건성 스윕 — 경계 lift (괄호=사건수 ev, 검정력 단서)]")
        print("   지평 \\ MDD   " + "   ".join(f"{int(t):>4}%" for t in thrs))
        for H in horizons:
            fm = [forward_mdd(qqq_lvl, i, H) for i in range(len(months))]
            cells = []
            for T in thrs:
                s = evaluate(list(zip(signals, fm)), event_mdd=T)["signals"]["경계"]
                lift = s.get("lift")
                cells.append(f"{(lift if lift is not None else 0):>4} (ev{s.get('events', 0)})")
            print(f"   {H}개월       " + "   ".join(cells))
        print("\n  ※ 전 스펙 lift>1 + ev 충분 → 약하지만 진짜 / 한 스펙만 → 운·취약.")
        print("    (정보성 — 통과해도 룰화 전까지 매매 격발 미연결)")
        return 0

    # ── 단일 스펙 (기본 H=2, MDD≤-10%) ──
    fm = [forward_mdd(qqq_lvl, i, FWD_MONTHS) for i in range(len(months))]
    res = evaluate(list(zip(signals, fm)))
    print(f"\n  기준선(무조건): 향후 {FWD_MONTHS}개월 QQQ MDD ≤ {EVENT_MDD}% 사건률 "
          f"= {res['base_rate']} (n={res['base_n']})")
    print(f"\n  [신호별 — 사건률 / 평균 향후MDD / 최악 / lift(=사건률/기준선)]")
    for sig in ("관찰", "경계"):
        s = res["signals"][sig]
        if s.get("n"):
            print(f"   {sig}: n={s['n']} · 사건률 {s['event_rate']} · "
                  f"평균MDD {s['avg_fwd_mdd']}% · 최악 {s['worst']}% · **lift {s['lift']}**")
        else:
            print(f"   {sig}: 표본 없음")
    print(f"\n  ※ lift>1 = 무작위보다 드로다운 선행. 단 n 작으면 검정력 낮음 — 정직 판단.")
    print(f"    (정보성 — 통과해도 룰화 전까지 매매 격발 미연결)  · 강건성: --sweep")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
