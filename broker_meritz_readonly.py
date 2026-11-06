"""Bounded Meritz account reads through an explicitly supplied GET transport.

No credentials, network clients, files, database access, or import-time I/O live
here. The caller owns authentication, the fixed HTTPS host, timeouts, call/byte
budgets, and protected storage. ``raw_pages`` are private account evidence and
must never be printed; ``summary`` is the count/status-only public projection.

V1 covers valuation, overseas holdings and currency balances only. Historical
orders/transactions and settlement-cash certification remain unsupported.
Source: https://openapi.imeritz.com/api-spec/download/json (2026-11-06), and
https://github.com/meritz-securities/open-api/blob/main/meritz/data/corrections.json
Continuation keys belong in query parameters, preserving trailing spaces.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import re
from typing import Any, Callable


CONTRACT = "chronos.broker_meritz_readonly.v1"
RESOURCE_PATHS = (
    ("valuation", "/accounts/v1/me/valuation"),
    ("holdings", "/accounts/v1/me/overseas/holdings"),
    ("currencies", "/accounts/v1/me/overseas/currencies"),
)
ALLOWED_GET_PATHS = frozenset(path for _, path in RESOURCE_PATHS)
MAX_PAGES = 20
MAX_ROWS = 5000
_REASONS = frozenset({
    "TRANSPORT_FAILED", "RESPONSE_CONTRACT", "HTTP_STATUS", "BROKER_REJECTED",
    "DATA_SCHEMA", "UNKNOWN_CONTINUATION", "UNSUPPORTED_CONTINUATION",
    "CONTINUATION_CODE_CONFLICT", "CONTINUATION_KEY_INVALID",
    "CONTINUATION_LOOP", "DUPLICATE_ROW", "PAGE_LIMIT", "ROW_LIMIT",
    "READ_TIME_REGRESSION",
})
_HOLDING_NUMBERS = (
    "rmnd_dqty", "seln_able_dqty", "avrg_unpr", "frcr_vltn_amt", "exrt",
)
_CURRENCY_NUMBERS = ("frcr_amt", "estm_frcr_amt", "vltn_exrt")


def _utc(value: Any) -> datetime:
    if not isinstance(value, str) or "T" not in value or len(value) > 40:
        raise ValueError("READ_AT_INVALID")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError("READ_AT_INVALID")
    return parsed


def _number(value: Any) -> None:
    if type(value) not in (int, float, str) or len(str(value)) > 128:
        raise ValueError("NUMBER_INVALID")
    if isinstance(value, str) and not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value):
        raise ValueError("NUMBER_INVALID")
    try:
        if not Decimal(str(value)).is_finite():
            raise ValueError("NUMBER_INVALID")
    except InvalidOperation:
        raise ValueError("NUMBER_INVALID") from None


def _text(value: Any, maximum: int) -> None:
    if (not isinstance(value, str) or not value or len(value) > maximum
            or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ValueError("TEXT_INVALID")


def _rows(resource: str, body: dict) -> list[dict]:
    data = body.get("data")
    if resource == "valuation":
        if not isinstance(data, dict):
            raise ValueError("DATA_SCHEMA")
        _number(data.get("aset_vltn_amt"))
        return [data]
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        raise ValueError("DATA_SCHEMA")
    for row in data:
        if not isinstance(row.get("crcd"), str) or not re.fullmatch(r"[A-Z]{3}", row["crcd"]):
            raise ValueError("DATA_SCHEMA")
        for name in _HOLDING_NUMBERS if resource == "holdings" else _CURRENCY_NUMBERS:
            _number(row.get(name))
        if resource == "holdings":
            _text(row.get("iscd"), 12)
            _text(row.get("ovrs_stck_symb_iscd"), 12)
            if row.get("rmnd_clcd") not in ("1", "2", "3"):
                raise ValueError("DATA_SCHEMA")
            vendor = row.get("ovrs_exch_vndr_idno")
            if not isinstance(vendor, str) or not re.fullmatch(r"\d{4,6}", vendor):
                raise ValueError("DATA_SCHEMA")
            if row["rmnd_clcd"] == "3":
                loan_date, loan_type, serial = (row.get("loan_date"), row.get("loan_dtl_type_code"),
                                                row.get("loan_srno"))
                if (not isinstance(loan_date, str) or not re.fullmatch(r"[0-9]{8}", loan_date)
                        or not isinstance(loan_type, str) or not re.fullmatch(r"[0-9]{4}", loan_type)
                        or type(serial) not in (int, str)
                        or not re.fullmatch(r"[0-9]{1,19}", str(serial))):
                    raise ValueError("DATA_SCHEMA")
                datetime.strptime(loan_date, "%Y%m%d")
    return data


def _identity(resource: str, row: dict) -> tuple:
    if resource == "valuation":
        return ("valuation",)
    if resource == "currencies":
        return (row["crcd"],)
    base = (row["iscd"], row["crcd"], row["rmnd_clcd"])
    if row["rmnd_clcd"] != "3":
        return base
    return base + (row["loan_date"], row["loan_dtl_type_code"], str(row["loan_srno"]))


def validate_response(resource: str, response: Any) -> dict:
    """Pure, non-sensitive schema/completeness assessment of one response.

