# ══════════════════════════════════════════════════════════════════════
# backtest_inflation_axis.py — Phase 21-④ 인플레 축 재설계 백테스트
#
# 목적: 현행 인플레 축(PPIACO/WTI **레벨** 기반) vs 제안 v2(CPI/PCE YoY 실현
#       인플레 편입 + PPIACO/WTI **YoY/1M** 전환)을 장기 시계열로 대조하여,
#       PPIACO 레벨 점수의 '지수 고착 → 고인플레 과대평가'를 정량 입증한다.
#
# 핵심 측정:
#   ① false-high 율: 현행 점수 ≥ +0.3(인플레 우위 판정)인데 실현 CPI_YOY < 3%
#      인 달의 비율 — "물가는 정상인데 축은 고인플레라 말한다" 빈도.
#   ② 부호 불일치: sign(현행) ≠ sign(제안) 인 달 수(4분면 인플레축 경계 전환).
#   ③ 제안 점수 vs 실현 CPI_YOY 정합(현행보다 실현에 더 밀착하는지).
#
# 사용 (사령관 PC — FRED 키 + 네트워크 필요):
#   cd D:\chronos-fleet && venv\Scripts\activate
#   python -X utf8 backtest_inflation_axis.py
#
# 룰 미연결 — 순수 분석 스크립트 (DB 쓰기 0). 채택은 사령관 검토 후 별도.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys

# 레거시(pre-21④b) 인플레 축 — **동결 스냅샷** (레벨 기반, 재설계 전).
# v2026.06.16 룰화로 생산 축은 NEW_INFLATION_SPEC 로 교체됨. 본 dict 는 더 이상
# 생산본과 일치하지 않으며, 백테 '현행 vs 제안' 대조에서 '현행(레거시)' 기준선으로
# 영구 보존된다 (PPIACO/WTI 레벨 점수의 r=-0.12 결함을 재현하는 역사 기준).
OLD_INFLATION_SPEC = {
    "T5YIE":        {"weight": 0.25, "thresholds": [1.5, 2.0, 2.7],
                     "scores": [-1.0, -0.3, +0.3, +1.0]},
    "T10YIE":       {"weight": 0.20, "thresholds": [1.5, 2.0, 2.7],
                     "scores": [-1.0, -0.3, +0.3, +1.0]},
    "PPIACO":       {"weight": 0.20, "thresholds": [240, 260, 280],
                     "scores": [-1.0, -0.3, +0.3, +1.0]},   # ← 레벨(고착 원인)
    "WTI":          {"weight": 0.15, "thresholds": [60, 80, 100],
                     "scores": [-1.0, -0.3, +0.3, +1.0]},    # ← 레벨
    "DFII10":       {"weight": 0.10, "thresholds": [0.5, 1.5, 2.5],
                     "scores": [+1.0, +0.3, -0.3, -1.0]},
    "ATLANTA_WAGE": {"weight": 0.10, "thresholds": [3.0, 4.0, 4.5],
                     "scores": [-0.3, 0.0, +0.5, +1.0]},
}

# 재설계(21-④b) 인플레 축 — **생산 INDICATOR_SCORE_RULES 인플레/both 항목과 일치**.
# test_phase21_inflation_axis_v2.test_new_spec_matches_production 가 일치를 강제.
NEW_INFLATION_SPEC = {
    "CPI_YOY":      {"weight": 0.20, "thresholds": [2.0, 3.0, 4.0],
                     "scores": [-1.0, -0.3, +0.3, +1.0]},
    "PCE_YOY":      {"weight": 0.10, "thresholds": [2.0, 2.5, 3.5],
                     "scores": [-1.0, -0.3, +0.3, +1.0]},
    "T5YIE":        {"weight": 0.15, "thresholds": [1.5, 2.0, 2.7],
                     "scores": [-1.0, -0.3, +0.3, +1.0]},
    "T10YIE":       {"weight": 0.10, "thresholds": [1.5, 2.0, 2.7],
                     "scores": [-1.0, -0.3, +0.3, +1.0]},
    "PPIACO_YOY":   {"weight": 0.10, "thresholds": [0.0, 3.0, 6.0],
                     "scores": [-1.0, -0.3, +0.3, +1.0]},
    "WTI_1M":       {"weight": 0.05, "thresholds": [-0.05, 0.05, 0.15],
                     "scores": [-1.0, -0.3, +0.3, +1.0]},
    "DFII10":       {"weight": 0.05, "thresholds": [0.5, 1.5, 2.5],
                     "scores": [+1.0, +0.3, -0.3, -1.0]},
    "ATLANTA_WAGE": {"weight": 0.10, "thresholds": [3.0, 4.0, 4.5],
                     "scores": [-0.3, 0.0, +0.5, +1.0]},
}


# ── 순수 계산 (네트워크/DB 무관 — pytest 대상) ─────────────────────────

