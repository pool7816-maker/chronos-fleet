# ══════════════════════════════════════════════════════════════════════
# backtest_icsa_recovery.py — Phase 18-④b ICSA 회복 신호 백테스트
#
# 신호 정의 (§23 8-Phase ① 초기 회복 트리거에서 발췌):
#   ICSA 4주 MA ≤ trailing 52주 고점 × (1 - 20%)  → 회복 신호 ON
#
# 용도 판정 기준 (docs/PHASE18_CYCLE_COINCIDENT_DESIGN.md §18-④):
#   - 신호 ON 전환(에피소드 시작) 후 QQQ +60/+120 거래일 수익률 집계
#   - 2024~ 표본 + 전체 표본 분리 표기
#   - 오격발률(+60일 수익 음수 비율) > 40% 면 채택 보류 권고
#
# 사용 (사령관 PC — FRED 키 + 네트워크 필요):
#   cd D:\chronos-fleet && venv\Scripts\activate
#   python -X utf8 backtest_icsa_recovery.py
#
# 룰 미연결 — 순수 분석 스크립트 (DB 쓰기 0).
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys
from datetime import datetime


# ── 순수 계산 (네트워크 무관 — pytest 대상) ─────────────────────────────

def compute_recovery_signal(
    weekly: list[tuple[str, float]],
    drop_pct: float = 0.20,
    peak_weeks: int = 52,
    ma_weeks: int = 4,
) -> list[tuple[str, float, float, bool]]:
    """주간 시계열(시간 오름차순) → [(date, ma4, peak52, active)].

    active = 4주 MA ≤ 52주 고점 × (1 - drop_pct)  AND  4주 MA 비상승.

    ⚠️ MA 비상승 가드 (테스트로 발견된 결함 보정): 스파이크 *진입* 시점엔
    고점이 즉시 갱신되는데 4주 MA 는 지연되므로 "고점比 -20%"가 악화
    국면에서 오격발한다 (예: COVID 류 급등 첫 1~2주). 회복의 의미는
    "고점이 과거 + 청구건수 하강"이므로 MA 가 직전 주보다 오르면 차단.
    윈도우(52주)가 다 차기 전 구간은 제외.
    """
    out = []
    vals = [v for _, v in weekly]
    win = max(peak_weeks, ma_weeks)
    prev_ma = None
    for i in range(win - 1, len(weekly)):
        ma = sum(vals[i - ma_weeks + 1:i + 1]) / ma_weeks
        peak = max(vals[i - peak_weeks + 1:i + 1])
        declining = prev_ma is not None and ma <= prev_ma
        active = peak > 0 and ma <= peak * (1 - drop_pct) and declining
        out.append((weekly[i][0], round(ma, 1), round(peak, 1), active))
        prev_ma = ma
    return out


def extract_episodes(signal: list[tuple[str, float, float, bool]]
                      ) -> list[dict]:
    """OFF→ON 전환점(에피소드 시작) 추출.

    Returns: [{"start": date, "ma4": float, "peak": float,
               "end": date | None (ON 지속 중이면 None)}]
    """
    episodes = []
    prev_active = False
    for d, ma, peak, active in signal:
        if active and not prev_active:
            episodes.append({"start": d, "ma4": ma, "peak": peak, "end": None})
        elif not active and prev_active and episodes:
            episodes[-1]["end"] = d
        prev_active = active
    return episodes


def forward_return(closes, start_date: str, n_days: int) -> float | None:
    """closes: pd.Series(DatetimeIndex). start 이후 첫 거래일 대비
    +n_days 거래일 수익률 (%). 시계열 범위 밖(상장 전 포함)이면 None."""
    import pandas as pd
    ts = pd.Timestamp(start_date)
    if ts < closes.index[0]:        # 상장 전 날짜 → 첫 거래일 오매핑 방지
        return None
    idx = closes.index.searchsorted(ts)
    if idx >= len(closes) or idx + n_days >= len(closes):
        return None
    base = float(closes.iloc[idx])
    fwd = float(closes.iloc[idx + n_days])
    return round((fwd / base - 1) * 100, 2) if base else None


def mdd_at(closes, start_date: str, window: int = 252) -> float | None:
    """에피소드 시작 시점의 QQQ MDD (trailing 252거래일 고점 대비, %).

    '딥바이 격발 중 가속 보조'라는 실제 용도의 표본(격발 시 MDD ≤ -10%)을
    분리 집계하기 위함 — 평시 격발과 위기 중 격발은 성격이 다르다."""
    import pandas as pd
    ts = pd.Timestamp(start_date)
    if ts < closes.index[0]:
        return None
    idx = closes.index.searchsorted(ts)
    if idx >= len(closes) or idx < 1:
        return None
    lo = max(0, idx - window + 1)
    peak = float(closes.iloc[lo:idx + 1].max())
    cur = float(closes.iloc[idx])
    return round((cur / peak - 1) * 100, 2) if peak else None


