"""Read one planned broker window through a caller-owned GET transport.

Returned result evidence is private. Status describes the requested endpoint
and pages only, so the caller separately verifies account and checkpoint pins.
"""
from copy import deepcopy
from datetime import datetime, timedelta
import re
import time

from broker_collection_plan import (
    BrokerCollectionPlanError, HISTORY_DATE_BASIS, MAX_WINDOW_DAYS, SNAPSHOT_RESOURCES,
    _day, _fields, _scope, _sha,
)
from broker_meritz_fx_history import collect_fx_history as _meritz_fx
from broker_meritz_history import _collect_pages, _collect_details
from broker_meritz_readonly import MAX_ROWS as _MERITZ_SNAPSHOT_ROWS
from broker_meritz_readonly import RESOURCE_PATHS, _collect_resource
from broker_toss_fx_history import collect_fx_history as _toss_fx
from broker_toss_readonly import (
    SPEC_VERSION, TossReadonlyError, _Session, _decimal, _fail, _holdings, _required, _transaction,
)


MAX_PAGES = 20
HISTORICAL_RECHECK_MODE = "HISTORICAL_RECHECK"
MAX_HISTORICAL_RECHECK_DAYS = 7
PARTITION_CONTRACT = "chronos.broker_collection_partition.v1"
_MAX_PARTITION_ATTEMPTS = 13
_SPLIT_REASONS = {"PAGE_LIMIT", "TOSS_PAGE_LIMIT", "CONTINUATION_LENGTH_CONFLICT"}
_TOSS_PAGE_SIZE = 100
_MERITZ_SNAPSHOT_PATHS = dict(RESOURCE_PATHS)


class BrokerCollectionSourcesError(ValueError):
    """Fixed validation errors without account or provider response data."""


def _window(window, *, allow_historical=False):
    try:
        _fields(window, "scope", "mode", "date_basis", "from_day", "to_day",
                "previous_checkpoint_sha256")
        resource, _, _ = _scope(window["scope"])
        if resource in SNAPSHOT_RESOURCES:
            if allow_historical or window["mode"] != "SNAPSHOT" or any(window[key] is not None for key in
                    ("date_basis", "from_day", "to_day", "previous_checkpoint_sha256")):
                raise BrokerCollectionPlanError("WINDOW")
            return resource, None, None
        start, end = _day(window["from_day"]), _day(window["to_day"])
        if allow_historical:
            if window["mode"] != HISTORICAL_RECHECK_MODE or window["previous_checkpoint_sha256"] is not None:
                raise BrokerCollectionPlanError("WINDOW")
            limit = MAX_HISTORICAL_RECHECK_DAYS
        else:
            _sha(window["previous_checkpoint_sha256"])
            if window["mode"] not in ("CATCH_UP", "OVERLAP"):
                raise BrokerCollectionPlanError("WINDOW")
            limit = MAX_WINDOW_DAYS
        if window["date_basis"] != HISTORY_DATE_BASIS[resource] or not 0 <= (end - start).days < limit:
            raise BrokerCollectionPlanError("WINDOW")
        return resource, start, end
    except BrokerCollectionPlanError:
        raise BrokerCollectionSourcesError("INVALID_WINDOW") from None


def _account(provider, account_seq):
    if provider == "meritz" and account_seq is None:
        return None
    if (provider == "toss" and type(account_seq) in (int, str)
            and re.fullmatch(r"[0-9]{1,19}", str(account_seq)) and int(account_seq) < 2**63):
        return int(account_seq)
    raise BrokerCollectionSourcesError("INVALID_ACCOUNT_SCOPE")


def _meritz_history(name, call, start, end, max_pages, *, include_settlement_details=False):
    if name == "fx":
        return _meritz_fx(call, from_date=start.isoformat(), to_date=end.isoformat(), max_pages=max_pages)
    start_arg, end_arg = (day.isoformat().replace("-", "") for day in (start, end))
    if name == "overseas_orders":
        result = _collect_pages(call, "orders", {
            "oder_sta_date": start_arg, "oder_fin_date": end_arg,
            "cntg_cls_code": "0", "seln_byov_clcd": "0",
        }, start, end, max_pages)
        if include_settlement_details and result["status"] == "COMPLETE":
            result["settlement_details"] = _collect_details(call, result, start, end, 20)
        return result
    return _collect_pages(call, "transactions",
                          {"from": start_arg, "to": end_arg, "sort": "ASC"}, start, end, max_pages)


