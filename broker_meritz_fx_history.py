"""Meritz exchange-history evidence through an explicitly supplied GET reader.

The endpoint returns the rate and both amounts of each reported exchange.
Raw rows, application references and observed legs stay in the private result.
Pagination completion describes this read. Settlement, stock-trade FX links
and financial import require separate evidence and authority.

Sources: https://openapi.imeritz.com/api-spec/download/json (obtsd_fbnk_203r)
and https://github.com/meritz-securities/open-api/blob/main/meritz/data/corrections.json
"""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import re

import broker_meritz_history as _history
from broker_meritz_history import MAX_PAGES, _day, _fail, _fetch, _integer, _number, _text

CONTRACT = "chronos.broker_meritz_fx_history.v1"
PATH = "/forex/v1/exchanges/history"
TR_CODE = "obtsd_fbnk_203r"
MAX_PAGE_ROWS = 1000
_KINDS = {"1": "FOREIGN_BUY", "2": "FOREIGN_SELL", "3": "CANCELLATION"}
REASON_CODES = frozenset({
    "TRANSPORT_FAILED", "RESPONSE_CONTRACT", "HTTP_STATUS", "BROKER_REJECTED",
    "DATA_SCHEMA", "OUTSIDE_REQUESTED_SCOPE", "UNKNOWN_CONTINUATION",
    "CONTINUATION_CODE_CONFLICT", "CONTINUATION_KEY_INVALID", "CONTINUATION_LOOP",
    "REPEATED_PAGE", "PAGE_LIMIT", "PAGE_SIZE", "READ_TIME_REGRESSION",
})


def _observe(row, start, end):
    if not isinstance(row, dict):
        _fail("DATA_SCHEMA")
    day = _day(row.get("tr_date"), compact=True)
    if not start <= day <= end:
        _fail("OUTSIDE_REQUESTED_SCOPE")
    application_day = _day(row.get("aplt_date"), compact=True)
    hour = row.get("aplt_hour")
    if not isinstance(hour, str) or not re.fullmatch(r"[0-9]{6}", hour):
        _fail("DATA_SCHEMA")
    try:
        datetime.strptime(hour, "%H%M%S")
    except ValueError:
        _fail("DATA_SCHEMA")
    serial = _integer(row.get("aplt_srno"))
    code = row.get("mnec_clcd")
    if not isinstance(code, str) or code not in _KINDS:
        _fail("DATA_SCHEMA")
    currency = row.get("crcd")
    if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency) or currency == "KRW":
        _fail("DATA_SCHEMA")
    rate = _number(row.get("aply_exrt"))
    foreign = _number(row.get("frcr_tr_amt"))
    krw = _number(row.get("tr_amt"))
    label = row.get("rspn_cntt")
    if label is not None:
        _text(label, 100, empty=True)
    observed = code != "3" and label == "정상" and min(rate, foreign, krw) > 0
    state = "CANCELLATION_REVIEW" if code == "3" else (
        "BROKER_REPORTED_EXCHANGE" if observed else "PROCESSING_UNCONFIRMED")
    # Keep the provider's own quote and amounts. A currency may be quoted per
    # multiple units, so computing a replacement amount from rate is unsafe.
    krw_flow, foreign_flow = ("OUT", "IN") if code == "1" else ("IN", "OUT")
    return {
        "exchange_kind": _KINDS[code],
        "exchange_day": day.isoformat(),
        "application_reference": {"date": application_day.isoformat(), "hour": hour,
                                  "serial": row["aplt_srno"], "serial_reported": serial > 0},
        "application_timezone_verified": False,
        "application_identity_certified": False,
        "observed_applied_rate": format(rate, "f"),
        "rate_quote_unit": None,
        "rate_evidence": "BROKER_REPORTED_EXCHANGE_RATE" if observed else "UNCONFIRMED",
        "reported_legs": [
            {"currency": "KRW", "amount": format(krw, "f"), "flow": krw_flow if observed else None},
            {"currency": currency, "amount": format(foreign, "f"), "flow": foreign_flow if observed else None},
        ],
        "processing_state": state,
        "original_exchange_link_verified": False,
        "settlement_date": None,
        "settlement_completion_certified": False,
        "stock_trade_fx_certified": False,
    }


