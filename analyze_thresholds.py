# ══════════════════════════════════════════════════════════════════════
# analyze_thresholds.py — 고정 임계 현실성 점검 (정보성 분석 도구)
#
# 발단: 사령관 — "SKEW 해제 130 은 최근 1년 거의 안 닿는다. 고정값이 현재
#       레짐에 비현실적이지 않은지 + 적응형(최근 N년 분위수/추세) 대안 검토."
#
# 무엇을 하나: config.BUFFER_INDICATORS(+SKEW_BRAKE) 의 각 고정 임계에 대해
#   market_indicators 실데이터로 최근 1/2/3년 분포(분위수)·현 임계 하 '경보
#   고착률'(정상 아닌 비율)을 출력하고, 분위수 기반 적응형 후보를 제시한다.
#   → 어떤 지표의 고정값이 현재 레짐과 동떨어졌는지 데이터로 가시화.
#
# 룰 미연결 · DB 읽기 전용(쓰기 0) · 네트워크 무관. 채택은 사령관 결정 후 별도.
#
# 사용 (사령관 PC):
#   cd D:\chronos-fleet && venv\Scripts\activate
#   python -X utf8 analyze_thresholds.py
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys

# 물리적·절대적 의미가 있어 고정 유지 권장(분위수로 normalize 하면 '개구리 삶기'
# 위험 — 위기 수준이 '최근 평균'이 되면 경보가 꺼짐). 분석에서 참고 표기용.
_KEEP_FIXED = {
    "SAHM_RULE",   # 침체의 정의 (0.5 = 경기침체) — 절대
    "HY_SPREAD",   # 신용 스트레스 절대 수준
    "VIX",         # 위기 변동성 절대 (40 = 패닉)
    "MOVE",        # 채권 발작 절대
    "STLFSI4",     # 이미 표준화(0=정상) — 적응형 불요
}


# ── 순수 계산 (DB 무관 — pytest 대상) ──────────────────────────────────

def percentile(sorted_vals: list[float], p: float) -> float | None:
    """오름차순 정렬 리스트의 p(0~100) 분위수 (선형보간)."""
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * (p / 100.0)
    lo = int(k)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = k - lo
    return round(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac, 4)


def alarm_fraction(values: list[float], tiers: list[dict],
                   direction: str) -> float | None:
    """현 enter 임계 기준 '정상 아님'(주의/위험 버킷) 비율 (히스테리시스 무시,
    순간 분류 — 고착률 근사). direction: above=클수록 위험 / below=작을수록."""
    if not values:
        return None
    enters = [t["enter"] for t in tiers]
    n_alarm = 0
    for v in values:
        hit = (v >= min(enters)) if direction == "above" else (v <= max(enters))
        if hit:
            n_alarm += 1
    return round(n_alarm / len(values) * 100, 1)


def propose_adaptive(sorted_vals: list[float], direction: str) -> dict:
    """분위수 기반 적응형 후보. above: 주의=p80/위험=p93 · below: 주의=p20/위험=p7.
    exit 은 한 단계 안쪽(히스테리시스). 정상 비율 ~75% 목표(경보 과다 방지)."""
    if direction == "above":
        return {"위험_enter": percentile(sorted_vals, 93),
                "위험_exit":  percentile(sorted_vals, 85),
                "주의_enter": percentile(sorted_vals, 80),
                "주의_exit":  percentile(sorted_vals, 72)}
    return {"위험_enter": percentile(sorted_vals, 7),
            "위험_exit":  percentile(sorted_vals, 15),
            "주의_enter": percentile(sorted_vals, 20),
            "주의_exit":  percentile(sorted_vals, 28)}


def summarize_distribution(values: list[float]) -> dict:
    s = sorted(values)
    return {"n": len(s), "min": s[0] if s else None, "max": s[-1] if s else None,
            "p10": percentile(s, 10), "p50": percentile(s, 50),
            "p90": percentile(s, 90), "mean": round(sum(s) / len(s), 4) if s else None}


# ── 실행부 (DB 읽기) ───────────────────────────────────────────────────

