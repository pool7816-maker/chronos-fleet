"""Reconcile published cash and securities movements without classifying capital flows."""

from collections import Counter
from decimal import Decimal
import sqlite3

from broker_history_projection import MERITZ_KINDS, TOSS_KINDS
from broker_history_reconciliation import MAX_ROWS, _decimal
from broker_meritz_history import _integer, _number
from broker_meritz_settlement import text


SOURCE_STATUS_LABELS = {
    "TOSS_SETTLED": "결제 보고 순액",
    "MERITZ_REPORTED": "입금 보고",
    "MERITZ_KRW_DELTA_MATCH": "보고액과 원화 잔고 증가액 일치",
    "SECURITIES_REPORTED": "증권 대체 보고",
    "CANCELLED": "취소 보고",
    "CANCELLATION_REVIEW": "같은 날 취소 내역 대조 필요",
    "UNSETTLED": "결제 보류",
    "SOURCE_UNVERIFIED": "거래 근거 확인 필요",
}
LEDGER_STATUS_LABELS = {
    "POSSIBLE_MATCH": "같은 날·방향·USD 금액 일치 후보",
    "AMBIGUOUS_MATCH": "일치 후보가 겹침",
    "NO_CANDIDATE": "동일 조건 원장 후보 없음",
    "NOT_COMPARABLE": "비교 근거 부족",
}
CLASSIFICATION_LABELS = {
    "COUNTERPART_UNVERIFIED": "내부·외부 구분 보류",
    "SECURITIES_TRANSFER": "증권 대체",
    "NOT_APPLICABLE": "해당 없음",
}

_KINDS = {"DEPOSIT", "WITHDRAWAL", "TRANSFER"}
_TOSS_DIRECTIONS = {"DEPOSIT": "IN", "WITHDRAWAL": "OUT",
                    "SECURITIES_TRANSFER_IN": "IN", "SECURITIES_TRANSFER_OUT": "OUT"}
_MERITZ_DIRECTIONS = {"1": "IN", "2": "OUT"}


def _meritz_amount(value):
    try:
        amount = _number(value)
    except ValueError:
        return None
    # Nineteen reported whole digits and up to eight decimal places retain
    # exact differences under the standard Decimal precision.
    if 0 <= amount < Decimal("10000000000000000000") and amount.as_tuple().exponent >= -8:
        return amount
    return None


def _meritz_krw_delta_matches(rows, serials, index, amount):
    if index == 0 or serials[index - 1] + 1 != serials[index]:
        return False
    prior, row = rows[index - 1], rows[index]
    if (prior["cncl_yn"] != "N" or row.get("crcd") not in (None, "", "KRW")
            or _meritz_amount(row.get("frcr_tr_amt")) != 0):
        return False
    before, after = (_meritz_amount(item.get("tfam_nwrm")) for item in (prior, row))
    return before is not None and before > 0 and after is not None and after - before == amount


def _row(provider, day, kind, direction, currency, amount, status):
    if status == "CANCELLED":
        classification = "NOT_APPLICABLE"
    else:
        classification = "SECURITIES_TRANSFER" if kind == "TRANSFER" else "COUNTERPART_UNVERIFIED"
    return {"provider": provider, "day": day, "kind": kind, "direction": direction,
            "currency": currency, "reported_amount": amount, "source_status": status,
            "classification": classification, "ledger_status": "NOT_COMPARABLE", "ledger_candidates": None}


def _meritz_rows(rows_by_day):
    for day, rows in rows_by_day.items():
        serials = [_integer(row["tran_srno"]) for row in rows]
        ordered = all(serials) and sorted(set(serials)) == serials
        cancelled_deposit = any(row["smcd"] == "102010" and row["cncl_yn"] == "Y" for row in rows)
        for index, row in enumerate(rows):
            kind = MERITZ_KINDS.get((row["smcd"], row["smcd_name"]))
            if kind not in _KINDS:
                continue
            if row["tr_date"] != day.replace("-", ""):
                raise ValueError("CASH_FLOW_MERITZ_DAY")
            direction = _MERITZ_DIRECTIONS.get(row["io_cls_code"])
            amount = _meritz_amount(row.get("tr_amt")) if kind == "DEPOSIT" else None
            if row["cncl_yn"] == "Y":
                status = "CANCELLED"
            elif kind == "TRANSFER":
                status = "SECURITIES_REPORTED"
            elif direction != "IN" or not amount:
                status = "SOURCE_UNVERIFIED"
            elif ordered and not cancelled_deposit and _meritz_krw_delta_matches(rows, serials, index, amount):
                status = "MERITZ_KRW_DELTA_MATCH"
            else:
                status = "MERITZ_REPORTED"
            yield _row("meritz", day, kind, direction, "KRW" if amount is not None else None,
                       text(amount) if amount is not None else None, status)


