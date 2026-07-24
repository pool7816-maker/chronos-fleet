# ══════════════════════════════════════════════════════════════════════
# backtest_crisis_nature.py — PHASE31 위기 유형(CNC) 중복성 실측 + DoD
#
# 목적 (docs/PHASE31_CRISIS_NATURE_DESIGN.md 사전 등록 기준):
#   ① 중복성 실측 — CNC INFLATIONARY 점등이 기존 §4-1 MOVE>115 와 얼마나
#      직교(orthogonal)한가. 직교율 = INFLATIONARY 중 MOVE≤115 인 비율.
#        · ≥ 30% → 채택(정보성 카드 구현 진행) / < 30% → 기각 박제(재라벨).
#   ② DoD(반증) — 2008-03~12(디플레형) vs 2022(인플레형) 이 갈리는가.
#        · 2008 → DEFLATIONARY 우세 / 2022 → INFLATIONARY·MIXED 우세면 정보 有.
#
# 사용 (사령관 PC — FRED 키 + 네트워크 필요):
#   cd D:\chronos-fleet && venv\Scripts\activate
#   python -X utf8 backtest_crisis_nature.py
#
# 룰 미연결 — 순수 분석 스크립트 (DB 쓰기 0). 대시보드 카드는 이 판정 이후.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys

from config import CRISIS_NATURE


# ── 순수 집계 (네트워크 무관 — pytest 대상) ─────────────────────────────

def orthogonality_rate(natures: list[str],
                       move_high: list[bool]) -> dict:
    """CNC INFLATIONARY 점등의 직교율 — MOVE>115 와 겹치지 않는 비율.

    natures[i]  : 그 날 CNC 판정 문자열('INFLATIONARY'/'DEFLATIONARY'/'MIXED')
    move_high[i]: 그 날 MOVE>115 여부
    반환: {infl_days, overlap, orthogonal, orthogonal_rate, verdict}
      orthogonal_rate = INFLATIONARY 중 MOVE≤115 비율(높을수록 직교=독립정보).
    """
    n = min(len(natures), len(move_high))
    infl = [i for i in range(n) if natures[i] == "INFLATIONARY"]
    if not infl:
        return {"infl_days": 0, "overlap": 0, "orthogonal": 0,
                "orthogonal_rate": None, "verdict": "표본 없음(INFLATIONARY 0일)"}
    overlap = sum(1 for i in infl if move_high[i])
    orthogonal = len(infl) - overlap
    rate = round(orthogonal / len(infl) * 100, 1)
    verdict = ("채택(직교 정보 有 — 카드 구현)" if rate >= 30.0
               else "기각(MOVE 밴드 재라벨 — 카드 미구현)")
    return {"infl_days": len(infl), "overlap": overlap, "orthogonal": orthogonal,
            "orthogonal_rate": rate, "verdict": verdict}


def nature_distribution(natures: list[str]) -> dict:
    """구간 내 CNC 판정 분포(일수) — DoD 대조용."""
    out = {"DEFLATIONARY": 0, "INFLATIONARY": 0, "MIXED": 0, "n": 0}
    for x in natures:
        if x in out:
            out[x] += 1
            out["n"] += 1
    return out


# ── 실행부 (네트워크 필요 — yfinance + FRED) ────────────────────────────

def _classify_over_history(dates, tlt, dxy, tnx, gld, dfii):
    """정렬된 일별 배열 → 각 날짜의 CNC nature 리스트(윈도 부족은 None)."""
    from analyzers.crisis_nature import classify_crisis_nature
    cw = CRISIS_NATURE["corr_window_bd"]
    out = []
    for i in range(len(dates)):
        lo = max(0, i - cw)
        sl = slice(lo, i + 1)
        res = classify_crisis_nature(tlt[sl], dxy[sl], tnx[sl], gld[sl], dfii[sl])
        out.append(res.get("nature") if res.get("available") else None)
    return out


