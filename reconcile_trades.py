# ══════════════════════════════════════════════════════════════════════
# reconcile_trades.py — P28-M2: 증권사 체결 CSV vs trades 대사 (보고 전용)
#
# 수동 입력 오류(over_sell 15건 사태의 근원)를 구조적으로 적발.
# **자동 수정 없음** — 차이 리포트만 (수정은 04_trades 에서 사령관 손으로).
#
# CSV 계약 (헤더 필수, UTF-8):
#   date,ticker,action,quantity
#   2026-07-01,QLD,BUY,3.5
#   (action: BUY/SELL 또는 구매/판매 — 한글 자동 변환. 추가 열은 무시.)
#
# 사용:
#   python -X utf8 reconcile_trades.py broker.csv            # 전체 기간
#   python -X utf8 reconcile_trades.py broker.csv 2026-06-01 # 이 날짜 이후만
# ══════════════════════════════════════════════════════════════════════

import csv
import sys
from collections import defaultdict

_EPS = 1e-6
_ACTION_MAP = {"구매": "BUY", "매수": "BUY", "판매": "SELL", "매도": "SELL",
               "BUY": "BUY", "SELL": "SELL"}


def load_broker_csv(path: str) -> list[dict]:
    """CSV 계약 파싱 — 잘못된 행은 건너뛰되 보고."""
    rows, bad = [], 0
    with open(path, encoding="utf-8-sig") as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            try:
                act = _ACTION_MAP[(r.get("action") or "").strip().upper()
                                  if (r.get("action") or "").strip().upper()
                                  in _ACTION_MAP else (r.get("action") or "").strip()]
                rows.append({"date": (r["date"] or "").strip()[:10],
                             "ticker": (r["ticker"] or "").strip().upper(),
                             "action": act,
                             "quantity": float(r["quantity"])})
            except (KeyError, ValueError, TypeError):
                bad += 1
                print(f"  ⚠️ {i}행 파싱 불가 — 스킵: {dict(r)}")
    if bad:
        print(f"  ⚠️ 스킵 {bad}행 (헤더 계약: date,ticker,action,quantity)")
    return rows


def _agg(rows: list[dict]) -> dict:
    """(date,ticker,action) → 수량 합 (같은 날 분할 체결 합산 대사)."""
    out: dict = defaultdict(float)
    for r in rows:
        out[(r["date"], r["ticker"], r["action"])] += float(r["quantity"])
    return dict(out)


def reconcile(broker_rows: list[dict], db_rows: list[dict]) -> dict:
    """순수 대사 — {missing_in_db, missing_in_csv, qty_mismatch} (보고 전용)."""
    b, d = _agg(broker_rows), _agg(db_rows)
    missing_in_db = sorted(k for k in b if k not in d)
    missing_in_csv = sorted(k for k in d if k not in b)
    qty_mismatch = sorted(
        (k, b[k], d[k]) for k in b if k in d and abs(b[k] - d[k]) > _EPS)
    return {"missing_in_db": missing_in_db, "missing_in_csv": missing_in_csv,
            "qty_mismatch": qty_mismatch,
            "clean": not (missing_in_db or missing_in_csv or qty_mismatch)}


def load_db_trades(since: str | None = None) -> list[dict]:
    """trades (CASH·DIVIDEND·AUTO_CASH 제외 — 자산 체결만 대사)."""
    from database import get_connection
    sql = ("SELECT date, ticker, action, quantity FROM trades "
           "WHERE ticker != 'CASH' AND quantity IS NOT NULL "
           "AND COALESCE(leg_type,'') NOT IN ('DIVIDEND','AUTO_CASH')")
    args: list = []
    if since:
        sql += " AND date >= ?"
        args.append(since)
    con = get_connection()
    try:
        return [{"date": r[0][:10], "ticker": r[1], "action": r[2],
                 "quantity": float(r[3])}
                for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    since = sys.argv[2] if len(sys.argv) > 2 else None
    broker = load_broker_csv(sys.argv[1])
    if since:
        broker = [r for r in broker if r["date"] >= since]
    rep = reconcile(broker, load_db_trades(since))
    print(f"\n═══ 대사 결과 (CSV {len(broker)}건 기준"
          + (f", {since} 이후" if since else "") + ") ═══")
    if rep["clean"]:
        print("✅ 완전 일치 — 차이 없음")
        return 0
    for k in rep["missing_in_db"]:
        print(f"  ❌ DB 누락 (증권사에만 있음): {k[0]} {k[1]} {k[2]}")
    for k in rep["missing_in_csv"]:
        print(f"  ⚠️ CSV 에 없음 (DB 에만 있음): {k[0]} {k[1]} {k[2]}")
    for k, bq, dq in rep["qty_mismatch"]:
        print(f"  ⚠️ 수량 불일치: {k[0]} {k[1]} {k[2]} — CSV {bq} vs DB {dq}")
    print("\n→ 수정은 04_trades 에서 수동 (자동 수정 없음 — 증권사 자료가 진실)")
    return 2


if __name__ == "__main__":
    sys.exit(main())
