"""Read the position ledger on both sides of a reported split day."""

from datetime import date, timedelta
import math
import sqlite3

from analyzers.position_checkpoint import load_checkpoints
from analyzers.position_ledger import _EPS, build_positions
from broker_history_reconciliation import MAX_ROWS
from broker_native_costs import enrich


_FIELDS = ("id", "date", "ticker", "action", "quantity", "price", "amount_krw")
_SIDES = {"OUT_SIDE": "out_quantity", "IN_SIDE": "in_quantity"}
_UNAVAILABLE = {
    "before": "UNAVAILABLE", "report_day": "UNAVAILABLE", "later_checkpoint": None,
    "prior_recorded_lots": None, "prior_lots_with_krw_basis": None, "prior_checkpoint": None,
    "same_day_trade_rows": None,
}


def _side(position, errors, pair):
    if errors or (position is not None and not math.isfinite(position.quantity)):
        return "UNAVAILABLE"
    if position is None or position.quantity <= _EPS:
        return "NO_POSITION"
    matches = [side for side, field in _SIDES.items()
               if math.isclose(position.quantity, float(pair[field]), rel_tol=0, abs_tol=_EPS)]
    if len(matches) > 1:
        return "UNAVAILABLE"
    return matches[0] if matches else "OTHER"


def _pair_context(con, pair, checkpoints):
    ticker, day = pair["ticker"], pair["day"]
    before_day = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    trades = con.execute(
        "SELECT id,date,ticker,action,quantity,price,amount_krw FROM trades "
        "WHERE ticker=? AND date<=? ORDER BY date,id LIMIT ?",
        (ticker, day, MAX_ROWS + 1),
    ).fetchall()
    if len(trades) > MAX_ROWS:
        raise ValueError("SPLIT_BOOK_ROW_LIMIT")
    history = enrich(con, [dict(zip(_FIELDS, row)) for row in trades])
    ticker_checkpoints = {ticker: checkpoints.get(ticker, [])}
    before = build_positions(history, as_of_date=before_day, checkpoints=ticker_checkpoints)
    at_close = build_positions(history, as_of_date=day, checkpoints=ticker_checkpoints)
    prior_position = before.positions.get(ticker)
    lots = [lot for lot in prior_position.lots if lot.trade_id is not None] if prior_position else []
    basis_rows = sum(lot.price_krw is not None and math.isfinite(lot.price_krw) and lot.price_krw > 0 for lot in lots)
    return {
        "before": _side(prior_position, before.errors, pair),
        "report_day": _side(at_close.positions.get(ticker), at_close.errors, pair),
        "later_checkpoint": any(row["as_of_date"] > day for row in ticker_checkpoints[ticker]),
        "prior_checkpoint": any(row["as_of_date"] < day for row in ticker_checkpoints[ticker]),
        "prior_recorded_lots": None if before.errors else len(lots),
        "prior_lots_with_krw_basis": None if before.errors else basis_rows,
        "same_day_trade_rows": sum(row["date"] == day for row in history),
    }


def with_split_book_context(review, con):
    """Attach date-scoped numerical observations inside the existing read snapshot."""
    if not review["split_pairs"]:
        return review
    try:
        checkpoints = load_checkpoints(con)
    except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error):
        checkpoints = None
    pairs = []
    for pair in review["split_pairs"]:
        try:
            book = _pair_context(con, pair, checkpoints) if checkpoints is not None else dict(_UNAVAILABLE)
        except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error, OverflowError):
            book = dict(_UNAVAILABLE)
        pairs.append({**pair, "book": book})
    return {**review, "split_pairs": pairs}