def main() -> int:
    print("═" * 64)
    print("  PHASE31 위기 유형(CNC) 중복성 실측 + DoD")
    print("  기준: 직교율 ≥30% 채택 / 2008 디플레 vs 2022 인플레 반증")
    print("═" * 64)
    try:
        import pandas as pd
        from collectors.yahoo import fetch_history
        from collectors.fred import fetch_observations
    except Exception as e:
        print(f"❌ 임포트 실패: {e}")
        return 1

    # 1) 일별 시계열 수집 (장기)
    ser = {}
    for name, tk in (("TLT", "TLT"), ("DXY", "DX-Y.NYB"), ("TNX", "^TNX"),
                     ("GLD", "GLD"), ("MOVE", "^MOVE")):
        s = fetch_history(tk, period="max")
        if s is None or len(s) < 300:
            print(f"❌ {name}({tk}) 이력 부족 — 네트워크 확인")
            return 1
        ser[name] = s

    # DFII10(10Y TIPS 실질금리) — FRED 일별
    obs = fetch_observations("DFII10", limit=8000)
    if len(obs) < 300:
        print("❌ DFII10 관측 부족 — FRED 키/네트워크 확인")
        return 1
    dfii_s = pd.Series({pd.Timestamp(d): float(v) for d, v in obs
                        if v not in (".", "", None)}).sort_index()

    # 2) 공통 날짜 정렬 (가격 4종 교집합 + DFII10/MOVE ffill)
    idx = ser["TLT"].index
    for k in ("DXY", "TNX", "GLD"):
        idx = idx.intersection(ser[k].index)
    idx = idx.sort_values()
    df = pd.DataFrame(index=idx)
    for k in ("TLT", "DXY", "TNX", "GLD", "MOVE"):
        df[k] = ser[k].reindex(idx).ffill()
    df["DFII"] = dfii_s.reindex(idx).ffill()
    df = df.dropna(subset=["TLT", "DXY", "TNX", "GLD", "DFII"])
    print(f"\n정렬 완료: {df.index[0].date()} ~ {df.index[-1].date()} "
          f"({len(df)} 거래일)")

    dates = [d.strftime("%Y-%m-%d") for d in df.index]
    natures = _classify_over_history(
        dates, list(df["TLT"]), list(df["DXY"]), list(df["TNX"]),
        list(df["GLD"]), list(df["DFII"]))
    move_high = [(m == m and m > 115) for m in df["MOVE"]]   # NaN 안전

    # 3) 중복성 실측 (전 구간)
    valid = [(natures[i], move_high[i]) for i in range(len(natures))
             if natures[i] is not None]
    ort = orthogonality_rate([n for n, _ in valid], [m for _, m in valid])
    print("\n── ① 중복성 실측 (CNC INFLATIONARY vs §4-1 MOVE>115) ──")
    print(f"  INFLATIONARY 점등: {ort['infl_days']}일 "
          f"(MOVE 겹침 {ort['overlap']} / 직교 {ort['orthogonal']})")
    print(f"  직교율: {ort['orthogonal_rate']}%  →  판정: {ort['verdict']}")

    # 4) DoD — 2008-03~12(디플레) vs 2022 전체(인플레)
    def _window(a, b):
        return [natures[i] for i in range(len(dates))
                if a <= dates[i] <= b and natures[i] is not None]
    d08 = nature_distribution(_window("2008-03-01", "2008-12-31"))
    d22 = nature_distribution(_window("2022-01-01", "2022-12-31"))
    print("\n── ② DoD 반증 (2008 디플레형 vs 2022 인플레형) ──")
    print(f"  2008-03~12: {d08}")
    print(f"  2022 전체 : {d22}")
    _defl08 = d08["DEFLATIONARY"] >= d08["INFLATIONARY"]
    _infl22 = d22["INFLATIONARY"] + d22["MIXED"] >= d22["DEFLATIONARY"]
    print(f"  → 2008 디플레 우세: {_defl08} / 2022 인플레·혼합 우세: {_infl22}")
    print(f"  → DoD {'통과(판정 갈림 — 정보 有)' if _defl08 and _infl22 else '미통과(무정보 의심)'}")

    print("\n※ 직교율≥30% AND DoD 통과 시에만 대시보드 카드 구현 진행 "
          "(PHASE31 설계 기준). 미달 시 기각 박제.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
