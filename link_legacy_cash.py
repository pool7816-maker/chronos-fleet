# ══════════════════════════════════════════════════════════════════════
# link_legacy_cash.py — F 레거시 거래 그룹 연결 (1회성 마이그 도구)
#
# trade_group_id/leg_type 가 NULL 인 기존 거래에 그룹·leg 부여:
#   · 비-CASH 자산행 → leg_type=ASSET
#   · CASH [자동현금동기화] → AUTO_CASH (같은 날·금액 자산과 **유일 매칭 시만** 연결)
#   · CASH [현금] 순수 입출금(REBAL/REPLACE 제외) → EXTERNAL_CASH
#   · 매칭 후보가 0/다수(모호) → legacy_unlinked 로 보고(연결 안 함, 손상 없음)
#
# 사용:  python -X utf8 link_legacy_cash.py            # --dry (미리보기)
#        python -X utf8 link_legacy_cash.py --apply    # 실제 적용
# ══════════════════════════════════════════════════════════════════════

import re
import sys
import uuid

from database import get_connection
from schema_migrations import require_schema_compatible


_AUTO_RE = re.compile(r"\[자동현금동기화\]")
_INTERNAL_RE = re.compile(r"\[자동현금동기화\]|\[REBAL\]|\[REPLACE\]")
_DEPOSIT_RE = re.compile(r"\[현금\]")


def _classify(con):
    rows = con.execute(
        "SELECT rowid, date, ticker, amount_krw, memo, trade_group_id, leg_type "
        "FROM trades ORDER BY date ASC, rowid ASC").fetchall()
    assets, autocash, external, skip = [], [], [], 0
    for rid, d, tk, amt, memo, gid, leg in rows:
        if gid or leg:                       # 이미 그룹/leg 있음 → 건드리지 않음
            skip += 1
            continue
        memo = memo or ""
        if tk != "CASH":
            assets.append((rid, d, amt))
        elif _AUTO_RE.search(memo):
            autocash.append((rid, d, amt))
        elif _DEPOSIT_RE.search(memo) and not _INTERNAL_RE.search(memo):
            external.append(rid)
        # REBAL/REPLACE 등 내부 현금이동은 leg_type NULL 유지(TWR memo 폴백)
    return assets, autocash, external, skip


def link_legacy_cash(apply: bool = False) -> dict:
    require_schema_compatible()
    con = get_connection()
    try:
        assets, autocash, external, skip = _classify(con)
        # (date, amount_krw) → [autocash rowid...]
        cash_idx = {}
        for rid, d, amt in autocash:
            cash_idx.setdefault((d, amt), []).append(rid)

        linked, unlinked, asset_only = [], [], []
        used_cash = set()
        plans = []     # (asset_rid, cash_rid|None, group_id)

        for a_rid, d, amt in assets:
            cands = [c for c in cash_idx.get((d, amt), []) if c not in used_cash]
            gid = uuid.uuid4().hex
            if len(cands) == 1:
                used_cash.add(cands[0])
                plans.append((a_rid, cands[0], gid))
                linked.append((a_rid, cands[0]))
            elif len(cands) == 0:
                plans.append((a_rid, None, gid))
                asset_only.append(a_rid)
            else:
                # 모호(같은 날 같은 금액 자동현금 다수) → 연결 보류·보고
                plans.append((a_rid, None, gid))
                unlinked.append({"asset_rowid": a_rid, "date": d,
                                 "amount_krw": amt, "candidates": cands})

        if apply:
            for a_rid, c_rid, gid in plans:
                con.execute("UPDATE trades SET trade_group_id=?, leg_type='ASSET' "
                            "WHERE rowid=?", (gid, a_rid))
                if c_rid is not None:
                    con.execute("UPDATE trades SET trade_group_id=?, leg_type='AUTO_CASH' "
                                "WHERE rowid=?", (gid, c_rid))
            for rid in external:
                con.execute("UPDATE trades SET trade_group_id=?, leg_type='EXTERNAL_CASH' "
                            "WHERE rowid=?", (uuid.uuid4().hex, rid))
            con.commit()

        return {"apply": apply, "skipped_already_grouped": skip,
                "assets": len(assets), "linked_pairs": len(linked),
                "asset_only": len(asset_only), "external_cash": len(external),
                "ambiguous_unlinked": unlinked}
    finally:
        con.close()


if __name__ == "__main__":
    apply = "--apply" in sys.argv
    if apply:
        from maintenance_guard import prepare_maintenance_apply
        preflight = prepare_maintenance_apply("link_legacy_cash")
        print(f"[사전 백업] {preflight.backup_path}")
    res = link_legacy_cash(apply=apply)
    print(f"\n[link_legacy_cash] {'APPLY' if apply else 'DRY-RUN'}")
    print(f"  이미 그룹 있음(건너뜀): {res['skipped_already_grouped']}")
    print(f"  자산행: {res['assets']} / 자산↔자동현금 연결: {res['linked_pairs']} "
          f"/ 자산 단독: {res['asset_only']} / 외부현금(입출금): {res['external_cash']}")
    if res["ambiguous_unlinked"]:
        print(f"  ⚠️ 모호(legacy_unlinked) {len(res['ambiguous_unlinked'])}건 — 수동 확인:")
        for u in res["ambiguous_unlinked"]:
            print(f"    asset rowid={u['asset_rowid']} {u['date']} "
                  f"₩{u['amount_krw']} 후보 {u['candidates']}")
    if not apply:
        print("\n  → 실제 적용: python -X utf8 link_legacy_cash.py --apply")
