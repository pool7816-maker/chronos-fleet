# ══════════════════════════════════════════════════════════════════════
# backtest_type2_operational.py — P4: 운영 라벨 그대로 + daily MDD 백테
#
# §46 시장 1층 근사(QQQ/SPY 분위수·월말 MDD)와 달리, **운영 _type2_lead 라벨 그대로**
# (bubble_z 집중 + SOXX/SPY 피로 + 실물 capex 2층 + QQQ/SPY 30d) 재현하고 **일간 QQQ
# 경로의 진짜 forward MDD**로 평가. capex 는 발표지연(point-in-time lag) 적용.
#
# ⚠️ 정직: BUBBLE_Z 합성치 이력은 **실제 DB 길이대로** 판정(backfill_bubble_5y 는 컴포넌트만
#    채우고 합성치는 매일 forward 만 쌓임 → 현재 ~수개월일 수 있음). 운영 표본 < MIN_MONTHS 면
#    '검정 불가'로 내림(하드코딩 가정 금지). capex(A679)도 이력 제한. DB(BUBBLE_Z·CAPEX) +
#    yfinance 일간가 필요 — 로컬 실행.
#
# 사용: python -X utf8 backtest_type2_operational.py
# ══════════════════════════════════════════════════════════════════════

import sys

FWD_MONTHS = 2
EVENT_MDD = -10.0
CAPEX_LAG_DAYS = 150     # BEA 분기 발표지연 ≈ 분기말+1분기 → point-in-time 가드
MIN_MONTHS = 24          # 운영 표본 < 24개월이면 '검정 불가'(통계 의미 없음)


def asof(series: list[tuple], target: str, lag_days: int = 0):
    """[(date,val)] 시간오름차순에서 target−lag_days 이하 최신 값. 없으면 None."""
    from datetime import date as _d, timedelta
    try:
        cut = (_d.fromisoformat(target[:10]) - timedelta(days=lag_days)).isoformat()
    except (ValueError, TypeError):
        return None
    out = None
    for dt, v in series:
        if dt[:10] <= cut:
            out = v
        else:
            break
    return out


def daily_forward_mdd(dates: list[str], px: dict, anchor: str, horizon_td: int):
    """anchor(날짜) 종가 대비 향후 horizon_td 거래일 **일간 최저** 드로다운(%).
    일중 아닌 일간 종가 경로 — 월말종가 근사보다 강함(진짜 경로 최저)."""
    try:
        i = dates.index(anchor)
    except ValueError:
        return None
    fwd = dates[i + 1:i + 1 + horizon_td]
    if not fwd or px[anchor] == 0:
        return None
    return round((min(px[d] for d in fwd) / px[anchor] - 1) * 100, 2)


def month_change_pct(monthly: list[tuple], i: int, k: int):
    """월말 [(ym,val)] 에서 monthly[i] vs monthly[i-k] 변화율(%)."""
    if i - k < 0 or monthly[i - k][1] == 0:
        return None
    return round((monthly[i][1] / monthly[i - k][1] - 1) * 100, 2)


def evaluate(rows: list[tuple], event_mdd: float = EVENT_MDD):
    rows = [(s, m) for s, m in rows if m is not None]
    n = len(rows)
    base_ev = sum(1 for _, m in rows if m <= event_mdd)
    base = base_ev / n if n else None
    out = {"base_rate": round(base, 3) if base else None, "base_n": n, "signals": {}}
    for sig in ("관찰", "경계"):
        sub = [m for s, m in rows if s == sig]
        if not sub:
            out["signals"][sig] = {"n": 0}
            continue
        ev = sum(1 for m in sub if m <= event_mdd)
        rate = ev / len(sub)
        out["signals"][sig] = {
            "n": len(sub), "events": ev, "event_rate": round(rate, 3),
            "avg_fwd_mdd": round(sum(sub) / len(sub), 2), "worst": round(min(sub), 2),
            "lift": round(rate / base, 2) if base else None}
    return out


def _fetch_daily(ticker: str) -> dict:
    import yfinance as yf
    h = yf.Ticker(ticker).history(period="max")["Close"].dropna()
    h.index = h.index.normalize().tz_localize(None)
    return {d.strftime("%Y-%m-%d"): float(v) for d, v in h.items()}


def _db_series(keyword: str) -> list[tuple]:
    """market_indicators 의 (date,value) 시간오름차순."""
    from database import get_connection
    con = get_connection()
    try:
        rows = con.execute(
            "SELECT date, value FROM market_indicators WHERE keyword=? AND value IS NOT NULL "
            "ORDER BY date ASC", (keyword,)).fetchall()
    finally:
        con.close()
    return [(r[0], float(r[1])) for r in rows]


def _monthly_last(daily: dict) -> dict:
    m = {}
    for d in sorted(daily):
        m[d[:7]] = (d, daily[d])      # (실제 월말일, 값)
    return m


