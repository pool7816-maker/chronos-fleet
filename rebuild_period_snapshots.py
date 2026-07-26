# ══════════════════════════════════════════════════════════════════════
# rebuild_period_snapshots.py — Phase 21-④b 인플레 축 재설계 후 1회 실행
#
# 인플레 축 룰화(INDICATOR_SCORE_RULES 인플레 항목 v2 교체)로 과거 4분면 좌표를
# 새 점수로 **재계산·덮어쓰기**한다. 백테 기준 약 절반의 달에서 인플레 부호가
# 이동하므로 history 의 4분면/8-Phase 라벨이 바뀐다(의도된 정정).
#
# 안전장치:
#   • get_quadrant_snapshot 은 bubble_z 를 산출 안 함 → backfill(force=True) 가
#     기존 bubble_z/tier/qld_max 를 재주입해 **거품 이력 보존**.
#   • 성장 축·VIX/MOVE/HY 등은 시장지표에서 결정적 재계산 → 동일값 재기록.
#   • DB 쓰기는 period_snapshot UPSERT 뿐 (regime_log 등 불변).
#
# 사용 (사령관 PC):
#   cd D:\chronos-fleet && venv\Scripts\activate
#   python -X utf8 rebuild_period_snapshots.py          # 미리보기(변경 비교만)
#   python -X utf8 rebuild_period_snapshots.py --apply  # 백업 후 실제 재계산
#
# --apply는 지정 기록자·schema 확인과 DB 백업을 자동 수행.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys


def _preview() -> int:
    """변경 미리보기 — 기존 저장값 vs 새 좌표를 대조만(쓰기 0)."""
    from database import load_period_snapshots
    from analyzers.period_analytics import get_quadrant_snapshot, map_to_quadrant

    rows = load_period_snapshots()
    if not rows:
        print("period_snapshot 비어 있음 — 재계산 대상 없음.")
        return 0

    print(f"미리보기 — 저장 {len(rows)}일 (쓰기 0)\n")
    print(f"{'날짜':12s} {'인플레(구→신)':>16s} {'분면(구→신)':>14s}  비고")
    flips = 0
    for r in rows:
        new = get_quadrant_snapshot(target_date=r["date"], period_label=r["date"])
        oi, ni = r["inflation_score"], new.get("inflation")
        oq, nq = r["quadrant"], new.get("quadrant")
        if ni is None:
            continue
        flag = ""
        if oq != nq:
            flips += 1
            flag = "↕ 분면 전환"
        elif oi is not None and (oi > 0) != (ni > 0):
            flag = "· 인플레 부호 전환"
        oi_s = f"{oi:+.2f}" if oi is not None else "—"
        print(f"{r['date']:12s} {oi_s:>7s}→{ni:+.2f}    "
              f"{str(oq):>5s}→{str(nq):<5s}  {flag}")
    print(f"\n분면 전환 예상: {flips}/{len(rows)}일. 실제 적용은 --apply 필요.")
    return 0


def main(argv: list[str]) -> int:
    if "--apply" not in argv:
        return _preview()

    from maintenance_guard import prepare_maintenance_apply
    from analyzers.period_analytics import backfill_period_snapshots

    preflight = prepare_maintenance_apply("rebuild_period_snapshots")
    print(f"[사전 백업] {preflight.backup_path}")
    print("═" * 60)
    print("  period_snapshot 4분면 좌표 전량 재계산 (Phase 21-④b)")
    print("  인플레 축 v2(실현 CPI/PCE YoY 편입) 반영 + 거품 이력 보존")
    print("═" * 60)
    res = backfill_period_snapshots(force=True, verbose=True)
    print(f"\n재계산: {res['filled']}일  오류/미산출: {res['errors']}일")
    print("※ 거품 z 보존됨. 라이브 4분면(대시보드)은 즉시 v2 반영.")
    print("  향후 일별 스냅샷은 collect_all 이 자동 v2 산출.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