HTTP success alone is insufficient. Missing or contradictory continuation
metadata never means end-of-results. No broker messages or values are returned.
"""
    if resource not in dict(RESOURCE_PATHS):
        raise ValueError("MERITZ_RESOURCE_UNSUPPORTED")
    result = {"valid": False, "row_count": 0, "complete": False,
              "has_more": False, "reason_codes": []}
    try:
        if (not isinstance(response, dict) or type(response.get("http_status")) is not int
                or not isinstance(response.get("headers"), dict)):
            raise ValueError("RESPONSE_CONTRACT")
        _utc(response.get("read_at"))
    except (ValueError, TypeError, OverflowError):
        result["reason_codes"] = ["RESPONSE_CONTRACT"]
        return result
    if response["http_status"] != 200:
        result["reason_codes"] = ["HTTP_STATUS"]
        return result
    body = response.get("data")
    if not isinstance(body, dict):
        result["reason_codes"] = ["RESPONSE_CONTRACT"]
        return result
    code = body.get("rsp_cd")
    if code not in ("5766", "5762", "5820") or resource == "valuation" and code != "5766":
        result["reason_codes"] = ["BROKER_REJECTED"]
        return result
    try:
        rows = _rows(resource, body)
    except (ValueError, TypeError, InvalidOperation):
        result["reason_codes"] = ["DATA_SCHEMA"]
        return result
    result.update(valid=True, row_count=len(rows))
    more = body.get("tr_cont")
    if more not in ("0", "1"):
        result["reason_codes"] = ["UNKNOWN_CONTINUATION"]
    elif more == "0":
        if code == "5762":
            result["reason_codes"] = ["CONTINUATION_CODE_CONFLICT"]
        else:
            result["complete"] = True
    elif resource != "holdings":
        result["reason_codes"] = ["UNSUPPORTED_CONTINUATION"]
    elif code != "5762" or not rows:
        result["reason_codes"] = ["CONTINUATION_CODE_CONFLICT"]
    else:
        key = body.get("tr_cont_key")
        if (not isinstance(key, str) or not key.strip() or len(key) > 200
                or any(ord(char) < 32 or ord(char) == 127 for char in key)):
            result["reason_codes"] = ["CONTINUATION_KEY_INVALID"]
        else:
            result["has_more"] = True
    return result


def _collect_resource(call: Callable, resource: str, path: str, max_pages: int, max_rows: int) -> dict:
    result = {"path": path, "status": "FAILED", "row_count": 0,
              "page_count": 0, "read_access_observed": False,
              "reason_codes": [], "raw_pages": []}
    params, seen_keys, seen_rows, previous_time = {}, set(), set(), None
    for _ in range(max_pages):
        try:
            # The caller provides only a fixed-host GET transport. No arbitrary
            # method, path, credentials, or continuation headers are accepted.
            response = call(path, dict(params))
        except Exception:
            result["reason_codes"] = ["TRANSPORT_FAILED"]
            break
        result["raw_pages"].append(deepcopy(response))
        result["page_count"] += 1
        assessment = validate_response(resource, response)
        if not assessment["valid"]:
            result["reason_codes"] = assessment["reason_codes"]
            break
        current_time = _utc(response["read_at"])
        if previous_time is not None and current_time < previous_time:
            result["reason_codes"] = ["READ_TIME_REGRESSION"]
            break
        previous_time = current_time
        rows = _rows(resource, response["data"])
        if result["row_count"] + len(rows) > max_rows:
            result["reason_codes"] = ["ROW_LIMIT"]
            break
        identities = [_identity(resource, row) for row in rows]
        if len(set(identities)) != len(identities) or seen_rows.intersection(identities):
            result["reason_codes"] = ["DUPLICATE_ROW"]
            break
        seen_rows.update(identities)
        result["row_count"] += len(rows)
        result["read_access_observed"] = True
        result["status"] = "PARTIAL"
        if assessment["reason_codes"]:
            result["reason_codes"] = assessment["reason_codes"]
            break
        if assessment["complete"]:
            result["status"] = "COMPLETE"
            break
        key = response["data"]["tr_cont_key"]
        if key in seen_keys:
            result["reason_codes"] = ["CONTINUATION_LOOP"]
            break
        seen_keys.add(key)
        params = {"tr_cont": "1", "tr_cont_key": key}
    else:
        result["reason_codes"] = ["PAGE_LIMIT"]
    return result


def summarize_snapshot(snapshot: dict) -> dict:
    """Return only bounded counts/statuses; never project private raw values."""
    if (not isinstance(snapshot, dict) or snapshot.get("contract") != CONTRACT
            or snapshot.get("provider") != "meritz"
            or not isinstance(snapshot.get("resources"), dict)
            or set(snapshot["resources"]) != {name for name, _ in RESOURCE_PATHS}):
        raise ValueError("MERITZ_SNAPSHOT_CONTRACT")
    resources = {}
    for name, path in RESOURCE_PATHS:
        item = snapshot["resources"][name]
        if (not isinstance(item, dict) or item.get("path") != path
                or item.get("status") not in ("COMPLETE", "PARTIAL", "FAILED")
                or type(item.get("row_count")) is not int or not 0 <= item["row_count"] <= MAX_ROWS
                or type(item.get("page_count")) is not int or not 0 <= item["page_count"] <= MAX_PAGES
                or type(item.get("read_access_observed")) is not bool
                or not isinstance(item.get("reason_codes"), list)
                or any(not isinstance(reason, str) or reason not in _REASONS for reason in item["reason_codes"])):
            raise ValueError("MERITZ_SNAPSHOT_CONTRACT")
        resources[name] = {key: deepcopy(item[key]) for key in (
            "status", "row_count", "page_count", "read_access_observed", "reason_codes")}
    statuses = {item["status"] for item in resources.values()}
    status = "COMPLETE" if statuses == {"COMPLETE"} else (
        "FAILED" if statuses == {"FAILED"} else "PARTIAL")
    return {"provider": "meritz", "status": status, "resources": resources,
            "read_access_observed": any(item["read_access_observed"] for item in resources.values()),
            "broker_read_only_entitlement": "UNVERIFIED", "settled_cash_certified": False,
            "atomic_account_snapshot": False, "db_writes": False, "execution_authority": False,
            "historical_coverage": "NOT_REQUESTED"}


def collect_snapshot(call: Callable, *, max_pages: int = 5, max_rows: int = 5000) -> dict:
    """Explicitly read the three fixed resources, without retries or DB writes.

``COMPLETE`` means only that these reads passed the V1 schema and known paging
contract. It does not certify account-wide atomicity, settled/spendable cash,
history completeness, or broker-side read-only credentials.
"""
    if (not callable(call) or type(max_pages) is not int or not 1 <= max_pages <= MAX_PAGES
            or type(max_rows) is not int or not 1 <= max_rows <= MAX_ROWS):
        raise ValueError("MERITZ_LIMITS_INVALID")
    snapshot = {"contract": CONTRACT, "provider": "meritz", "resources": {}}
    for name, path in RESOURCE_PATHS:
        snapshot["resources"][name] = _collect_resource(call, name, path, max_pages, max_rows)
    snapshot["summary"] = summarize_snapshot(snapshot)
    snapshot["status"] = snapshot["summary"]["status"]
    return snapshot
