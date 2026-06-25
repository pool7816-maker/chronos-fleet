# ══════════════════════════════════════════════════════════════════════
# backtest_move_proxy.py — M2: ^MOVE 프록시(^TNX 실현변동성) 보정 + 즉시 백테
#
# ^MOVE(ICE 독점·yfinance 불안정) 대체 추정치 검증. 라이브(yfinance) — 로컬 실행.
#   프록시 = ^TNX(10Y 금리) 일간 변화의 21일 실현변동성(연율, bp).
#   보정    = 겹치는 과거 구간에서 MOVE ≈ a + b·프록시 (OLS).
#   백테    = 임계(105/115/130) 추종도 + 에피소드(2020/2022/2023) 최대치 대조.
#
# 순수 계산부(realized_vol_bp/ols/threshold_agreement)는 헤르메틱 테스트.
# ⚠️ 정보성 검증 — 통과해도 폴백(M3) 적용 전까지 매매 격발에 안 씀(헌법).
#
# 사용: python -X utf8 backtest_move_proxy.py
# ══════════════════════════════════════════════════════════════════════

import sys

PROXY_WINDOW = 21          # 실현변동성 윈도우(거래일 ≈ 1개월, MOVE 만기와 정합)
TRADING_DAYS = 252


def realized_vol_bp(yields_pct: list[float], window: int = PROXY_WINDOW) -> list[float]:
    """일간 금리(%) 시계열(시간 오름차순) → 일간 bp 변화의 window일 실현변동성(연율, bp).

    반환은 yields_pct[window:] 날짜에 정렬. (TNX 4.38→4.40 = 0.02% = 2bp)
    """
    chg = [(yields_pct[i] - yields_pct[i - 1]) * 100.0
           for i in range(1, len(yields_pct))]
    out = []
    for i in range(window - 1, len(chg)):
        w = chg[i - window + 1:i + 1]
        m = sum(w) / window
        sd = (sum((c - m) ** 2 for c in w) / (window - 1)) ** 0.5
        out.append(round(sd * (TRADING_DAYS ** 0.5), 2))
    return out


def ols(x: list[float], y: list[float]) -> dict | None:
    """단순 OLS y ≈ a + b·x. {a, b, r2} 또는 None(데이터 부족)."""
    n = len(x)
    if n < 2:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((xi - mx) ** 2 for xi in x)
    sxy = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
    syy = sum((yi - my) ** 2 for yi in y)
    if sxx == 0:
        return None
    b = sxy / sxx
    a = my - b * mx
    r2 = (sxy * sxy) / (sxx * syy) if syy else 0.0
    return {"a": round(a, 4), "b": round(b, 4), "r2": round(r2, 4)}


def threshold_agreement(move: list[float], proxy_cal: list[float], thr: float) -> dict:
    """일별 임계 동시 돌파 분류. MOVE 돌파 중 프록시도 돌파한 비율(적중) + 거짓양성."""
    both = fn = fp = 0
    for m, p in zip(move, proxy_cal):
        if m >= thr and p >= thr:
            both += 1
        elif m >= thr and p < thr:
            fn += 1          # 프록시 놓침(거짓음성)
        elif m < thr and p >= thr:
            fp += 1          # 프록시 거짓양성
    move_days = both + fn
    return {"thr": thr, "both": both, "false_neg": fn, "false_pos": fp,
            "move_days": move_days,
            "hit_rate": round(both / move_days, 3) if move_days else None}


def _fetch_closes(ticker: str) -> dict:
    """yfinance 종가 전체 → {iso_date: close}. NaN 제외."""
    import yfinance as yf
    h = yf.Ticker(ticker).history(period="max")["Close"].dropna()
    h.index = h.index.normalize().tz_localize(None)
    return {d.strftime("%Y-%m-%d"): float(v) for d, v in h.items()}


def main(argv: list[str]) -> int:
    print("═" * 70)
    print("  M2 — ^MOVE 프록시(^TNX 실현변동성) 보정 + 백테")
    print("═" * 70)
    try:
        move = _fetch_closes("^MOVE")
        tnx = _fetch_closes("^TNX")
    except Exception as e:
        print(f"  ❌ yfinance 수집 실패: {e}")
        return 1
    print(f"  ^MOVE 관측: {len(move)}개 (최소일 {min(move) if move else '-'})")
    print(f"  ^TNX  관측: {len(tnx)}개")
    if len(move) < 250:
        print("  ⚠️ ^MOVE 이력 부족(<250) — 보정 신뢰 낮음(바로 그 불안정 소스). 커버리지 한계 명시.")

    # ^TNX 시간순 → 프록시(연율 bp)
    tdates = sorted(tnx)
    proxy_vals = realized_vol_bp([tnx[d] for d in tdates], PROXY_WINDOW)
    proxy = dict(zip(tdates[PROXY_WINDOW:], proxy_vals))

    common = sorted(set(move) & set(proxy))
    print(f"  보정 겹침일: {len(common)}개")
    if len(common) < 100:
        print("  ⚠️ 겹침 부족(<100) — 보정/백테 불가. ^MOVE 이력 확보 후 재시도.")
        return 0

    mx = [move[d] for d in common]
    px = [proxy[d] for d in common]
    cal = ols(px, mx)
    if not cal:
        print("  ❌ 보정 실패(분산 0)")
        return 1
    print(f"\n  [보정] MOVE ≈ {cal['a']} + {cal['b']}·proxy   (R² = {cal['r2']})")
    proxy_cal = [cal["a"] + cal["b"] * p for p in px]

    # 상관(피어슨) — R² 의 제곱근(부호 b)
    corr = (cal["r2"] ** 0.5) * (1 if cal["b"] >= 0 else -1)
    print(f"  [상관] proxy↔MOVE r = {corr:+.3f}")

    print("\n  [임계 추종도 — 'MOVE 돌파 중 프록시도 돌파' 적중률 + 프록시 거짓양성]")
    for thr in (105, 115, 130):
        a = threshold_agreement(mx, proxy_cal, thr)
        print(f"   MOVE≥{thr:>3}: 적중 {a['hit_rate']} "
              f"(동시 {a['both']}/{a['move_days']}일) · 거짓양성 {a['false_pos']}일")

    print("\n  [에피소드 — 실제 MOVE vs 보정 프록시 구간 최대치]")
    for lbl, lo, hi in (("2020-03 코로나", "2020-02-01", "2020-05-31"),
                        ("2022 금리쇼크", "2022-01-01", "2022-12-31"),
                        ("2023-03 SVB",   "2023-02-15", "2023-05-15")):
        ep = [(move[d], cal["a"] + cal["b"] * proxy[d]) for d in common if lo <= d <= hi]
        if ep:
            print(f"   {lbl}: MOVE 최대 {max(e[0] for e in ep):.0f} / "
                  f"프록시 최대 {max(e[1] for e in ep):.0f} (n={len(ep)})")
        else:
            print(f"   {lbl}: 겹침 데이터 없음")

    print("\n  ※ R²·임계적중률·거짓양성·에피소드 재현 종합 → 폴백(M3) 승격 판단.")
    print("    (정보성 검증 — 통과 전까지 매매 격발 미연결)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