def main(argv: list[str]) -> int:
    print("═" * 70)
    print("  P4 — Type 2 운영 라벨 그대로 + daily MDD 백테")
    print("═" * 70)
    try:
        from analyzers.liquidity_capex import _label_semi, _label_capex, _type2_lead
        qqq = _fetch_daily("QQQ")
        spy = _fetch_daily("SPY")
        soxx = _fetch_daily("SOXX")
        bz = _db_series("BUBBLE_Z")
        capex = _db_series("CAPEX_INFO_EQUIP_SW_YOY")
    except Exception as e:
        print(f"  ❌ 데이터 로드 실패: {e}")
        return 1
    if not bz:
        print("  ⚠️ DB 에 BUBBLE_Z 이력 없음 — backfill_bubble_5y 먼저 실행 필요.")
        return 0
    print(f"  bubble_z 이력: {len(bz)} ({bz[0][0]} ~ {bz[-1][0]})")
    print(f"  capex 이력: {len(capex)}  ·  일간 QQQ: {len(qqq)}")

    qdates = sorted(qqq)
    qspy_m = _monthly_last({d: qqq[d] / spy[d] for d in set(qqq) & set(spy)})
    soxx_spy_m = _monthly_last({d: soxx[d] / spy[d] for d in set(soxx) & set(spy)})
    months = sorted(set(qspy_m) & set(soxx_spy_m))
    sx_list = [(mo, soxx_spy_m[mo][1]) for mo in months]

    bz_start = bz[0][0][:7]
    rows, counts = [], {"없음": 0, "관찰": 0, "경계": 0}
    horizon_td = FWD_MONTHS * 21
    for i, mo in enumerate(months):
        if mo < bz_start:
            continue
        anchor_date = qspy_m[mo][0]
        c3 = month_change_pct(sx_list, i, 3)
        c6 = month_change_pct(sx_list, i, 6)
        # QQQ/SPY 30거래일 변화(qqq_spy_30d) — 가격에서 직접
        try:
            ai = qdates.index(anchor_date)
            qs_now = qqq[anchor_date] / spy[anchor_date]
            d30 = qdates[ai - 30]
            qs_30 = qqq[d30] / spy[d30] if d30 in spy else None
            qqq_spy_30d = round((qs_now / qs_30 - 1) * 100, 2) if qs_30 else None
        except (ValueError, IndexError, KeyError):
            qqq_spy_30d = None
        bubble_z = asof(bz, anchor_date)
        cx_yoy = asof(capex, anchor_date, lag_days=CAPEX_LAG_DAYS)
        cap_l, _ = _label_capex(cx_yoy, None)
        sig, _ = _type2_lead(_label_semi(c3, c6), cap_l, bubble_z, qqq_spy_30d)
        counts[sig] += 1
        rows.append((sig, daily_forward_mdd(qdates, qqq, anchor_date, horizon_td)))

    n_sample = sum(counts.values())
    print(f"\n  운영 라벨 표본(bubble_z 가용 월): {n_sample}")
    print(f"  신호 분포: 없음 {counts['없음']} / 관찰 {counts['관찰']} / 경계 {counts['경계']}")

    # 검정 불가 게이트 — 실제 이력 기준(하드코딩 '~5년' 폐기, 정직)
    if n_sample < MIN_MONTHS:
        print(f"\n  ⚠️ **검정 불가** — 운영 표본 {n_sample}개월 < 최소 {MIN_MONTHS} "
              f"(BUBBLE_Z 이력 {bz[0][0]}~{bz[-1][0]}, {len(bz)}점뿐).")
        print(f"    → backfill_bubble_5y.py 실행 + BUBBLE_Z 합성치 다년 축적 후 재실행 필요.")
        print(f"    (현재 최선 증거는 시장 1층 근사 백테 backtest_type2_monitor.py)")
        return 0

    res = evaluate(rows)
    print(f"  기준선: 향후 {FWD_MONTHS}개월 일간 QQQ MDD ≤ {EVENT_MDD}% "
          f"사건률 {res['base_rate']} (n={res['base_n']})")
    print(f"\n  [신호별 — 사건률 / 평균 향후MDD / 최악 / lift]")
    for sig in ("관찰", "경계"):
        s = res["signals"][sig]
        if s.get("n"):
            print(f"   {sig}: n={s['n']} (ev{s['events']}) · 사건률 {s['event_rate']} · "
                  f"평균MDD {s['avg_fwd_mdd']}% · 최악 {s['worst']}% · **lift {s['lift']}**")
        else:
            print(f"   {sig}: 표본 없음")
    print(f"\n  ※ BUBBLE_Z 이력 {len(bz)}점({bz[0][0]}~{bz[-1][0]}) — 사건 소수면 사례연구로 읽을 것.")
    print(f"    (정보성 — 룰화 전까지 매매 격발 미연결)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
