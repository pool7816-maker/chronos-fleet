"""Explicit, bounded Toss GET snapshots; no credentials, persistence or ledger writes.

Source: https://openapi.tossinvest.com/openapi-docs/latest/openapi.json
Reviewed REST specification 1.2.28. The supplied callback owns HTTPS authentication,
timeouts, rate limiting and response byte limits. Importing this module does no I/O.
Raw responses are private evidence; only ``summary`` is safe for console output.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import math
import re
import time
from typing import Callable


SPEC_VERSION = "1.2.28"
GET_PATHS = frozenset({
    "/api/v1/accounts", "/api/v1/holdings", "/api/v1/buying-power",
    "/api/v1/transactions", "/api/v1/orders",
})
_SAFE_HEADERS = frozenset({
    "date", "x-request-id", "x-ratelimit-limit", "x-ratelimit-remaining",
    "x-ratelimit-reset", "retry-after",
})
_DECIMAL = re.compile(r"^-?\d+(?:\.\d+)?$")


class TossReadonlyError(ValueError):
    """A fixed error code, never broker payloads, account numbers or secrets."""


def _fail(code: str = "TOSS_INVALID_RESPONSE") -> None:
    raise TossReadonlyError(code)


def _object(value):
    if not isinstance(value, dict):
        _fail()
    return value


def _text(value, *, nullable=False):
    if nullable and value is None:
        return
    if not isinstance(value, str) or not value or len(value) > 4096:
        _fail()


def _decimal(value, *, nullable=False, nonnegative=False):
    if nullable and value is None:
        return
    if not isinstance(value, str) or len(value) > 30 or not _DECIMAL.fullmatch(value):
        _fail()
    try:
        number = Decimal(value)
    except InvalidOperation:
        _fail()
    if not number.is_finite() or (nonnegative and number < 0):
        _fail()


def _day(value, code="TOSS_INVALID_RANGE") -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        _fail(code)
    try:
        return date.fromisoformat(value)
    except ValueError:
        _fail(code)


def _instant(value, *, utc=False, nullable=False):
    if nullable and value is None:
        return
    _text(value)
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _fail()
    if stamp.tzinfo is None or (utc and stamp.utcoffset() != timedelta(0)):
        _fail()


def _required(value, names):
    value = _object(value)
    if any(name not in value for name in names):
        _fail()
    return value


def _currency(value):
    if value not in ("KRW", "USD"):
        _fail()


def _accounts(value):
    if not isinstance(value, list):
        _fail()
    seen = set()
    for row in value:
        _required(row, ("accountSeq", "accountNo", "accountType"))
        seq = row["accountSeq"]
        if type(seq) is not int or not 0 <= seq < 2**63 or seq in seen:
            _fail()
        seen.add(seq)
        _text(row["accountNo"])
        _text(row["accountType"])
    return value


def _holdings(value):
    _required(value, ("items", "totalPurchaseAmount", "marketValue", "profitLoss", "dailyProfitLoss"))
    for name in ("totalPurchaseAmount", "marketValue", "profitLoss", "dailyProfitLoss"):
        _object(value[name])
    if not isinstance(value["items"], list):
        _fail()
    seen = set()
    for row in value["items"]:
        _required(row, ("symbol", "name", "marketCountry", "currency", "quantity",
                        "lastPrice", "averagePurchasePrice", "marketValue", "profitLoss",
                        "dailyProfitLoss", "cost"))
        for name in ("symbol", "name", "marketCountry"):
            _text(row[name])
        _currency(row["currency"])
        identity = (row["symbol"], row["marketCountry"], row["currency"])
        if identity in seen:
            _fail()
        seen.add(identity)
        for name in ("quantity", "lastPrice", "averagePurchasePrice"):
            _decimal(row[name], nonnegative=True)
        for name in ("marketValue", "profitLoss", "dailyProfitLoss", "cost"):
            _object(row[name])


def _transaction(row):
    _required(row, ("transactionType", "marketCountry", "currency", "symbol", "assetClass",
                    "isinCode", "quantity", "filledPrice", "amount", "commission", "tax",
                    "netAmount", "exchangeRate", "settlementDate", "settled",
                    "transactionTime", "isCancellation"))
    # Unknown future transaction codes remain evidence, never inferred BUY/SELL.
    for name in ("transactionType", "marketCountry"):
        _text(row[name])
    for name in ("symbol", "assetClass", "isinCode"):
        _text(row[name], nullable=True)
    _currency(row["currency"])
    for name in ("quantity", "filledPrice", "amount", "netAmount", "exchangeRate"):
        _decimal(row[name], nullable=True, nonnegative=True)
    for name in ("commission", "tax"):
        _decimal(row[name], nonnegative=True)
    _day(row["settlementDate"], "TOSS_INVALID_RESPONSE")
    for name in ("settled", "isCancellation"):
        if type(row[name]) is not bool:
            _fail()
    _instant(row["transactionTime"], nullable=True)


def _order(row):
    _required(row, ("orderId", "symbol", "side", "orderType", "timeInForce", "status",
                    "quantity", "currency", "orderedAt", "execution"))
    for name in ("orderId", "symbol", "side", "orderType", "timeInForce", "status"):
        _text(row[name])
    _currency(row["currency"])
    _decimal(row["quantity"], nonnegative=True)
    _instant(row["orderedAt"])
    execution = _required(row["execution"], ("filledQuantity", "averageFilledPrice",
                         "filledAmount", "commission", "tax", "filledAt", "settlementDate"))
    _decimal(execution["filledQuantity"], nonnegative=True)
    for name in ("averageFilledPrice", "filledAmount", "commission", "tax"):
        _decimal(execution[name], nullable=True, nonnegative=True)
    _instant(execution["filledAt"], nullable=True)
    if execution["settlementDate"] is not None:
        _day(execution["settlementDate"], "TOSS_INVALID_RESPONSE")


class _Session:
    def __init__(self, call, max_seconds, clock):
        if (isinstance(max_seconds, bool) or not isinstance(max_seconds, (int, float))
                or not math.isfinite(max_seconds) or not 0 < max_seconds <= 600):
            _fail("TOSS_INVALID_LIMIT")
        self.call, self.clock = call, clock
        self.deadline = clock() + max_seconds
        self.responses = []

    def check(self):
        if self.clock() >= self.deadline:
            _fail("TOSS_TIME_LIMIT")

    def get(self, path, params, account_seq=None):
        self.check()
        if path not in GET_PATHS:
            _fail("TOSS_PATH_BLOCKED")
        headers = None if account_seq is None else {"X-Tossinvest-Account": str(account_seq)}
        try:
            response = self.call(path, dict(params), headers=headers)
        except Exception:
            raise TossReadonlyError("TOSS_TRANSPORT_FAILED") from None
        _required(response, ("data", "headers", "http_status", "read_at"))
        _object(response["headers"])
        # Preserve malformed broker data privately, but never authentication headers.
        self.responses.append({
            "path": path, "params": deepcopy(params), "data": deepcopy(response["data"]),
            "headers": {k: v for k, v in response["headers"].items() if k in _SAFE_HEADERS},
            "http_status": response["http_status"], "read_at": response["read_at"],
        })
        self.check()
        if type(response["http_status"]) is not int or response["http_status"] != 200:
            _fail("TOSS_HTTP_FAILED")
        _instant(response["read_at"], utc=True)
        envelope = _object(response["data"])
        if "error" in envelope or "result" not in envelope:
            _fail()
        return envelope["result"]


def discover_accounts(call: Callable, *, max_seconds=30.0, clock=time.monotonic):
    """Return private account choices; never select the first account implicitly."""
    session = _Session(call, max_seconds, clock)
    accounts = _accounts(session.get("/api/v1/accounts", {}))
    session.check()
    return {"accounts": deepcopy(accounts), "raw_responses": session.responses,
            "summary": {"broker": "TOSS", "account_count": len(accounts),
                        "complete": True, "read_only": True}}


def collect_snapshot(call: Callable, *, account_seq, from_date: str, to_date: str,
                     max_pages=5, max_seconds=60.0, page_size=100, max_rows=10000,
                     clock=time.monotonic, today: date | None = None):
    """Read one explicitly selected account and bounded, explicitly dated history.

    ``max_pages`` is shared by transactions, OPEN and CLOSED order requests. The
    callback must enforce its own connect/read and overall transport deadlines:
    this pure adapter cannot interrupt a callback that blocks indefinitely.
    Completion certifies only response traversal, never full-account accounting.
    """
    start, end = _day(from_date), _day(to_date)
    if start > end:
        _fail("TOSS_INVALID_RANGE")
    if (isinstance(account_seq, bool) or not isinstance(account_seq, (str, int))
            or not re.fullmatch(r"\d{1,19}", str(account_seq))
            or not 0 <= int(account_seq) < 2**63):
        _fail("TOSS_INVALID_ACCOUNT")
    for value, upper in ((max_pages, 100), (page_size, 100), (max_rows, 100000)):
        if type(value) is not int or not 1 <= value <= upper:
            _fail("TOSS_INVALID_LIMIT")
    if today is None:
        today = datetime.now(timezone(timedelta(hours=9))).date()
    if type(today) is not date:
        _fail("TOSS_INVALID_RANGE")
    session = _Session(call, max_seconds, clock)
    summary = {
        "broker": "TOSS", "read_only": True, "spec_version": SPEC_VERSION,
        "complete": False, "financial_import_allowed": False,
        "requested_scope_complete": False, "pagination_complete": False,
        "scope": {"from": from_date, "to": to_date,
                  "transactions_date_basis": "KST_SETTLEMENT_DATE",
                  "orders_date_basis": "KST_ORDERED_AT"},
        "max_pages": max_pages, "history_pages": 0, "request_count": 0,
        "holdings_count": None, "buying_power_currencies_read": [],
        "transaction_count": 0, "order_counts": {"OPEN": 0, "CLOSED": 0},
        "history_complete": {"transactions": False, "OPEN": False, "CLOSED": False},
        "future_settlements_may_be_excluded": end <= today,
        "issues": [],
        "limitations": ["EVIDENCE_ONLY_NO_LEDGER_IMPORT", "TRANSACTION_IDS_UNAVAILABLE",
                        "ORDER_UNSUPPORTED_TYPES_EXCLUDED", "HOLDINGS_STOCKS_ONLY",
                        "BUYING_POWER_NOT_CASH_BALANCE", "CROSS_ENDPOINT_NON_ATOMIC",
                        "TRANSACTION_CANCELLATIONS_REQUIRE_REVIEW"],
    }
    if end <= today:
        summary["limitations"].append("FUTURE_UNSETTLED_OUTSIDE_DATE_WINDOW")
    total_rows = 0
    try:
        accounts = _accounts(session.get("/api/v1/accounts", {}))
        session.check()
        selected = next((row for row in accounts if row["accountSeq"] == int(account_seq)), None)
        if selected is None or selected["accountType"] != "BROKERAGE":
            _fail("TOSS_ACCOUNT_NOT_AVAILABLE")
        holdings = session.get("/api/v1/holdings", {}, account_seq)
        _holdings(holdings)
        session.check()
        summary["holdings_count"] = len(holdings["items"])
        for currency in ("KRW", "USD"):
            power = session.get("/api/v1/buying-power", {"currency": currency}, account_seq)
            _required(power, ("currency", "cashBuyingPower"))
            if power["currency"] != currency:
                _fail()
            _decimal(power["cashBuyingPower"], nonnegative=True)
            summary["buying_power_currencies_read"].append(currency)
        for kind in ("transactions", "OPEN", "CLOSED"):
            path = "/api/v1/transactions" if kind == "transactions" else "/api/v1/orders"
            key = "transactions" if kind == "transactions" else "orders"
            params = {"from": from_date, "to": to_date, "limit": page_size}
            if kind != "transactions":
                params["status"] = kind
            cursors, order_ids = set(), set()
            while True:
                if summary["history_pages"] >= max_pages:
                    _fail("TOSS_PAGE_LIMIT")
                page = session.get(path, params, account_seq)
                summary["history_pages"] += 1
                _required(page, (key, "hasNext", "nextCursor"))
                if (not isinstance(page[key], list) or type(page["hasNext"]) is not bool
                        or (page["nextCursor"] is not None
                            and (not isinstance(page["nextCursor"], str) or not page["nextCursor"]))):
                    _fail()
                if total_rows + len(page[key]) > max_rows:
                    _fail("TOSS_ROW_LIMIT")
                for row in page[key]:
                    session.check()
                    if kind == "transactions":
                        _transaction(row)
                        if not start <= _day(row["settlementDate"]) <= end:
                            _fail("TOSS_OUTSIDE_REQUESTED_SCOPE")
                    else:
                        _order(row)
                        if row["orderId"] in order_ids:
                            _fail("TOSS_DUPLICATE_ORDER")
                        order_ids.add(row["orderId"])
                        ordered = datetime.fromisoformat(row["orderedAt"].replace("Z", "+00:00"))
                        if not start <= ordered.astimezone(timezone(timedelta(hours=9))).date() <= end:
                            _fail("TOSS_OUTSIDE_REQUESTED_SCOPE")
                total_rows += len(page[key])
                session.check()
                if kind == "transactions":
                    summary["transaction_count"] += len(page[key])
                else:
                    summary["order_counts"][kind] += len(page[key])
                if not page["hasNext"]:
                    if page["nextCursor"] is not None:
                        _fail("TOSS_PAGINATION_INVALID")
                    summary["history_complete"][kind] = True
                    break
                cursor = page["nextCursor"]
                # OPEN is documented as unpaginated; do not invent continuation.
                if kind == "OPEN" or not cursor or cursor in cursors:
                    _fail("TOSS_PAGINATION_INVALID")
                cursors.add(cursor)
                params["cursor"] = cursor
        session.check()
        summary["pagination_complete"] = all(summary["history_complete"].values())
        summary["requested_scope_complete"] = summary["pagination_complete"] and end > today
    except TossReadonlyError as exc:
        summary["issues"].append(str(exc))
    summary["request_count"] = len(session.responses)
    return {"broker": "TOSS", "read_only": True,
            "private_scope": {"account_seq": str(int(account_seq))},
            "raw_responses": session.responses, "summary": summary}
