# ══════════════════════════════════════════════════════════════════════
# tax_shadow_diff.py — F-2a 세금 신규 원장 shadow 검증 (전환 전 진단)
#
# 신규 position_ledger(FIFO USD+KRW) 의 연도별 실현손익(KRW)을
# 기존 regime._calc_realized_gains 와 대조해 **차이를 진단 출력**한다.
# ⚠️ 둘 중 어느 쪽도 '정답'으로 핀 고정하지 않는다 — 정답은 **증권사 실현손익 자료**.
#   1) 본 스크립트로 신/구 차이 확인 → 2) 증권사 자료와 양쪽 비교 → 3) 원인 해소 후
#   F-2b 에서 소비처를 신규 원장으로 전환.
#
# 사용:  python -X utf8 tax_shadow_diff.py
# ══════════════════════════════════════════════════════════════════════

from database import get_connection
from analyzers.position_ledger import build_positions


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


def shadow_diff() -> dict:
    trades = _load_trades()
    res = build_positions(trades)
    new_by_year = res.realized_krw_by_year()

    # 기존 계산(연도별) — regime._calc_realized_gains
    from analyzers.regime import _calc_realized_gains
    years = sorted(new_by_year.keys())
    if not years:
        return {"years": [], "new": {}, "old": {}, "diff": {},
                "tax_available": res.tax_available, "errors": res.errors}
    old_by_year = {}
    for y in range(min(years), max(years) + 1):
        try:
            old_by_year[y] = _calc_realized_gains(y).get("realized_krw", 0.0)
        except Exception as e:
            old_by_year[y] = None
            print(f"  [경고] {y} 기존 계산 실패: {e}")

    all_years = sorted(set(new_by_year) | set(old_by_year))
    diff = {y: (new_by_year.get(y, 0.0) - (old_by_year.get(y) or 0.0))
            for y in all_years}
    return {"years": all_years, "new": new_by_year, "old": old_by_year,
            "diff": diff, "tax_available": res.tax_available, "errors": res.errors}


if __name__ == "__main__":
    r = shadow_diff()
    print("\n[tax_shadow_diff] 신규 원장(KRW) vs 기존 _calc_realized_gains")
    if not r["years"]:
        print("  실현 매도 이벤트 없음.")
    print(f"  세금 산출 가능(tax_available): {r['tax_available']}")
    if r["errors"]:
        print(f"  ⚠️ 원장 오류 {len(r['errors'])}건(초과매도/입력오류): {r['errors'][:5]}")
    print(f"\n  {'연도':>6} {'신규(KRW)':>16} {'기존(KRW)':>16} {'차이':>16}")
    for y in r["years"]:
        new_v = r["new"].get(y, 0.0)
        old_v = r["old"].get(y)
        d = r["diff"].get(y, 0.0)
        flag = "  ← 차이" if abs(d) > 1.0 else ""
        old_s = f"{old_v:,.0f}" if old_v is not None else "N/A"
        print(f"  {y:>6} {new_v:>16,.0f} {old_s:>16} {d:>16,.0f}{flag}")
    print("\n  → 차이가 있으면 증권사 자료와 양쪽 대조 후 원인 해소(그 전엔 전환 금지).")