def _series(keyword: str, days: int) -> list[float]:
    """market_indicators 에서 최근 days 일 영업일 값 (주말 복제행 제외)."""
    from database import get_connection
    con = get_connection()
    try:
        rows = con.execute(
            "SELECT value FROM market_indicators "
            "WHERE keyword=? AND date >= date('now', ?) "
            "  AND strftime('%w', date) NOT IN ('0','6') "
            "ORDER BY date", (keyword, f"-{days} days"),
        ).fetchall()
        return [r[0] for r in rows if r[0] is not None]
    except Exception:
        return []


def main() -> int:
    from config import BUFFER_INDICATORS, SKEW_BRAKE

    print("═" * 72)
    print("  고정 임계 현실성 점검 — 최근 분포 vs 현 임계 (정보성)")
    print("═" * 72)

    rows = []
    for ind in BUFFER_INDICATORS:
        kw, direction, tiers = ind["keyword"], ind["direction"], ind["tiers"]
        v3 = _series(kw, 1095)   # 3년
        v1 = _series(kw, 365)    # 1년
        if not v3:
            print(f"\n[{kw}] 데이터 없음 (수집 전/키워드 상이)")
            continue
        d = summarize_distribution(v3)
        af1 = alarm_fraction(v1, tiers, direction)
        af3 = alarm_fraction(v3, tiers, direction)
        adapt = propose_adaptive(sorted(v3), direction)
        keep = kw in _KEEP_FIXED

        cur_enter = "/".join(f"{t['label'][0:2]}{t['enter']}" for t in tiers)
        print(f"\n[{kw}] {ind['label_kr']}  (방향 {direction}"
              + ("  · 🔒 고정유지 권장" if keep else "  · 🔄 적응형 후보") + ")")
        print(f"  3년 분포: min {d['min']} / p10 {d['p10']} / 중앙 {d['p50']} / "
              f"p90 {d['p90']} / max {d['max']} (n={d['n']})")
        print(f"  현 임계(enter): {cur_enter}   → 경보 고착률 1년 {af1}% · 3년 {af3}%")
        if not keep:
            print(f"  적응형 후보: 위험 {adapt['위험_enter']}(해제 {adapt['위험_exit']}) / "
                  f"주의 {adapt['주의_enter']}(해제 {adapt['주의_exit']})")
        rows.append((kw, af1, af3, keep))

    # SKEW_BRAKE 해제 130 직접 점검 (사령관 핵심 질문)
    print("\n" + "─" * 72)
    print("  SKEW_BRAKE (적립 50% 축소 룰) 해제 임계 현실성")
    sk3 = _series("SKEW", 1095); sk1 = _series("SKEW", 365)
    if sk3:
        rel = SKEW_BRAKE["release"]; trig = SKEW_BRAKE["trigger"]
        below1 = round(sum(1 for v in sk1 if v < rel) / len(sk1) * 100, 1) if sk1 else None
        below3 = round(sum(1 for v in sk3 if v < rel) / len(sk3) * 100, 1)
        s = sorted(sk3)
        print(f"  현 트리거 {trig} / 해제 {rel}")
        print(f"  SKEW < {rel}(해제선) 도달 비율: 1년 {below1}% · 3년 {below3}%")
        print(f"  SKEW 3년 분위수: p10 {percentile(s,10)} / 중앙 {percentile(s,50)} / "
              f"p90 {percentile(s,90)}")
        print(f"  → 해제선이 {below1}% 밖에 안 닿으면 브레이크가 사실상 상시 발동. "
              f"제안: 트리거 ≈ p90({percentile(s,90)}) / 해제 ≈ 중앙({percentile(s,50)}).")

    print("\n── 종합 ──")
    stuck = [r for r in rows if not r[3] and (r[2] or 0) >= 40.0]
    if stuck:
        print("경보 고착률(3년) ≥ 40% — 현재 레짐과 동떨어진 고정 임계 후보:")
        for kw, af1, af3, _ in stuck:
            print(f"  · {kw}: 3년 {af3}% / 1년 {af1}% 경보 → 적응형 전환 검토")
    print("\n※ 룰 미연결 분석. 임계 변경(특히 SKEW_BRAKE — 적립 축소 룰)은 "
          "사령관 결정 후 별도 적용. 🔒 표기 지표는 물리적 절대값이라 고정 유지 권장.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