def _score_one(value, thresholds, scores):
    """단일 값 → 임계 구간 점수 (period_analytics._score_value 와 동일 규약)."""
    if value is None:
        return None
    if value < thresholds[0]:
        return scores[0]
    if value < thresholds[1]:
        return scores[1]
    if value < thresholds[2]:
        return scores[2]
    return scores[3]


def score_axis(values: dict, spec: dict) -> dict:
    """{keyword: value} + spec → {"score": -3~+3 | None, "components", "n_used"}.

    compute_inflation_score 와 동일 정규화(가중합/total_weight ×3.0).
    값이 없는(None / 키 부재) 지표는 자동 제외 — graceful degradation.
    """
    weighted_sum = 0.0
    total_weight = 0.0
    components = []
    for kw, rule in spec.items():
        w = rule.get("weight")
        if not w:
            continue
        v = values.get(kw)
        if v is None:
            continue
        s = _score_one(v, rule["thresholds"], rule["scores"])
        if s is None:
            continue
        weighted_sum += s * w
        total_weight += w
        components.append({"keyword": kw, "value": v, "score": s, "weight": w})
    if total_weight == 0:
        return {"score": None, "components": components, "n_used": 0}
    return {"score": weighted_sum / total_weight * 3.0,
            "components": components, "n_used": len(components)}


def is_false_high(old_score, cpi_yoy, score_thr: float = 0.3,
                  cpi_thr: float = 3.0) -> bool:
    """현행 점수가 '인플레 우위'(≥ score_thr)라 말하는데 실현 CPI_YOY 는
    정상권(< cpi_thr)인 달 = 레벨 고착 과대평가 의심."""
    if old_score is None or cpi_yoy is None:
        return False
    return old_score >= score_thr and cpi_yoy < cpi_thr


def to_monthly(observations: list[tuple[str, float]]) -> dict:
    """fetch_observations 반환(최신순 [(date,val)]) → {'YYYY-MM': 그 달 마지막
    관측값}. 일간 시리즈는 월말값, 월간 시리즈는 그대로."""
    monthly: dict[str, float] = {}
    # 오래된 → 최신 순으로 채우면 같은 달 최신값이 마지막에 덮어씀
    for d, v in sorted(observations):
        monthly[d[:7]] = v
    return monthly


def monthly_yoy(monthly: dict) -> dict:
    """{'YYYY-MM': level} → {'YYYY-MM': 전년동월 대비 %}. 12개월 전 키 필요."""
    out = {}
    for ym, v in monthly.items():
        y, m = int(ym[:4]), int(ym[5:7])
        prev = f"{y-1:04d}-{m:02d}"
        pv = monthly.get(prev)
        if pv not in (None, 0):
            out[ym] = round((v / pv - 1) * 100, 2)
    return out


def monthly_mom(monthly: dict) -> dict:
    """{'YYYY-MM': level} → {'YYYY-MM': 전월 대비 변화율(decimal)}. WTI_1M 용."""
    out = {}
    keys = sorted(monthly)
    for i in range(1, len(keys)):
        cur, prev = keys[i], keys[i - 1]
        pv = monthly[prev]
        if pv:
            out[cur] = round(monthly[cur] / pv - 1, 4)
    return out


def summarize(rows: list[dict]) -> dict:
    """[{ym, old, new, cpi_yoy, false_high, sign_flip}] → 집계."""
    paired = [r for r in rows if r["old"] is not None and r["new"] is not None]
    n = len(paired)
    if n == 0:
        return {"n": 0}
    fh = [r for r in paired if r["cpi_yoy"] is not None]
    fh_n = sum(1 for r in fh if r["false_high"])
    flips = sum(1 for r in paired if r["sign_flip"])

    def _corr(key):
        xs = [(r["cpi_yoy"], r[key]) for r in paired if r["cpi_yoy"] is not None]
        if len(xs) < 3:
            return None
        ax = sum(a for a, _ in xs) / len(xs)
        ay = sum(b for _, b in xs) / len(xs)
        num = sum((a - ax) * (b - ay) for a, b in xs)
        dx = sum((a - ax) ** 2 for a, _ in xs) ** 0.5
        dy = sum((b - ay) ** 2 for _, b in xs) ** 0.5
        return round(num / (dx * dy), 3) if dx and dy else None

    return {
        "n": n,
        "false_high_n": fh_n,
        "false_high_rate": round(fh_n / len(fh) * 100, 1) if fh else None,
        "sign_flip_n": flips,
        "sign_flip_rate": round(flips / n * 100, 1),
        "corr_old_cpi": _corr("old"),
        "corr_new_cpi": _corr("new"),
    }


# ── 실행부 (네트워크 필요 — FRED) ──────────────────────────────────────

