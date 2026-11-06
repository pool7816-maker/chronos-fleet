"""Explicit bounded Meritz history reads through the caller's GET transport.

No credentials, database, network client, persistence or import-time I/O. Raw
pages and rows are private evidence. Only ``summary`` is safe for diagnostics.
Order history and multi-row details remain separate observations, never amounts
to add across endpoints. Individual-fill accounting is not certified here.
Transaction currency/settlement/tax meaning is unknown.

Sources: https://openapi.imeritz.com/api-spec/download/json and the official
https://github.com/meritz-securities/open-api/blob/main/meritz/data/corrections.json
(reviewed 2026-11-06). No provider example credentials are included here.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re

CONTRACT = "chronos.broker_meritz_history.v1"
PATHS = {
    "orders": "/trading/v1/overseas/orders/history",
    "transactions": "/accounts/v1/me/transactions",
    "details": "/trading/v1/overseas/orders/detail",
}
MAX_PAGES, MAX_DETAILS = 20, 20
MAX_DETAIL_ROWS = 1000
REASON_CODES = frozenset({
    "TRANSPORT_FAILED", "RESPONSE_CONTRACT", "HTTP_STATUS", "BROKER_REJECTED",
    "DATA_SCHEMA", "OUTSIDE_REQUESTED_SCOPE", "UNKNOWN_CONTINUATION",
    "CONTINUATION_CODE_CONFLICT", "CONTINUATION_KEY_INVALID",
    "CONTINUATION_LENGTH_CONFLICT", "CONTINUATION_LOOP", "REPEATED_PAGE",
    "PAGE_LIMIT", "PAGE_SIZE", "READ_TIME_REGRESSION", "DETAIL_LIMIT",
    "DETAIL_BINDING_MISMATCH", "DETAIL_NOT_FOUND", "UNSUPPORTED_CONTINUATION",
    "DETAIL_ROW_LIMIT", "DETAIL_DUPLICATE_EXECUTION",
})


class MeritzHistoryError(ValueError):
    """Only fixed source-owned codes; no broker messages or row values."""


def _fail(code):
    raise MeritzHistoryError(code)


def _day(value, *, compact=False):
    pattern = r"[0-9]{8}" if compact else r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        _fail("DATA_SCHEMA")
    try:
        return datetime.strptime(value, "%Y%m%d").date() if compact else date.fromisoformat(value)
    except ValueError:
        _fail("DATA_SCHEMA")


def _integer(value):
    if type(value) not in (int, str) or not re.fullmatch(r"[0-9]{1,11}", str(value)):
        _fail("DATA_SCHEMA")
    return int(value)


def _number(value):
    if type(value) not in (int, float, str) or len(str(value)) > 128:
        _fail("DATA_SCHEMA")
    # The official transaction example includes a comma-grouped unit price.
    # Validate its grouping, retain the exact source value, never round it.
    text = str(value)
    if isinstance(value, str) and not re.fullmatch(
            r"[+-]?(?:(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)|(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+(?:\.[0-9]+)?))", text):
        _fail("DATA_SCHEMA")
    try:
        number = Decimal(text.replace(",", ""))
        if not number.is_finite():
            _fail("DATA_SCHEMA")
        return number
    except InvalidOperation:
        _fail("DATA_SCHEMA")


def _text(value, maximum, *, empty=False):
    if (not isinstance(value, str) or len(value) > maximum or not empty and not value
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        _fail("DATA_SCHEMA")


def _order(row, start, end):
    if not isinstance(row, dict):
        _fail("DATA_SCHEMA")
    order_day = _day(row.get("oder_date"), compact=True)
    if not start <= order_day <= end:
        _fail("OUTSIDE_REQUESTED_SCOPE")
    for name in ("oder_no", "orgl_oder_no", "cntg_no"):
        _integer(row.get(name))
    _text(row.get("iscd"), 12)
    if row.get("seln_byov_clcd") not in ("1", "2"):
        _fail("DATA_SCHEMA")
    if row.get("oder_rctf_cncl_cls_code") not in ("0", "1", "2"):
        _fail("DATA_SCHEMA")
    if not isinstance(row.get("crcd"), str) or not re.fullmatch(r"[A-Z]{3}", row["crcd"]):
        _fail("DATA_SCHEMA")
    for name in ("oder_dqty", "cntg_dqty", "cntg_crnc_prc", "cntg_camt"):
        if _number(row.get(name)) < 0:
            _fail("DATA_SCHEMA")
    for name in ("oder_exec_ymdh", "cntg_ymdh"):
        value = row.get(name)
        _text(value, 19, empty=True)
        if value:
            try:
                datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                _fail("DATA_SCHEMA")


def _transaction(row, start, end):
    if not isinstance(row, dict):
        _fail("DATA_SCHEMA")
    transaction_day = _day(row.get("tr_date"), compact=True)
    if not start <= transaction_day <= end:
        _fail("OUTSIDE_REQUESTED_SCOPE")
    for name in ("tran_srno", "rcpy_srno"):
        _integer(row.get(name))
    for name, size, empty in (("smcd", 6, False), ("smcd_name", 100, False),
                              ("tr_type_code", 2, False), ("io_cls_code", 1, False),
                              ("iscd", 12, True)):
        _text(row.get(name), size, empty=empty)
    if row.get("cncl_yn") not in ("Y", "N"):
        _fail("DATA_SCHEMA")
    for name in ("if_tr_qty", "byng_unpr", "frcr_tr_amt", "if_fee_excl_amt"):
        value = row.get(name)
        # Observed non-trade/cash rows leave these two fields unreported. Keep
        # the exact blank, never turn an absent quantity or unit price into 0.
        if name in ("if_tr_qty", "byng_unpr") and value == "":
            continue
        _number(value)
    for name in ("tr_qty", "tr_amt", "deal_fee", "fee", "ovsc_deal_fee", "intx", "rstx", "srtx", "trtx"):
        if name in row:
            _number(row[name])


def _envelope(response):
    if (not isinstance(response, dict) or type(response.get("http_status")) is not int
            or not isinstance(response.get("headers"), dict)):
        _fail("RESPONSE_CONTRACT")
    try:
        value = response.get("read_at")
        if not isinstance(value, str) or "T" not in value or len(value) > 40:
            raise ValueError()
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset() != timedelta(0):
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        _fail("RESPONSE_CONTRACT")
    if response["http_status"] != 200:
        _fail("HTTP_STATUS")
    body = response.get("data")
    if not isinstance(body, dict):
        _fail("RESPONSE_CONTRACT")
    return stamp, body


def _resource(name):
    return {"path": PATHS[name], "status": "FAILED", "row_count": 0, "page_count": 0,
            "read_access_observed": False, "reason_codes": [], "raw_pages": [], "rows": []}


def _fetch(call, result, params):
    try:
        response = call(result["path"], dict(params))
    except Exception:
        _fail("TRANSPORT_FAILED")
    result["raw_pages"].append(deepcopy(response))
    result["page_count"] += 1
    return _envelope(response)


def _collect_pages(call, name, params, start, end, max_pages):
    result = _resource(name)
    seen_keys, seen_pages, previous = set(), set(), None
    try:
        for _ in range(max_pages):
            stamp, body = _fetch(call, result, params)
            if previous is not None and stamp < previous:
                _fail("READ_TIME_REGRESSION")
            previous = stamp
            code, more, rows = body.get("rsp_cd"), body.get("tr_cont"), body.get("data")
            accepted = {"5766", "5762", "5820"} | ({"5822"} if name == "transactions" else set())
            if not isinstance(code, str) or code not in accepted:
                _fail("BROKER_REJECTED")
            if not isinstance(rows, list):
                _fail("DATA_SCHEMA")
            if len(rows) > (30 if name == "orders" else 10):
                _fail("PAGE_SIZE")
            for row in rows:
                (_order if name == "orders" else _transaction)(row, start, end)
            if code in {"5820", "5822"} and rows:
                _fail("CONTINUATION_CODE_CONFLICT")
            try:
                page_hash = hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=True,
                    allow_nan=False, separators=(",", ":")).encode()).hexdigest()
            except (ValueError, TypeError):
                _fail("DATA_SCHEMA")
            if rows and page_hash in seen_pages:
                _fail("REPEATED_PAGE")
            seen_pages.add(page_hash)
            # Preserve identical transaction rows and non-unique tran_srno values.
            result["rows"].extend(deepcopy(rows))
            result.update(status="PARTIAL", read_access_observed=True, row_count=len(result["rows"]))
            if more not in ("0", "1"):
                _fail("UNKNOWN_CONTINUATION")
            if more == "0":
                if code == "5762":
                    _fail("CONTINUATION_CODE_CONFLICT")
                result["status"] = "COMPLETE"
                break
            if code != "5762" or not rows:
                _fail("CONTINUATION_CODE_CONFLICT")
            key = body.get("tr_cont_key")
            if (not isinstance(key, str) or not key.strip() or len(key) > 64
                    or any(ord(c) < 32 or ord(c) == 127 for c in key)):
                _fail("CONTINUATION_KEY_INVALID")
            # The portal declares request length 20 and history response length 64.
            # Do not truncate or silently guess that the request accepts a longer key.
            if len(key) > 20:
                _fail("CONTINUATION_LENGTH_CONFLICT")
            if key in seen_keys:
                _fail("CONTINUATION_LOOP")
            seen_keys.add(key)
            params = {**params, "tr_cont": "1", "tr_cont_key": key}
        else:
            _fail("PAGE_LIMIT")
    except MeritzHistoryError as error:
        result["reason_codes"].append(str(error))
    return result


def _collect_details(call, orders, start, end, max_details):
    result = _resource("details")
    targets = {}
    for row in orders["rows"]:
        if _number(row["cntg_dqty"]) > 0 and _integer(row["cntg_no"]) == 0:
            targets.setdefault((row["oder_date"], _integer(row["oder_no"])), row)
    result["target_count"] = len(targets)
    result["status"] = "COMPLETE"
    if len(targets) > max_details:
        result["status"] = "PARTIAL"
        result["reason_codes"].append("DETAIL_LIMIT")
    previous = None
    for (order_day, order_no), original in list(targets.items())[:max_details]:
        try:
            stamp, body = _fetch(call, result, {"oder_sta_date": order_day, "oder_no": order_no})
            if previous is not None and stamp < previous:
                _fail("READ_TIME_REGRESSION")
            previous = stamp
            if body.get("rsp_cd") == "5820" and body.get("data") == []:
                _fail("DETAIL_NOT_FOUND")
            if body.get("rsp_cd") != "5766":
                _fail("BROKER_REJECTED")
            if body.get("tr_cont") != "0":
                _fail("UNSUPPORTED_CONTINUATION")
            rows = body.get("data")
            if not isinstance(rows, list) or not rows:
                _fail("DATA_SCHEMA")
            if len(rows) > MAX_DETAIL_ROWS:
                _fail("DETAIL_ROW_LIMIT")
            # The portal's one-element claim conflicts with observed multi-row
            # executions. Bind every row to the requested order before accepting
            # any row from this page. Never add these to history's cumulative qty.
            for row in rows:
                _order(row, start, end)
                if (row["oder_date"] != order_day or _integer(row["oder_no"]) != order_no
                        or row["iscd"] != original["iscd"] or row["crcd"] != original["crcd"]):
                    _fail("DETAIL_BINDING_MISMATCH")
            result["rows"].extend(deepcopy(rows))
            result.update(read_access_observed=True, row_count=len(result["rows"]))
            execution_ids = [_integer(row["cntg_no"]) for row in rows]
            if len(set(execution_ids)) != len(execution_ids):
                result["status"] = "PARTIAL"
                if "DETAIL_DUPLICATE_EXECUTION" not in result["reason_codes"]:
                    result["reason_codes"].append("DETAIL_DUPLICATE_EXECUTION")
        except MeritzHistoryError as error:
            result["status"] = "PARTIAL" if result["read_access_observed"] else "FAILED"
            result["reason_codes"].append(str(error))
            break
    return result


def collect_history(call, *, from_date, to_date, max_pages=5, max_details=5):
    """Read explicit dates; COMPLETE means traversal, never financial import.

    The caller must enforce a fixed HTTPS host, authentication, shared byte/call
    budgets, absolute process timeout and private evidence recording. No retries.
    """
    if (not callable(call) or type(max_pages) is not int or not 1 <= max_pages <= MAX_PAGES
            or type(max_details) is not int or not 0 <= max_details <= MAX_DETAILS):
        raise MeritzHistoryError("MERITZ_HISTORY_LIMITS")
    try:
        start, end = _day(from_date), _day(to_date)
        if start > end:
            _fail("DATA_SCHEMA")
    except MeritzHistoryError:
        raise MeritzHistoryError("MERITZ_HISTORY_RANGE") from None
    resources = {}
    resources["orders"] = _collect_pages(call, "orders", {
        "oder_sta_date": start.strftime("%Y%m%d"), "oder_fin_date": end.strftime("%Y%m%d"),
        "cntg_cls_code": "0", "seln_byov_clcd": "0"}, start, end, max_pages)
    resources["transactions"] = _collect_pages(call, "transactions", {
        "from": start.strftime("%Y%m%d"), "to": end.strftime("%Y%m%d"), "sort": "ASC"}, start, end, max_pages)
    resources["details"] = _collect_details(call, resources["orders"], start, end, max_details)
    observed = any(item["read_access_observed"] for item in resources.values())
    status = "COMPLETE" if all(item["status"] == "COMPLETE" for item in resources.values()) else (
        "PARTIAL" if observed else "FAILED")
    summary = {"provider": "meritz", "status": status, "read_access_observed": observed,
        "resources": {name: {key: deepcopy(item[key]) for key in (
            "status", "row_count", "page_count", "read_access_observed", "reason_codes")}
            for name, item in resources.items()},
        "detail_target_count": resources["details"]["target_count"], "complete": False,
        "financial_import_allowed": False, "historical_coverage_certified": False,
        "settled_cash_certified": False, "atomic_account_snapshot": False,
        "db_writes": False, "execution_authority": False,
        "limitations": ["EVIDENCE_ONLY", "ORDER_HISTORY_AND_DETAIL_NOT_ADDITIVE",
            "ORDER_DATE_WINDOW_EXCLUDES_EARLIER_ORDER_CARRY", "TRANSACTION_ID_NOT_UNIQUE",
            "TRANSACTION_CURRENCY_AND_SETTLEMENT_UNKNOWN", "TAX_CLASSIFICATION_UNVERIFIED"]}
    return {"contract": CONTRACT, "provider": "meritz", "scope": {
        "from_date": from_date, "to_date": to_date, "orders_date_basis": "ORDER_DATE",
        "transactions_date_basis": "BROKER_TRANSACTION_DATE"}, "resources": resources, "summary": summary}