def _meritz_snapshot(name, call, max_pages):
    resource = "holdings" if name == "holdings" else "currencies"
    result = _collect_resource(call, resource, _MERITZ_SNAPSHOT_PATHS[resource],
                               max_pages, _MERITZ_SNAPSHOT_ROWS)
    if result["status"] == "COMPLETE":
        # 5820 means no data. The base snapshot validator does not check this
        # contradiction. Retain the page while declining its claimed coverage.
        final_body = result["raw_pages"][-1]["data"]
        if final_body["rsp_cd"] == "5820" and final_body["data"]:
            accepted = result["row_count"] - len(final_body["data"])
            prior_page = result["page_count"] > 1
            result.update(status="PARTIAL" if prior_page else "FAILED", row_count=accepted,
                          read_access_observed=prior_page, reason_codes=["CONTINUATION_CODE_CONFLICT"])
    result.update(snapshot_kind="OVERSEAS_HOLDINGS" if name == "holdings" else "FOREIGN_CURRENCY_BALANCES",
                  settled_cash_certified=False)
    return result


def _toss_evidence(session, account, status, rows, reasons, **metadata):
    return {
        "broker": "TOSS",
        "read_only": True,
        "private_scope": {"account_seq": str(account)},
        "raw_responses": session.responses,
        "rows": rows,
        "summary": {
            "status": status, "row_count": len(rows), "page_count": len(session.responses),
            "reason_codes": reasons, "spec_version": SPEC_VERSION,
            "financial_import_allowed": False, "settled_cash_certified": False, **metadata,
        },
    }


def _toss_transactions(call, account, start, end, max_pages):
    session = _Session(call, 60.0, time.monotonic)
    params = {"from": start.isoformat(), "to": end.isoformat(), "limit": _TOSS_PAGE_SIZE}
    rows, reasons, seen_cursors = [], [], set()
    validated, previous = 0, None
    status = "FAILED"
    try:
        for _ in range(max_pages):
            page = _required(session.get("/api/v1/transactions", params, account),
                             ("transactions", "hasNext", "nextCursor"))
            stamp = datetime.fromisoformat(session.responses[-1]["read_at"].replace("Z", "+00:00"))
            if previous is not None and stamp < previous:
                _fail("TOSS_READ_TIME_REGRESSION")
            previous = stamp
            items, more, cursor = page["transactions"], page["hasNext"], page["nextCursor"]
            if not isinstance(items, list) or len(items) > _TOSS_PAGE_SIZE or type(more) is not bool:
                _fail()
            if more:
                if (not isinstance(cursor, str) or not cursor.strip() or len(cursor) > 4096
                        or cursor in seen_cursors or any(ord(char) < 32 or ord(char) == 127 for char in cursor)):
                    _fail("TOSS_PAGINATION_INVALID")
            elif cursor is not None:
                _fail("TOSS_PAGINATION_INVALID")
            for row in items:
                _transaction(row)
                if not start <= _day(row["settlementDate"]) <= end:
                    _fail("TOSS_OUTSIDE_REQUESTED_SCOPE")
            session.check()
            rows.extend(deepcopy(items))
            validated += 1
            if not more:
                status = "COMPLETE"
                break
            seen_cursors.add(cursor)
            params["cursor"] = cursor
        else:
            _fail("TOSS_PAGE_LIMIT")
    except TossReadonlyError as exc:
        status = "PARTIAL" if validated else "FAILED"
        reasons.append(str(exc))
    result = _toss_evidence(session, account, status, rows, reasons,
                            date_basis="KST_SETTLEMENT_DATE", validated_page_count=validated,
                            pagination_complete=status == "COMPLETE", transaction_type_filter=None,
                            future_expected_settlements_outside_scope=True)
    result["private_scope"].update(from_date=start.isoformat(), to_date=end.isoformat())
    return result


def _toss_snapshot(name, call, account):
    session = _Session(call, 60.0, time.monotonic)
    rows, reasons = [], []
    kind = "STOCK_HOLDINGS" if name == "holdings" else "CASH_BUYING_POWER"
    status = "FAILED"
    try:
        if name == "holdings":
            holdings = session.get("/api/v1/holdings", {}, account)
            _holdings(holdings)
            session.check()
            rows.extend(deepcopy(holdings["items"]))
        else:
            for currency in ("KRW", "USD"):
                value = _required(session.get("/api/v1/buying-power", {"currency": currency}, account),
                                  ("currency", "cashBuyingPower"))
                if value["currency"] != currency:
                    _fail()
                _decimal(value["cashBuyingPower"], nonnegative=True)
                session.check()
                rows.append({"currency": currency, "cashBuyingPower": value["cashBuyingPower"]})
        status = "COMPLETE"
    except TossReadonlyError as exc:
        status = "PARTIAL" if rows else "FAILED"
        reasons.append(str(exc))
    return _toss_evidence(session, account, status, rows, reasons, snapshot_kind=kind)


