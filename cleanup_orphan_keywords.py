# ══════════════════════════════════════════════════════════════════════
# cleanup_orphan_keywords.py — orphan 키워드 9종 DB 정리 (2026-07-08)
#
# 읽기 경로 미사용으로 분류된(§37) market_indicators 잔재 삭제.
# 발표 중단 시리즈(TEDRATE/USSLIND) + 옛 복사본(수동 지표는 manual_indicators
# 가 정본 — market_indicators 쪽 복사본만 삭제).
#
# 사용:
#   python -X utf8 cleanup_orphan_keywords.py          # dry-run (미리보기)
#   python -X utf8 cleanup_orphan_keywords.py --apply  # 백업 후 실제 삭제
# ══════════════════════════════════════════════════════════════════════

import sys

ORPHAN_KEYWORDS = [
    "ATL_WAGE",            # ATLANTA_WAGE 로 대체된 구 키워드
    "BEI_SPREAD",          # 미배선
    "TNX_MONTHEND",        # 미배선
    "TEDRATE",             # 발표 중단 (2022-01, LIBOR 폐지 — §37 적발)
    "USSLIND",             # 발표 중단 (2020-02 — INDPRO_YOY 로 교체)
    # 수동 지표의 market_indicators 옛 복사본 (정본 = manual_indicators)
    "ISM_MANUFACTURING", "ISM_SERVICES", "Bull-Bear Spread", "BofA_FMS_CASH",
    # §47 미배선 확정 — 정본은 put_call_history (save_put_call).
    # market_indicators 쪽은 활성 기록자 없는 레거시 행만 잔존 (트리거 입력은
    # PC_EQUITY 뿐 — v2026.06.27 cadence 제거 주석 참조).
    "PC_INDEX",
]


def preview() -> list[tuple[str, int]]:
    from database import get_connection
    con = get_connection()
    try:
        out = []
        for kw in ORPHAN_KEYWORDS:
            n = con.execute(
                "SELECT COUNT(*) FROM market_indicators WHERE keyword=?",
                (kw,)).fetchone()[0]
            out.append((kw, int(n)))
        return out
    finally:
        con.close()


def apply_cleanup() -> int:
    """검증 완료 뒤 삭제. 반환: 삭제 행수."""
    from database import get_connection
    con = get_connection()
    try:
        total = 0
        for kw in ORPHAN_KEYWORDS:
            cur = con.execute(
                "DELETE FROM market_indicators WHERE keyword=?", (kw,))
            total += cur.rowcount
        con.commit()
        return total
    finally:
        con.close()


def main() -> int:
    rows = preview()
    print("═══ orphan 키워드 정리 (market_indicators) ═══")
    for kw, n in rows:
        print(f"  {kw:22s}: {n:6d}행")
    total = sum(n for _, n in rows)
    if "--apply" not in sys.argv:
        print(f"\n[dry-run] 총 {total}행 — 삭제하려면 --apply "
              f"(백업 자동 생성 후 진행)")
        return 0
    from maintenance_guard import prepare_maintenance_apply
    preflight = prepare_maintenance_apply("cleanup_orphan_keywords")
    print(f"  [사전 백업] {preflight.backup_path}")
    deleted = apply_cleanup()
    print(f"\n✅ 삭제 완료: {deleted}행 (백업 보존 — 복원은 backups/ 최근본)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
