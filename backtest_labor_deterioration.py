# ══════════════════════════════════════════════════════════════════════
# backtest_labor_deterioration.py — Phase 22-B 노동시장 악화 복합 백테
#
# 질문: 노동 4종 복합(judge_labor_deterioration)이 SAHM(침체 확정)보다 **이른**
#       경고를 주는가? 헛경보(오격발)는 얼마인가? → 룰화 가치·임계 calibrate.
#
# 측정 (복합 임계 ≥2[주의] / ≥3[악화] 별):
#   ① 선행 가용율: SAHM≥0.5 발동 전에 이미 복합 ≥임계였던 침체 비율.
#   ② 선행 리드타임: 복합 ≥임계 → SAHM≥0.5 까지 개월 수(중앙).
#   ③ 오격발율: 복합 ≥임계 에피소드 중 향후 12개월 내 SAHM 미발동 비율.
#
# 사용 (사령관 PC — FRED 키 + 네트워크):
#   python -X utf8 backtest_labor_deterioration.py
#
# 룰 미연결 — 순수 분석(DB 쓰기 0). 채택은 사령관 검토 후 별도(22-B 룰화).
# 표본 한계: JOLTS(JTSJOL) 2000~ → 침체 표본 2001/2008/2020 (얇음).
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys

# 22-A② 순수 함수 + 22-B 복합 로직 재사용 (단일 출처)
from backtest_systemic_stress import as_of, episode_runs
from analyzers.cycle_phase import judge_labor_deterioration


# ── 순수 계산 (네트워크/DB 무관 — pytest 대상) ─────────────────────────

def to_monthly(obs: list[tuple[str, float]]) -> dict:
    """[(date, val)] → {YYYY-MM: 그 달 마지막 관측값} (주간 시리즈 월 변환)."""
    monthly: dict[str, float] = {}
    for d, v in sorted(obs):
        monthly[d[:7]] = v
    return monthly


def _ymi(ym: str) -> int:
    return int(ym[:4]) * 12 + (int(ym[5:7]) - 1)


def month_diff(a: str, b: str) -> int:
    """a - b (개월). 'YYYY-MM'."""
    return _ymi(a) - _ymi(b)


def nfp_3m_chg_map(payems_obs: list[tuple[str, float]]) -> dict:
    """PAYEMS 관측(최신순) → {YYYY-MM: NFP_3M_CHG} (라이브 collect_all 와 동일:
    월증분 → 3개월 이동평균, 천명)."""
    from collectors.fred import monthly_delta_series, rolling_mean_series
    ser = rolling_mean_series(monthly_delta_series(payems_obs), window=3)
    return {d[:7]: v for d, v in ser}


def composite_score(values: dict) -> int:
    """judge_labor_deterioration 의 score (0~4). 백테·라이브 동일 로직."""
    return judge_labor_deterioration(values)["score"]


def median(vals: list) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


# ── 실행부 (네트워크 — FRED) ────────────────────────────────────────────

def main() -> int:
    from collectors.fred import fetch_observations
    from config import LABOR_DETERIORATION as C

    print("═" * 70)
    print("  노동시장 악화 복합 백테 (Phase 22-B)")
    print("  복합(NFP3M/UNRATE/JOLTS/연속청구) vs SAHM 선행/오격발")
    print("═" * 70)

    S = {"PAYEMS": "PAYEMS", "UNRATE": "UNRATE", "JOLTS": "JTSJOL",
         "CONT": "CCSA", "SAHM": "SAHMREALTIME"}
    raw = {}
    for k, sid in S.items():
        obs = fetch_observations(sid, limit=6000)
        raw[k] = obs
        print(f"  {k:6s} ({sid:14s}): {len(obs)}점")
    if not raw["PAYEMS"] or not raw["JOLTS"] or not raw["SAHM"]:
        print("❌ 관측 부족 — FRED 키/네트워크 확인")
        return 1

    nfp = nfp_3m_chg_map(raw["PAYEMS"])
    unrate = to_monthly(raw["UNRATE"])
    jolts = to_monthly(raw["JOLTS"])
    cont = to_monthly(raw["CONT"])         # 주간 → 월말

    months = sorted(set(nfp) & set(unrate) & set(jolts) & set(cont))
    rows = []   # (ym, score, sahm)
    for ym in months:
        sc = composite_score({"NFP_3M_CHG": nfp.get(ym), "UNRATE": unrate.get(ym),
                              "JOLTS_OPENINGS": jolts.get(ym),
                              "CONT_CLAIMS": cont.get(ym)})
        rows.append((ym, sc, as_of(raw["SAHM"], ym)))
    print(f"\n  공통 월: {len(rows)} ({months[0]} ~ {months[-1]})")

    # SAHM 발동(≥0.5) 에피소드
    sahm_eps = episode_runs([(ym, (s is not None and s >= 0.5)) for ym, _, s in rows])
    sahm_starts = [s for s, _ in sahm_eps]
    print(f"  SAHM≥0.5 침체 에피소드: {len(sahm_eps)}회 "
          f"({', '.join(s for s, _ in sahm_eps)})")

    print(f"\n{'임계':>6} {'①선행가용':>10} {'②리드(중앙)':>12} {'③오격발율':>10}")
    for thr in (C["warn_count"], C["alert_count"]):   # 2, 3
        lab_eps = episode_runs([(ym, sc >= thr) for ym, sc, _ in rows])
        lab_starts = [s for s, _ in lab_eps]
        # ① 각 SAHM 침체 시작 12개월 전부터 복합 ≥thr 가 떠 있었나
        lead_avail, leads = 0, []
        for ss in sahm_starts:
            pre = [ls for ls in lab_starts if 0 <= month_diff(ss, ls) <= 12]
            if pre:
                lead_avail += 1
                leads.append(month_diff(ss, min(pre)))   # 가장 이른 선행
        # ③ 복합 ≥thr 에피소드 중 향후 12개월 내 SAHM 미발동
        false_n = 0
        for ls, _le in lab_eps:
            if not any(0 <= month_diff( ss, ls) <= 12 for ss in sahm_starts):
                false_n += 1
        la = f"{round(lead_avail/len(sahm_eps)*100,1)}%" if sahm_eps else "—"
        md = f"{median(leads):.0f}개월" if leads else "—"
        fr = f"{round(false_n/len(lab_eps)*100,1)}%" if lab_eps else "—"
        print(f"{thr:>6} {la:>10} {md:>12} {fr:>10}  (복합 에피 {len(lab_eps)}회)")

    print("\n── 해석 ──")
    print("  ①선행가용↑·②리드 양(+) = SAHM 보다 이른 경고. ③오격발율↑ = 헛경보 위험.")
    print("  임계 2(주의)는 민감·오격발↑ / 3(악화)는 보수·놓침↑ 절충. 표 보고")
    print("  룰화 여부(Layer 1 보조 등) + 임계 확정. 표본 얇음(침체 3회) 유의.")
    print("\n※ 룰 미연결 분석 — 채택은 사령관 검토 후 별도(22-B 룰화).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