def summarize(rows: list[dict], key: str) -> dict:
    """에피소드 수익률 요약 — 표본수/승률/평균/중앙값."""
    vals = [r[key] for r in rows if r.get(key) is not None]
    if not vals:
        return {"n": 0}
    vals_sorted = sorted(vals)
    mid = len(vals) // 2
    median = (vals_sorted[mid] if len(vals) % 2
              else (vals_sorted[mid - 1] + vals_sorted[mid]) / 2)
    return {
        "n": len(vals),
        "win_rate": round(sum(1 for v in vals if v > 0) / len(vals) * 100, 1),
        "avg": round(sum(vals) / len(vals), 2),
        "median": round(median, 2),
    }


# ── 실행부 (네트워크 필요 — FRED + yfinance) ────────────────────────────

def main() -> int:
    from collectors.fred import fetch_observations

    print("═" * 60)
    print("  ICSA 회복 신호 백테스트 (Phase 18-④b)")
    print("  신호: 4주 MA ≤ 52주 고점 × 0.80")
    print("═" * 60)

    obs = fetch_observations("ICSA", limit=3000)   # 주간 ≈ 57년
    if len(obs) < 105:
        print("❌ ICSA 관측 부족 — FRED 키/네트워크 확인")
        return 1
    weekly = list(reversed(obs))                   # 시간 오름차순
    print(f"ICSA 관측: {len(weekly)}주 ({weekly[0][0]} ~ {weekly[-1][0]})")

    signal = compute_recovery_signal(weekly)
    episodes = extract_episodes(signal)
    print(f"에피소드(OFF→ON 전환): {len(episodes)}회\n")

    # QQQ 전방 수익률
    try:
        import yfinance as yf
        closes = yf.Ticker("QQQ").history(period="max")["Close"]
        closes.index = closes.index.tz_localize(None)
    except Exception as e:
        print(f"⚠️ QQQ 시세 실패 ({e}) — 에피소드 날짜만 출력")
        closes = None

    rows = []
    for ep in episodes:
        r = dict(ep)
        if closes is not None:
            r["fwd60"] = forward_return(closes, ep["start"], 60)
            r["fwd120"] = forward_return(closes, ep["start"], 120)
            r["mdd"] = mdd_at(closes, ep["start"])
        rows.append(r)

    print(f"{'시작':12s} {'종료':12s} {'4wMA':>9s} {'52w고점':>9s} "
          f"{'MDD':>7s} {'+60d':>8s} {'+120d':>8s}")
    for r in rows:
        f60 = f"{r.get('fwd60'):+.1f}%" if r.get("fwd60") is not None else "—"
        f120 = f"{r.get('fwd120'):+.1f}%" if r.get("fwd120") is not None else "—"
        mdd = f"{r.get('mdd'):+.1f}%" if r.get("mdd") is not None else "—"
        print(f"{r['start']:12s} {(r['end'] or '진행중'):12s} "
              f"{r['ma4']:>9,.0f} {r['peak']:>9,.0f} {mdd:>7s} {f60:>8s} {f120:>8s}")

    # QQQ 상장(1999-03) 이후 + 2024~ 표본 + 딥바이 맥락(격발 시 MDD ≤ -10%)
    qqq_rows = [r for r in rows if r["start"] >= "1999-06-01"]
    recent = [r for r in rows if r["start"] >= "2024-01-01"]
    deepbuy = [r for r in qqq_rows
               if r.get("mdd") is not None and r["mdd"] <= -10.0]
    print("\n── 요약 ──")
    for label, sample in [("전체(1999~)", qqq_rows), ("2024~ 표본", recent),
                           ("딥바이 맥락(MDD≤-10%)", deepbuy)]:
        s60, s120 = summarize(sample, "fwd60"), summarize(sample, "fwd120")
        if s60.get("n"):
            print(f"{label}: n={s60['n']} | +60d 승률 {s60['win_rate']}% "
                  f"평균 {s60['avg']:+.2f}% 중앙 {s60['median']:+.2f}% | "
                  f"+120d 승률 {s120.get('win_rate', '—')}% "
                  f"평균 {s120.get('avg', 0):+.2f}%")
        else:
            print(f"{label}: 표본 없음")

    if closes is not None and qqq_rows:
        s60 = summarize(qqq_rows, "fwd60")
        false_rate = 100 - s60["win_rate"]
        verdict = ("✅ 채택 후보 — 기어 가속 보조 신호로 검토 가능"
                   if false_rate <= 40 else
                   "⏸️ 채택 보류 — 오격발률 40% 초과 (설계 §18-④ 기준)")
        print(f"\n오격발률(+60d 음수, 전체): {false_rate:.1f}% → {verdict}")
        d60 = summarize(deepbuy, "fwd60")
        if d60.get("n"):
            print(f"⚠️ 실사용 맥락 점검(격발 시 MDD≤-10%, n={d60['n']}): "
                  f"+60d 승률 {d60['win_rate']}% — 테크 주도 약세장"
                  f"(2002/2022형)에선 노동지표 회복이 무의미할 수 있음. "
                  f"Crisis Type 1 한정 채택 검토 권장.")
    print("\n※ 룰 미연결 분석 도구 — 채택 결정은 사령관 검토 후 별도 Phase.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
