# ══════════════════════════════════════════════════════════════════════
# migrate_invest_tags.py
#
# 기존 매매기록 중 CASH 티커가 아닌 BUY/SELL 기록에
# [INVEST] 태그가 없으면 일괄 추가합니다. (1회성 마이그레이션)
#
# 사용법:
#   python migrate_invest_tags.py          # 실제 적용
#   python migrate_invest_tags.py --dry    # 미리보기만 (DB 변경 없음)
# ══════════════════════════════════════════════════════════════════════

import sys
from database import get_connection

DRY_RUN = "--dry" in sys.argv

def run():
    con = get_connection()

    # CASH 티커가 아니고 memo에 태그([INVEST]/[REBAL]/[REPLACE]/[자동현금동기화])가 없는 BUY/SELL 조회
    rows = con.execute("""
        SELECT rowid, date, ticker, action, memo
        FROM trades
        WHERE ticker != 'CASH'
          AND (memo IS NULL
               OR (
                   memo NOT LIKE '%[INVEST]%'
               AND memo NOT LIKE '%[REBAL]%'
               AND memo NOT LIKE '%[REPLACE]%'
               AND memo NOT LIKE '%[자동현금동기화]%'
               AND memo NOT LIKE '%[SATELLITE]%'
               ))
        ORDER BY date ASC
    """).fetchall()

    print(f"태그 없는 매매 기록: {len(rows)}건")
    print(f"{'─'*60}")

    for row in rows:
        rowid, date, ticker, action, memo = row
        old_memo = memo or ""
        new_memo = f"[INVEST] {old_memo}".strip()
        print(f"  [{rowid}] {date} | {ticker} {action} | '{old_memo}' → '{new_memo}'")

    print(f"{'─'*60}")

    if DRY_RUN:
        print("--dry 모드: DB 변경 없음.")
        con.close()
        return

    if not rows:
        print("처리할 항목이 없습니다.")
        con.close()
        return

    confirm = input(f"\n총 {len(rows)}건에 [INVEST] 태그를 추가합니다. 계속하시겠습니까? (y/n): ")
    if confirm.strip().lower() != "y":
        print("취소되었습니다.")
        con.close()
        return

    for row in rows:
        rowid, date, ticker, action, memo = row
        old_memo = memo or ""
        new_memo = f"[INVEST] {old_memo}".strip()
        con.execute("UPDATE trades SET memo = ? WHERE rowid = ?", (new_memo, rowid))

    con.commit()
    con.close()
    print(f"\n✅ {len(rows)}건 [INVEST] 태그 추가 완료.")


if __name__ == "__main__":
    run()