def main() -> int:
    from collectors.fred import fetch_observations

    print("═" * 64)
    print("  인플레 축 재설계 백테스트 (Phase 21-④)")
    print("  현행(PPIACO/WTI 레벨) vs 제안 v2(CPI/PCE YoY 실현 편입)")
    print("═" * 64)

    # 원천 시리즈 (FRED) — 월간 정렬 후 old/new 값 구성
    SERIES = {
        "CPI":    "CPIAUCSL",   # → CPI_YOY
        "PCE":    "PCEPI",      # → PCE_YOY
        "PPIACO": "PPIACO",     # 레벨(old) + YoY(new)
        "WTI":    "DCOILWTICO", # 레벨(old) + 1M(new, decimal)
        "T5YIE":  "T5YIE",
        "T10YIE": "T10YIE",
        "DFII10": "DFII10",
        "ATL":    "FRBATLWGT3MMAUMHWGO",  # ATLANTA_WAGE (있으면)
    }
    raw = {}
    for k, sid in SERIES.items():
        obs = fetch_observations(sid, limit=4000)
        raw[k] = to_monthly(obs) if obs else {}
        print(f"  {k:7s} ({sid:24s}): {len(raw[k])}개월"
              + ("" if raw[k] else "  ⚠️ 없음(생략)"))
    if not raw["CPI"] or not raw["PPIACO"]:
        print("❌ CPI/PPIACO 관측 부족 — FRED 키/네트워크 확인")
        return 1

    cpi_yoy = monthly_yoy(raw["CPI"])
    pce_yoy = monthly_yoy(raw["PCE"])
    ppi_yoy = monthly_yoy(raw["PPIACO"])
    wti_1m  = monthly_mom(raw["WTI"])

    # 공통 월(현행·제안 둘 다 점수 산출 가능한 구간)
    months = sorted(set(cpi_yoy) & set(raw["PPIACO"]))
    rows = []
    for ym in months:
        old_vals = {
            "T5YIE": raw["T5YIE"].get(ym), "T10YIE": raw["T10YIE"].get(ym),
            "PPIACO": raw["PPIACO"].get(ym), "WTI": raw["WTI"].get(ym),
            "DFII10": raw["DFII10"].get(ym), "ATLANTA_WAGE": raw["ATL"].get(ym),
        }
        new_vals = {
            "CPI_YOY": cpi_yoy.get(ym), "PCE_YOY": pce_yoy.get(ym),
            "T5YIE": raw["T5YIE"].get(ym), "T10YIE": raw["T10YIE"].get(ym),
            "PPIACO_YOY": ppi_yoy.get(ym), "WTI_1M": wti_1m.get(ym),
            "DFII10": raw["DFII10"].get(ym), "ATLANTA_WAGE": raw["ATL"].get(ym),
        }
        o = score_axis(old_vals, OLD_INFLATION_SPEC)["score"]
        n = score_axis(new_vals, NEW_INFLATION_SPEC)["score"]
        c = cpi_yoy.get(ym)
        sign_flip = (o is not None and n is not None
                     and (o > 0) != (n > 0))
        rows.append({"ym": ym, "old": o, "new": n, "cpi_yoy": c,
                     "false_high": is_false_high(o, c),
                     "sign_flip": sign_flip})

    # 최근 30개월 표
    print(f"\n공통 구간: {months[0]} ~ {months[-1]} ({len(rows)}개월)")
    print(f"\n{'월':8s} {'CPI_YoY':>8s} {'PPI레벨':>8s} "
          f"{'현행':>7s} {'제안v2':>7s}  비고")
    for r in rows[-30:]:
        ppi_lv = raw["PPIACO"].get(r["ym"])
        c = f"{r['cpi_yoy']:+.1f}" if r["cpi_yoy"] is not None else "—"
        o = f"{r['old']:+.2f}" if r["old"] is not None else "—"
        nn = f"{r['new']:+.2f}" if r["new"] is not None else "—"
        flag = ""
        if r["false_high"]:
            flag = "⚠️ 현행 고인플레↑(실현 정상)"
        elif r["sign_flip"]:
            flag = "↕ 부호 전환"
        print(f"{r['ym']:8s} {c:>8s} {ppi_lv:>8.0f} {o:>7s} {nn:>7s}  {flag}")

    s = summarize(rows)
    print("\n── 요약 ──")
    print(f"표본: {s['n']}개월")
    if s.get("false_high_rate") is not None:
        print(f"false-high(현행 ≥+0.3 인데 CPI_YoY<3%): "
              f"{s['false_high_n']}개월 / {s['false_high_rate']}%")
    print(f"부호 불일치(현행↔제안): {s['sign_flip_n']}개월 / {s['sign_flip_rate']}%")
    print(f"실현 CPI_YoY 정합  현행 r={s.get('corr_old_cpi')}  "
          f"제안 r={s.get('corr_new_cpi')}")

    # 판정 (정보성)
    fhr = s.get("false_high_rate")
    if fhr is not None and fhr >= 25.0:
        print(f"\n→ 현행 축의 false-high {fhr}% — PPIACO 레벨 고착에 의한 인플레 "
              f"과대평가 정량 확인. 제안 v2(실현 YoY 편입) 채택 검토 권장.")
    else:
        print(f"\n→ false-high 율 낮음 — 추가 표본/임계 재검 후 판단.")
    print("\n※ 룰 미연결 분석 도구 — 4분면 좌표 변경(룰화)은 사령관 결정 후 별도 Phase.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