def fetch_window(window, *, call, account_seq=None, max_pages=5, allow_historical=False, include_settlement_details=False):
    """Run one validated plan window through a private read callback.

    The page bound applies per paginated endpoint. Toss buying power reads
    two separate currencies, one request each.
    """
    resource, start, end = _window(window, allow_historical=allow_historical)
    if (not callable(call) or type(max_pages) is not int or not 1 <= max_pages <= MAX_PAGES
            or type(include_settlement_details) is not bool):
        raise BrokerCollectionSourcesError("INVALID_LIMIT")
    provider, name = resource.split(".")
    account = _account(provider, account_seq)
    if provider == "meritz":
        if resource in SNAPSHOT_RESOURCES:
            result = _meritz_snapshot(name, call, max_pages)
        else:
            result = _meritz_history(name, call, start, end, max_pages, include_settlement_details=include_settlement_details)
    elif resource in SNAPSHOT_RESOURCES:
        result = _toss_snapshot(name, call, account)
    elif name == "fx":
        result = _toss_fx(call, account_seq=account, from_date=start.isoformat(),
                          to_date=end.isoformat(), max_pages=max_pages)
    else:
        result = _toss_transactions(call, account, start, end, max_pages)
    summary = result.get("summary", result)
    return {"window": deepcopy(window), "status": summary["status"], "result": result,
            "reason_codes": list(summary["reason_codes"])}


def fetch_partitioned(window, fetch, *, allow_historical=False):
    """Retry bounded, disjoint date slices only for known pagination ceilings."""
    _, start, end = _window(window, allow_historical=allow_historical)
    first = fetch(window)
    if (start is None or start == end or first["status"] == "COMPLETE"
            or not first["reason_codes"] or not set(first["reason_codes"]) <= _SPLIT_REASONS):
        return first

    segments, attempts = [], []

    def collect(lo, hi, reply=None):
        if len(attempts) >= _MAX_PARTITION_ATTEMPTS:
            return ["PARTITION_ATTEMPT_LIMIT"]
        subwindow = {**window, "from_day": lo.isoformat(), "to_day": hi.isoformat()}
        reply = fetch(subwindow) if reply is None else reply
        if reply["window"] != subwindow:
            raise BrokerCollectionSourcesError("PARTITION_WINDOW_MISMATCH")
        reasons = reply["reason_codes"]
        attempts.append({"from_day": subwindow["from_day"], "to_day": subwindow["to_day"],
                         "status": reply["status"], "reason_codes": reasons})
        if reply["status"] == "COMPLETE":
            segments.append({"from_day": subwindow["from_day"], "to_day": subwindow["to_day"],
                             "result": reply["result"]})
            return []
        if lo == hi or not reasons or not set(reasons) <= _SPLIT_REASONS:
            return reasons or ["PARTITION_SOURCE_INCOMPLETE"]
        midpoint = lo + (hi - lo) // 2
        return collect(lo, midpoint) or collect(midpoint + timedelta(days=1), hi)

    reasons = collect(start, end, first)
    status = "COMPLETE" if not reasons else "PARTIAL" if segments else "FAILED"
    result = {"contract": PARTITION_CONTRACT, "segments": segments, "attempts": attempts,
              "summary": {"status": status, "reason_codes": reasons, "row_count": sum(
                  segment["result"].get("summary", segment["result"])["row_count"] for segment in segments)}}
    return {"window": window, "status": status, "result": result, "reason_codes": reasons}


def verify_partition(reply, *, allow_historical=False):
    """Independently verify that the saved segments certify their claimed window."""
    result = reply["result"]
    if not isinstance(result, dict) or result.get("contract") != PARTITION_CONTRACT:
        window = reply.get("window")
        if allow_historical or isinstance(window, dict) and window.get("mode") == HISTORICAL_RECHECK_MODE:
            _window(window, allow_historical=allow_historical)
        return
    _, start, end = _window(reply["window"], allow_historical=allow_historical)
    segments, attempts, summary = result["segments"], result["attempts"], result["summary"]
    if (start is None or not 2 <= len(attempts) <= _MAX_PARTITION_ATTEMPTS
            or type(segments) is not list or len(segments) > len(attempts)
            or summary["status"] != reply["status"]):
        raise BrokerCollectionSourcesError("PARTITION_COVERAGE")
    accepted = [(attempt["from_day"], attempt["to_day"]) for attempt in attempts
                if attempt["status"] == "COMPLETE"]
    if accepted != [(segment["from_day"], segment["to_day"]) for segment in segments]:
        raise BrokerCollectionSourcesError("PARTITION_COVERAGE")
    cursor, count = start, 0
    for segment in segments:
        lo, hi = _day(segment["from_day"]), _day(segment["to_day"])
        data = segment["result"].get("summary", segment["result"])
        rows = data["row_count"]
        if (lo != cursor or not lo <= hi <= end or data["status"] != "COMPLETE"
                or type(rows) is not int or rows < 0):
            raise BrokerCollectionSourcesError("PARTITION_COVERAGE")
        cursor, count = hi + timedelta(days=1), count + rows
    expected = "COMPLETE" if cursor > end else "PARTIAL" if segments else "FAILED"
    if (summary["status"] != expected or summary["row_count"] != count
            or bool(summary["reason_codes"]) != (expected != "COMPLETE")):
        raise BrokerCollectionSourcesError("PARTITION_COVERAGE")
