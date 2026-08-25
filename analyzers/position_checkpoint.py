# ══════════════════════════════════════════════════════════════════════
# analyzers/position_checkpoint.py — T3 보유 기준점(증권사 보정)
#
# 증권사 명세 기준 "이 날짜에 T를 N주(취득원가 ₩C) 보유" 또는 "보유 0"을 입력해
# 세금 추정 엔진의 over_sell 오염을 끝내고(epoch) 정확도를 복원한다.
#   · zero 체크포인트(qty=0): 그 이전 over_sell 오염 종료(이후 새 매수부터 깨끗).
#   · opening 체크포인트(qty>0, cost_krw): FIFO 시작 로트(EXACT) 주입 = 누락 매수 복원.
# build_tax_estimate(checkpoints=...) 가 소비.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations


def load_checkpoints(con=None) -> dict:
    """{ticker: [{as_of_date, quantity, cost_krw, cost_usd}, ...]} (날짜 오름차순). 실패 시 {}."""
    from database import get_connection
    own = con is None
    if own:
        con = get_connection()
    try:
        rows = con.execute(
            "SELECT ticker, as_of_date, quantity, cost_krw, cost_usd FROM position_checkpoint "
            "ORDER BY ticker, as_of_date ASC").fetchall()
    except Exception:
        return {}
    finally:
        if own:
            con.close()
    out: dict = {}
    for tk, d, qty, ck, cu in rows:
        out.setdefault(tk, []).append(
            {"as_of_date": d, "quantity": qty, "cost_krw": ck, "cost_usd": cu})
    return out


def set_checkpoint(ticker: str, as_of_date: str, quantity: float,
                   cost_krw: float | None = None, cost_usd: float | None = None,
                   source: str = "manual", note: str = "") -> bool:
    """기준점 upsert (P2 통합 — 보유+세금).
    quantity=0 이면 zero(오염 종료), >0 이면 opening(cost_usd=보유 평단/세금 cost_krw 권장)."""
    from database import db_session, mark_portfolio_snapshot_dirty, _now_kst
    try:
        with db_session(write=True) as con:
            con.execute("""
                INSERT INTO position_checkpoint
                    (ticker, as_of_date, quantity, cost_krw, cost_usd, source, note, created_at)
                VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(ticker, as_of_date) DO UPDATE SET
                    quantity=excluded.quantity, cost_krw=excluded.cost_krw,
                    cost_usd=excluded.cost_usd, source=excluded.source, note=excluded.note
            """, (ticker.strip().upper(), as_of_date, float(quantity),
                  (float(cost_krw) if cost_krw not in (None, "") else None),
                  (float(cost_usd) if cost_usd not in (None, "") else None),
                  source, note, _now_kst()))
            mark_portfolio_snapshot_dirty(con=con)
        return True
    except Exception as e:
        print(f"[position_checkpoint] set 실패: {e}")
        return False


def delete_checkpoint(ticker: str, as_of_date: str) -> bool:
    from database import db_session, mark_portfolio_snapshot_dirty
    try:
        with db_session(write=True) as con:
            cur = con.execute(
                "DELETE FROM position_checkpoint WHERE ticker=? AND as_of_date=?",
                (ticker.strip().upper(), as_of_date),
            )
            if cur.rowcount == 0:
                return False
            mark_portfolio_snapshot_dirty(con=con)
        return True
    except Exception as e:
        print(f"[position_checkpoint] delete 실패: {e}")
        return False


def list_checkpoints() -> list[dict]:
    """UI 표시용 평면 목록(최신 날짜순)."""
    from database import get_connection
    con = get_connection()
    try:
        rows = con.execute(
            "SELECT ticker, as_of_date, quantity, cost_krw, cost_usd, source, note "
            "FROM position_checkpoint ORDER BY as_of_date DESC, ticker ASC").fetchall()
    except Exception:
        return []
    finally:
        con.close()
    return [{"ticker": r[0], "as_of_date": r[1], "quantity": r[2],
             "cost_krw": r[3], "cost_usd": r[4], "source": r[5], "note": r[6]} for r in rows]
