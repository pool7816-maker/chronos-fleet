"""Explicit, bounded Toss FX history observations. Raw responses and rows are private.

A conversion appears as two currency rows. The published transaction schema has
no shared conversion ID, so this reader preserves each side without pairing it.
"""
from decimal import Decimal
import re
import time
from typing import Callable

from broker_toss_readonly import (
    SPEC_VERSION, TossReadonlyError, _Session, _day, _fail, _required, _transaction,
)


_FX_TYPES = ("EXCHANGE_IN", "EXCHANGE_OUT")
_PATH = "/api/v1/transactions"
_PAGE_SIZE = 100
_MAX_PAGES = 20
_MAX_ROWS = 1000


def _read_row(row, start, end, response_index, row_index):
    _transaction(row)
    if not start <= _day(row["settlementDate"], "TOSS_INVALID_RESPONSE") <= end:
        _fail("TOSS_OUTSIDE_REQUESTED_SCOPE")
    currency = row["currency"]
    expected_market = {"KRW": "KR", "USD": "US"}[currency]
    if (row["transactionType"] not in _FX_TYPES or row["marketCountry"] != expected_market
            or not row["settled"] or (currency == "KRW" and row["exchangeRate"] is not None)
            or any(row[name] is not None for name in
                   ("symbol", "assetClass", "isinCode", "quantity", "filledPrice"))):
        _fail()
    return {
        "response_index": response_index,
        "row_index": row_index,
        "transaction_type": row["transactionType"],
        "currency": currency,
        "amount": row["amount"],
        "net_amount": row["netAmount"],
        "commission": row["commission"],
        "tax": row["tax"],
        "exchange_rate": row["exchangeRate"],
        "settlement_date": row["settlementDate"],
        "transaction_time": row["transactionTime"],
        "settled": row["settled"],
        "is_cancellation": row["isCancellation"],
    }


def collect_fx_history(call: Callable, *, account_seq, from_date, to_date, max_pages=5):
    """Read the selected account's currency rows for an explicit KST date window.

    The callback owns HTTP authentication and network deadlines. Completion means
    cursor traversal ended for this query. Only the summary is safe to display.
    """
    start, end = _day(from_date), _day(to_date)
    if start > end:
        _fail("TOSS_INVALID_RANGE")
    if (type(account_seq) not in (str, int)
            or not re.fullmatch(r"[0-9]{1,19}", str(account_seq))
            or int(account_seq) >= 2**63):
        _fail("TOSS_INVALID_ACCOUNT")
    if type(max_pages) is not int or not 1 <= max_pages <= _MAX_PAGES:
        _fail("TOSS_INVALID_LIMIT")
    account_seq = int(account_seq)
    session = _Session(call, 60.0, time.monotonic)
    params = {
        "from": from_date, "to": to_date, "limit": _PAGE_SIZE,
        "transactionTypes": ",".join(_FX_TYPES),
    }
    rows, cursors, reason_codes = [], set(), []
    validated_pages = 0
    status = "FAILED"
    try:
        while validated_pages < max_pages:
            page = _required(
                session.get(_PATH, params, account_seq), ("transactions", "hasNext", "nextCursor")
            )
            transactions, more, cursor = page["transactions"], page["hasNext"], page["nextCursor"]
            if (not isinstance(transactions, list) or len(transactions) > _PAGE_SIZE
                    or type(more) is not bool):
                _fail()
            if more:
                if (not isinstance(cursor, str) or not 1 <= len(cursor) <= 4096
                        or cursor in cursors or any(ord(char) < 32 for char in cursor)):
                    _fail("TOSS_PAGINATION_INVALID")
            elif cursor is not None:
                _fail("TOSS_PAGINATION_INVALID")
            if len(rows) + len(transactions) > _MAX_ROWS:
                _fail("TOSS_ROW_LIMIT")

            response_index = len(session.responses) - 1
            page_rows = [_read_row(row, start, end, response_index, index)
                         for index, row in enumerate(transactions)]
            session.check()
            rows.extend(page_rows)
            validated_pages += 1
            if not more:
                status = "COMPLETE"
                break
            cursors.add(cursor)
            params["cursor"] = cursor
        else:
            _fail("TOSS_PAGE_LIMIT")
    except TossReadonlyError as exc:
        reason_codes.append(str(exc))
        if validated_pages:
            status = "PARTIAL"

    return {
        "broker": "TOSS",
        "read_only": True,
        "private_scope": {"account_seq": str(account_seq), "from_date": from_date, "to_date": to_date},
        "raw_responses": session.responses,
        "rows": rows,
        "summary": {
            "broker": "TOSS",
            "spec_version": SPEC_VERSION,
            "status": status,
            "date_basis": "KST_SETTLEMENT_DATE",
            "pagination_complete": status == "COMPLETE",
            "page_count": len(session.responses),
            "validated_page_count": validated_pages,
            "row_count": len(rows),
            "settled_row_count": sum(row["settled"] for row in rows),
            "cancellation_row_count": sum(row["is_cancellation"] for row in rows),
            "usd_reported_rate_count": sum(
                row["currency"] == "USD" and row["exchange_rate"] is not None
                and Decimal(row["exchange_rate"]) > 0 for row in rows
            ),
            "reason_codes": reason_codes,
            "financial_import_allowed": False,
        },
    }