def collect_fx_history(call, *, from_date, to_date, max_pages=5):
    """Read a bounded explicit period. ``summary`` contains safe diagnostics.

    The callback owns HTTPS authentication, call/byte/time budgets and private
    persistence. A continuation request requires all provider signals to agree.
    """
    if not callable(call) or type(max_pages) is not int or not 1 <= max_pages <= MAX_PAGES:
        _fail("MERITZ_FX_HISTORY_LIMITS")
    try:
        start, end = _day(from_date), _day(to_date)
        if start > end:
            _fail("DATA_SCHEMA")
    except _history.MeritzHistoryError:
        raise _history.MeritzHistoryError("MERITZ_FX_HISTORY_RANGE") from None

    params = {"iqry_sta_date": start.strftime("%Y%m%d"), "iqry_fin_date": end.strftime("%Y%m%d")}
    result = {"contract": CONTRACT, "provider": "meritz", "path": PATH,
        "scope": {"from_date": from_date, "to_date": to_date, "date_basis": "BROKER_TRANSACTION_DATE"},
        "status": "FAILED", "row_count": 0, "page_count": 0, "read_access_observed": False,
        "reason_codes": [], "raw_pages": [], "rows": [], "observations": []}
    seen_keys, seen_pages, previous = set(), set(), None
    try:
        for _ in range(max_pages):
            stamp, body = _fetch(call, result, params)
            if previous is not None and stamp < previous:
                _fail("READ_TIME_REGRESSION")
            previous = stamp
            code, continuation, rows = body.get("rsp_cd"), body.get("tr_cont"), body.get("data")
            if code not in ("5762", "5766", "5820"):
                _fail("BROKER_REJECTED")
            if not isinstance(rows, list):
                _fail("DATA_SCHEMA")
            if len(rows) > MAX_PAGE_ROWS:
                _fail("PAGE_SIZE")
            if code == "5820" and rows:
                _fail("CONTINUATION_CODE_CONFLICT")
            observed = [_observe(row, start, end) for row in rows]
            try:
                encoded = json.dumps(rows, sort_keys=True, ensure_ascii=True, allow_nan=False,
                                     separators=(",", ":")).encode()
            except (ValueError, TypeError):
                _fail("DATA_SCHEMA")
            page_hash = hashlib.sha256(encoded).hexdigest()
            if rows and page_hash in seen_pages:
                _fail("REPEATED_PAGE")
            seen_pages.add(page_hash)
            # Keep repeated application references and cancellation observations.
            result["rows"].extend(deepcopy(rows))
            result["observations"].extend(observed)
            result.update(status="PARTIAL", row_count=len(result["rows"]), read_access_observed=True)
            if continuation not in ("0", "1"):
                _fail("UNKNOWN_CONTINUATION")
            if continuation == "0":
                if code == "5762":
                    _fail("CONTINUATION_CODE_CONFLICT")
                result["status"] = "COMPLETE"
                break
            if code != "5762" or not rows:
                _fail("CONTINUATION_CODE_CONFLICT")
            key = body.get("tr_cont_key")
            if (not isinstance(key, str) or not key.strip() or len(key) > 20
                    or any(ord(char) < 32 or ord(char) == 127 for char in key)):
                _fail("CONTINUATION_KEY_INVALID")
            if key in seen_keys:
                _fail("CONTINUATION_LOOP")
            seen_keys.add(key)
            params = {**params, "tr_cont": "1", "tr_cont_key": key}
        else:
            _fail("PAGE_LIMIT")
    except _history.MeritzHistoryError as error:
        result["reason_codes"].append(str(error))

    observations = result["observations"]
    result["summary"] = {key: deepcopy(result[key]) for key in (
        "provider", "status", "row_count", "page_count", "reason_codes", "read_access_observed")}
    result["summary"].update(
        page_traversal_complete=result["status"] == "COMPLETE",
        foreign_buy_rows=sum(item["exchange_kind"] == "FOREIGN_BUY" for item in observations),
        foreign_sell_rows=sum(item["exchange_kind"] == "FOREIGN_SELL" for item in observations),
        cancellation_rows=sum(item["exchange_kind"] == "CANCELLATION" for item in observations),
        reported_exchange_rows=sum(item["processing_state"] == "BROKER_REPORTED_EXCHANGE" for item in observations),
        processing_unconfirmed_rows=sum(item["processing_state"] == "PROCESSING_UNCONFIRMED" for item in observations),
        complete=False, historical_coverage_certified=False, settled_cash_certified=False,
        settlement_completion_certified=False, stock_trade_fx_certified=False,
        financial_import_allowed=False, db_writes=False, execution_authority=False,
    )
    return result
