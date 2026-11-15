# ══════════════════════════════════════════════════════════════════════
# approve_oversell.py — S3 과거 over_sell 명시 승인 (1회성 도구)
#
# position_ledger 가 적발한 over_sell(매도 > 기록된 매수)을 dry-run 으로 보고하고,
# --apply 시 ledger_exception(reason='over_sell')에 승인 기록한다. 승인된 over_sell
# 만 보유 스냅샷에서 비치명 처리되고, **신규/미승인 over_sell 은 partial 차단**된다.
# (세금 tax_available 은 승인 무관 False — 증권사 자료가 정답)
#
# 사용:  python -X utf8 approve_oversell.py            # --dry (보고서)
#        python -X utf8 approve_oversell.py --apply    # 실제 승인
# ══════════════════════════════════════════════════════════════════════

import sys

from database import (get_connection, approve_ledger_exception,
                      get_approved_oversell_trade_ids)
from analyzers.position_ledger import build_positions
from schema_migrations import require_schema_compatible


def _load_trades():
    con = get_connection()
    try:
        rows = con.execute(
            "SELECT rowid, date, action, ticker, quantity, price, amount_krw "
            "FROM trades ORDER BY date ASC, rowid ASC").fetchall()
        from broker_native_costs import enrich
        return enrich(con, [{"id": r[0], "date": r[1], "action": r[2], "ticker": r[3],
                             "quantity": r[4], "price": r[5], "amount_krw": r[6]} for r in rows])
    finally:
        con.close()


def report():
    require_schema_compatible()
    res = build_positions(_load_trades())
    oversell = [e for e in res.errors if e.get("reason") == "over_sell"]
    approved = get_approved_oversell_trade_ids()
    return oversell, approved


if __name__ == "__main__":
    apply = "--apply" in sys.argv
    oversell, approved = report()

    tickers = sorted({e.get("ticker") for e in oversell})
    print(f"\n[approve_oversell] {'APPLY' if apply else 'DRY-RUN'}")
    print(f"  over_sell {len(oversell)}건 / 종목 {len(tickers)}종: {tickers}")
    print(f"  {'trade_id':>10} {'ticker':<8} {'date':<12} {'초과수량':>10} {'상태':>8}")
    for e in oversell:
        tid = e.get("trade_id")
        state = "승인됨" if tid in approved else "미승인"
        print(f"  {str(tid):>10} {str(e.get('ticker')):<8} {str(e.get('date')):<12} "
              f"{e.get('excess_qty'):>10} {state:>8}")

    if apply:
        from maintenance_guard import prepare_maintenance_apply
        preflight = prepare_maintenance_apply("approve_oversell")
        print(f"\n  [사전 백업] {preflight.backup_path}")
        n = 0
        for e in oversell:
            tid = e.get("trade_id")
            if tid is not None and tid not in approved:
                if approve_ledger_exception(tid, "over_sell",
                                            note=f"{e.get('ticker')} {e.get('date')} "
                                                 f"excess={e.get('excess_qty')}"):
                    n += 1
        print(f"\n  ✅ 신규 승인 {n}건 (ledger_exception 기록). 재수집 시 비치명 처리.")
    else:
        print("\n  → 검토 후 승인: python -X utf8 approve_oversell.py --apply")
        print("  ⚠️ 세금 추정치는 승인과 무관하게 'tax_available=False'(증권사 자료가 정답).")
