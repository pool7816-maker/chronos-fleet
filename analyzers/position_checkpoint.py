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

import math


def _validated_checkpoint_values(ticker, as_of_date, quantity, cost_krw, cost_usd):
    from database import validate_kst_iso_date

    ticker_key = str(ticker or "").strip().upper()
    if not ticker_key or ticker_key in {"CASH", "CASH_EQUIV"}:
        raise ValueError("position checkpoint requires a security ticker")
    normalized_date = validate_kst_iso_date(
        as_of_date, field_name="position checkpoint date")
    parsed_quantity = float(quantity)
    if not math.isfinite(parsed_quantity) or parsed_quantity < 0:
        raise ValueError(
            "position checkpoint quantity must be finite and non-negative")

    def _cost(value, field_name):
        if value in (None, ""):
            return None
        parsed = float(value)
        if not math.isfinite(parsed) or parsed < 0:
            raise ValueError(f"{field_name} must be finite and non-negative")
        return parsed

    return (
        ticker_key,
        normalized_date,
        parsed_quantity,
        _cost(cost_krw, "position checkpoint cost_krw"),
        _cost(cost_usd, "position checkpoint cost_usd"),
    )


def load_checkpoints(con=None) -> dict:
    """{ticker: [{as_of_date, quantity, cost_krw, cost_usd}, ...]} (날짜 오름차순).

    조회 오류는 빈 체크포인트로 위장하지 않고 호출자에게 전파한다. 체크포인트는
    보유·세금 보정의 권위 입력이므로 실패 시 계산도 함께 fail-closed해야 한다.
    """
    from database import get_connection, kst_today
    own = con is None
    if own:
        con = get_connection()
    try:
        rows = con.execute(
            "SELECT ticker, as_of_date, quantity, cost_krw, cost_usd FROM position_checkpoint "
            "WHERE as_of_date <= ? ORDER BY ticker, as_of_date ASC",
            (kst_today().isoformat(),),
        ).fetchall()
    finally:
        if own:
            con.close()
    out: dict = {}
    for tk, d, qty, ck, cu in rows:
        tk, d, qty, ck, cu = _validated_checkpoint_values(tk, d, qty, ck, cu)
        out.setdefault(tk, []).append(
            {"as_of_date": d, "quantity": qty, "cost_krw": ck, "cost_usd": cu})
    return out


def set_checkpoint_in_transaction(con, ticker, as_of_date, quantity, cost_krw=None,
                                  cost_usd=None, source="manual", note=""):
    """Join the owning writer transaction; no connection, commit or refresh."""
    from database import _now_kst, mark_portfolio_snapshot_dirty
    if not con.in_transaction:
        raise ValueError("owning transaction required")
    ticker, as_of_date, quantity, cost_krw, cost_usd = _validated_checkpoint_values(
        ticker, as_of_date, quantity, cost_krw, cost_usd)
    con.execute("""
        INSERT INTO position_checkpoint
            (ticker, as_of_date, quantity, cost_krw, cost_usd, source, note, created_at)
        VALUES (?,?,?,?,?,?,?,?)
        ON CONFLICT(ticker, as_of_date) DO UPDATE SET
            quantity=excluded.quantity, cost_krw=excluded.cost_krw,
            cost_usd=excluded.cost_usd, source=excluded.source, note=excluded.note
    """, (ticker, as_of_date, quantity, cost_krw, cost_usd, source, note, _now_kst()))
    mark_portfolio_snapshot_dirty(con=con)
    if con.execute("UPDATE trades_revision SET rev=rev+1 WHERE id=1").rowcount != 1:
        raise RuntimeError("portfolio input revision unavailable")
    return True


def delete_checkpoint_in_transaction(con, ticker, as_of_date):
    from database import mark_portfolio_snapshot_dirty, validate_kst_iso_date
    if not con.in_transaction:
        raise ValueError("owning transaction required")
    ticker = str(ticker or "").strip().upper()
    if not ticker or ticker in {"CASH", "CASH_EQUIV"}:
        raise ValueError("position checkpoint requires a security ticker")
    as_of_date = validate_kst_iso_date(as_of_date, field_name="position checkpoint date")
    if not con.execute("DELETE FROM position_checkpoint WHERE ticker=? AND as_of_date=?",
                       (ticker, as_of_date)).rowcount:
        return False
    mark_portfolio_snapshot_dirty(con=con)
    if con.execute("UPDATE trades_revision SET rev=rev+1 WHERE id=1").rowcount != 1:
        raise RuntimeError("portfolio input revision unavailable")
    return True


def set_checkpoint(ticker: str, as_of_date: str, quantity: float,
                   cost_krw: float | None = None, cost_usd: float | None = None,
                   source: str = "manual", note: str = "") -> bool:
    """기준점 upsert. USD는 주당 보유 평단, KRW는 총 세금 원가다."""
    from database import db_session
    try:
        ticker, as_of_date, quantity, cost_krw, cost_usd = _validated_checkpoint_values(
            ticker, as_of_date, quantity, cost_krw, cost_usd)
        with db_session(write=True) as con:
            return set_checkpoint_in_transaction(con, ticker, as_of_date, quantity,
                                                 cost_krw, cost_usd, source, note)
    except Exception as e:
        print(f"[position_checkpoint] set 실패: {e}")
        return False


def delete_checkpoint(ticker: str, as_of_date: str) -> bool:
    from database import db_session
    try:
        ticker, as_of_date, _, _, _ = _validated_checkpoint_values(ticker, as_of_date, 0, None, None)
        with db_session(write=True) as con:
            return delete_checkpoint_in_transaction(con, ticker, as_of_date)
    except Exception as e:
        print(f"[position_checkpoint] delete 실패: {e}")
        return False


def list_checkpoints() -> list[dict]:
    """UI 표시용 평면 목록(최신 날짜순). 조회 오류는 호출자에게 전파한다."""
    from database import get_connection, kst_today
    con = get_connection()
    try:
        rows = con.execute(
            "SELECT ticker, as_of_date, quantity, cost_krw, cost_usd, source, note "
            "FROM position_checkpoint WHERE as_of_date <= ? "
            "ORDER BY as_of_date DESC, ticker ASC",
            (kst_today().isoformat(),),
        ).fetchall()
    finally:
        con.close()
    result = []
    for row in rows:
        ticker, as_of_date, quantity, cost_krw, cost_usd = (
            _validated_checkpoint_values(*row[:5]))
        result.append({
            "ticker": ticker, "as_of_date": as_of_date, "quantity": quantity,
            "cost_krw": cost_krw, "cost_usd": cost_usd,
            "source": row[5], "note": row[6],
        })
    return result