def _toss_rows(rows_by_day):
    for day, rows in rows_by_day.items():
        cancellations = {(row["transactionType"], row["currency"], _toss_amount(row))
                         for row in rows if row["isCancellation"] is True}
        for row in rows:
            code = row["transactionType"]
            kind = TOSS_KINDS.get(code)
            if kind not in _KINDS:
                continue
            if row["settlementDate"] != day:
                raise ValueError("CASH_FLOW_TOSS_DAY")
            direction = _TOSS_DIRECTIONS[code]
            amount = _toss_amount(row) if kind != "TRANSFER" else None
            value = row.get("currency")
            currency = value if amount is not None and value in ("KRW", "USD") else None
            if row["isCancellation"] is True:
                status = "CANCELLED"
            elif row["settled"] is not True:
                status = "UNSETTLED"
            elif kind == "TRANSFER":
                status = "SECURITIES_REPORTED"
            elif currency and amount is not None and amount > 0:
                cancellation_matches = (code, currency, amount) in cancellations or (code, currency, None) in cancellations
                status = "CANCELLATION_REVIEW" if cancellation_matches else "TOSS_SETTLED"
            else:
                status = "SOURCE_UNVERIFIED"
            yield _row("toss", day, kind, direction, currency, text(amount) if amount is not None else None, status)


def _toss_amount(row):
    amount = _decimal(row.get("netAmount"))
    return None if amount is None else Decimal(amount)


def _ledger_keys(connection, first, last):
    counts = Counter()
    rows = connection.execute(
        "SELECT date,action,quantity FROM trades "
        "WHERE ticker='CASH' AND leg_type='EXTERNAL_CASH' AND price=1 AND date BETWEEN ? AND ? LIMIT ?",
        (first, last, MAX_ROWS + 1),
    ).fetchall()
    if len(rows) > MAX_ROWS:
        raise ValueError("CASH_FLOW_LEDGER_LIMIT")
    for day, action, quantity in rows:
        direction = {"BUY": "IN", "SELL": "OUT"}.get(action)
        amount = _decimal(quantity, ledger=True)
        if direction and amount is not None and Decimal(amount) > 0:
            counts[(day, direction, Decimal(amount))] += 1
    return counts


def build_review(meritz_days, toss_days, connection, *, through_day, coverage):
    """Same-day USD book matches are duplicate-check candidates, never identity proof."""
    rows = sorted([*_meritz_rows(meritz_days), *_toss_rows(toss_days)], key=lambda row: row["day"], reverse=True)
    if len(rows) > MAX_ROWS:
        raise ValueError("CASH_FLOW_SOURCE_LIMIT")
    comparable = [(row, (row["day"], row["direction"], Decimal(row["reported_amount"]))) for row in rows
                  if row["source_status"] == "TOSS_SETTLED" and row["currency"] == "USD"]
    if comparable:
        source_keys = Counter(key for _, key in comparable)
        ledger_keys = _ledger_keys(connection, min(key[0] for key in source_keys), through_day)
        for row, key in comparable:
            candidates = ledger_keys[key]
            row["ledger_candidates"] = candidates
            if candidates == 0:
                row["ledger_status"] = "NO_CANDIDATE"
            elif candidates == 1 and source_keys[key] == 1:
                row["ledger_status"] = "POSSIBLE_MATCH"
            else:
                row["ledger_status"] = "AMBIGUOUS_MATCH"

    kinds = Counter(row["kind"] for row in rows)
    statuses = Counter(row["source_status"] for row in rows)
    matches = Counter(row["ledger_status"] for row in rows)
    return {"status": "READY", "read_only": True, "through_day": through_day, "coverage": coverage,
            "counts": {"deposits": kinds["DEPOSIT"], "withdrawals": kinds["WITHDRAWAL"],
                       "security_transfers": kinds["TRANSFER"], "settled_toss_cash": statuses["TOSS_SETTLED"],
                       "meritz_krw_delta_matches": statuses["MERITZ_KRW_DELTA_MATCH"],
                       "possible_ledger_matches": matches["POSSIBLE_MATCH"],
                       "ambiguous_ledger_matches": matches["AMBIGUOUS_MATCH"]},
            "rows": rows}


def load_review():
    from broker_meritz_native_history import load_native_days, load_toss_native_days
    from broker_refresh import read_refresh_marker
    from broker_security_movement_review import build_security_review
    from broker_split_book_review import with_split_book_context
    from decision_snapshot import active_connection
    from platform_api_core import readonly_snapshot

    try:
        start = read_refresh_marker()
        if start["status"] != "AVAILABLE":
            raise ValueError("CASH_FLOW_PUBLICATION_REQUIRED")
        meritz, symbols, meritz_through, meritz_missing = load_native_days(
            event_kinds=_KINDS | {"CORPORATE_ACTION"},
        )
        toss, toss_through, toss_missing = load_toss_native_days(event_kinds=_KINDS | {"TRADE"})
        if meritz_through != toss_through:
            raise ValueError("CASH_FLOW_THROUGH_DAY")
        coverage = [{"provider": "meritz", "through_day": meritz_through, "missing_days": meritz_missing},
                    {"provider": "toss", "through_day": toss_through, "missing_days": toss_missing}]
        securities = build_security_review(meritz, toss, symbols, meritz_complete=meritz_missing == 0,
                                           toss_complete=toss_missing == 0)

        def read_in_snapshot(connection):
            result = build_review(meritz, toss, connection, through_day=meritz_through, coverage=coverage)
            result["security_review"] = with_split_book_context(securities, connection)
            return result

        connection = active_connection()
        if connection is not None:
            result = read_in_snapshot(connection)
        else:
            with readonly_snapshot() as scope:
                result = read_in_snapshot(scope.connection)
        if read_refresh_marker() != start:
            raise ValueError("CASH_FLOW_PUBLICATION_CHANGED")
        return result
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RuntimeError, sqlite3.Error):
        return {"status": "UNAVAILABLE", "read_only": True, "through_day": None,
                "coverage": [], "counts": None, "rows": []}
