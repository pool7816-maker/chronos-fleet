"""Pure projection of supplied broker evidence and current FIFO quantities.

No files, credentials, database, network, order or import-time operations. The
caller verifies the selected source files and supplies its current ledger view.
Account identifiers, raw messages and authentication metadata never leave this
projection. Quantity comparison is evidence for review, never a ledger command.
"""
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re

from broker_meritz_readonly import summarize_snapshot, validate_response

CONTRACT = "chronos.broker_review.v1"
FRESHNESS_SECONDS = 900
MAX_ROWS = 10000
LABELS = {
    "NEEDS_REVIEW": "수량 대조 완료·근거 검토 필요",
    "PARTIAL": "일부 자료 미확인",
    "COMPLETE": "요청 범위 조회 완료",
    "FAILED": "조회 실패",
    "NOT_REQUESTED": "미요청",
    "MERITZ": "메리츠",
    "TOSS": "토스",
    "valuation": "계좌 평가",
    "holdings": "보유",
    "currencies": "통화별 잔고",
    "transactions": "기간 거래내역",
    "OPEN": "진행 중 주문",
    "CLOSED": "종료 주문",
    "orders": "주문내역",
    "ORDER_DATE": "주문일",
    "BROKER_TRANSACTION_DATE": "증권사 거래일·결제일 미인증",
    "KST_SETTLEMENT_DATE": "결제일(KST)",
    "KST_ORDERED_AT": "주문시각의 날짜(KST)",
    "MATCH": "관측 수량 일치",
    "DIFFERENCE": "수량 차이",
    "INCOMPLETE": "일부 보유 자료 누락",
    "RAW_BALANCE_UNCERTIFIED": "증권사 외화 잔고·결제 여부 미인증",
    "ESTIMATED_BALANCE_UNCERTIFIED": "증권사 예상 외화 잔고·결제 여부 미인증",
    "BUYING_POWER_UNCERTIFIED": "주문 가능 금액·결제 현금 아님",
}


class BrokerReviewError(ValueError):
    """Source-owned fixed codes only, never a raw provider value."""


def _fail(code="BROKER_REVIEW_SCHEMA"):
    raise BrokerReviewError(code)


def _instant(value):
    try:
        if not isinstance(value, str) or len(value) > 48:
            raise ValueError()
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            raise ValueError()
        return result.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        _fail("BROKER_REVIEW_TIME")


def _number(value, *, nonnegative=True):
    try:
        if type(value) not in (str, int, float, Decimal) or len(str(value)) > 128:
            raise ValueError()
        result = Decimal(str(value))
        if not result.is_finite() or abs(result) > Decimal("1e15") or (nonnegative and result < 0):
            raise ValueError()
        return result
    except (ValueError, InvalidOperation):
        _fail("BROKER_REVIEW_NUMBER")


def _decimal(value):
    return format(value, "f")


def _ticker(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z][A-Z0-9.^-]{0,20}", value):
        _fail("BROKER_REVIEW_SYMBOL")
    return value


def _count(value):
    return value if type(value) is int and 0 <= value <= 1_000_000 else 0


def _ledger(value):
    errors, stamp = None, None
    if isinstance(value, dict) and "positions" in value:
        rows = value["positions"]
        errors = value.get("error_count")
        if type(errors) is not int or not 0 <= errors <= 1_000_000:
            _fail("BROKER_REVIEW_LEDGER")
        stamp = value.get("observed_at")
        if stamp is not None:
            _instant(stamp)
    elif isinstance(value, dict):
        rows = [{"ticker": ticker, "quantity": quantity} for ticker, quantity in value.items()]
    else:
        rows = value
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        _fail("BROKER_REVIEW_LEDGER")
    positions = {}
    for row in rows:
        if not isinstance(row, dict):
            _fail("BROKER_REVIEW_LEDGER")
        ticker = _ticker(row.get("ticker"))
        if ticker in positions:
            _fail("BROKER_REVIEW_DUPLICATE_LEDGER_SYMBOL")
        positions[ticker] = _number(row.get("quantity"))
    return {t: q for t, q in positions.items() if q != 0}, errors, stamp


def _meritz(snapshot, now):
    try:
        safe = summarize_snapshot(snapshot)
    except (ValueError, TypeError, KeyError):
        _fail("BROKER_REVIEW_MERITZ")
    result = {"alias": "M", "provider": "MERITZ", "positions": {}, "cash": [],
              "source_times": [], "issues": [], "holdings_complete": False,
              "market_scope_certified": False, "excluded_rows": 0}
    coverage = []
    for resource in ("valuation", "holdings", "currencies"):
        item = snapshot["resources"][resource]
        pages = item.get("raw_pages")
        if not isinstance(pages, list) or len(pages) > 20:
            _fail("BROKER_REVIEW_MERITZ")
        valid_rows = []
        all_valid = True
        last_assessment = None
        for index, response in enumerate(pages):
            assessment = validate_response(resource, response)
            last_assessment = assessment
            if not assessment["valid"]:
                all_valid = False
                continue
            if assessment["reason_codes"] or (index < len(pages) - 1 and not assessment["has_more"]):
                all_valid = False
            stamp = _instant(response["read_at"])
            if stamp > now:
                _fail("BROKER_REVIEW_FUTURE_SOURCE")
            result["source_times"].append(stamp.isoformat())
            data = response["data"]["data"]
            if resource != "valuation":
                valid_rows.extend(data)
        complete = (item["status"] == "COMPLETE" and all_valid and bool(pages)
                    and last_assessment is not None and last_assessment["complete"])
        if complete and len(valid_rows) != item["row_count"] and resource != "valuation":
            _fail("BROKER_REVIEW_MERITZ_COUNT")
        coverage.append({"alias": "M", "resource": resource, "status": "COMPLETE" if complete else "PARTIAL",
                         "row_count": _count(item["row_count"]), "page_count": len(pages)})
        if resource == "holdings":
            result["holdings_complete"] = complete
            seen = set()
            for row in valid_rows:
                identity = (row["iscd"], row["crcd"], row["rmnd_clcd"],
                            row.get("loan_date"), row.get("loan_dtl_type_code"), row.get("loan_srno"))
                if identity in seen:
                    _fail("BROKER_REVIEW_DUPLICATE_HOLDING")
                seen.add(identity)
                if row["crcd"] != "USD":
                    result["excluded_rows"] += 1
                    continue
                ticker = _ticker(row["ovrs_stck_symb_iscd"])
                result["positions"][ticker] = result["positions"].get(ticker, Decimal(0)) + _number(row["rmnd_dqty"])
        if resource == "currencies":
            for row in valid_rows:
                for field, kind in (("frcr_amt", "RAW_BALANCE_UNCERTIFIED"),
                                    ("estm_frcr_amt", "ESTIMATED_BALANCE_UNCERTIFIED")):
                    result["cash"].append({"alias": "M", "provider": "MERITZ", "currency": row["crcd"],
                        "kind": kind, "amount": _decimal(_number(row[field], nonnegative=False)),
                        "settled_cash_certified": False})
    if safe["status"] != "COMPLETE":
        result["issues"].append("MERITZ_SOURCE_PARTIAL")
    return result, coverage


def _toss(snapshot, alias, now):
    if (not isinstance(snapshot, dict) or snapshot.get("broker") != "TOSS" or snapshot.get("read_only") is not True
            or not isinstance(snapshot.get("private_scope"), dict)):
        _fail("BROKER_REVIEW_TOSS")
    seq = snapshot["private_scope"].get("account_seq")
    if not isinstance(seq, str) or not re.fullmatch(r"0|[1-9][0-9]{0,18}", seq):
        _fail("BROKER_REVIEW_TOSS")
    responses = snapshot.get("raw_responses")
    summary = snapshot.get("summary")
    if not isinstance(responses, list) or len(responses) > 50 or not isinstance(summary, dict):
        _fail("BROKER_REVIEW_TOSS")
    result = {"alias": alias, "provider": "TOSS", "positions": {}, "cash": [], "source_times": [],
              "issues": [], "holdings_complete": False, "market_scope_certified": True, "excluded_rows": 0}
    seen_resources, selected = set(), False
    for response in responses:
        if not isinstance(response, dict) or response.get("http_status") != 200:
            continue
        stamp = _instant(response.get("read_at"))
        if stamp > now:
            _fail("BROKER_REVIEW_FUTURE_SOURCE")
        result["source_times"].append(stamp.isoformat())
        body = response.get("data")
        if not isinstance(body, dict) or "result" not in body or "error" in body:
            continue
        data, path = body["result"], response.get("path")
        if path == "/api/v1/accounts":
            if not isinstance(data, list):
                _fail("BROKER_REVIEW_TOSS")
            matches = [row for row in data if isinstance(row, dict) and str(row.get("accountSeq")) == seq]
            if len(matches) != 1 or matches[0].get("accountType") != "BROKERAGE":
                _fail("BROKER_REVIEW_ACCOUNT_SCOPE")
            selected = True
        elif path == "/api/v1/holdings":
            if "holdings" in seen_resources or not isinstance(data, dict) or not isinstance(data.get("items"), list):
                _fail("BROKER_REVIEW_TOSS")
            seen_resources.add("holdings")
            if len(data["items"]) > MAX_ROWS:
                _fail("BROKER_REVIEW_TOSS")
            seen = set()
            for row in data["items"]:
                if not isinstance(row, dict):
                    _fail("BROKER_REVIEW_TOSS")
                if row.get("currency") != "USD" or row.get("marketCountry") != "US":
                    result["excluded_rows"] += 1
                    continue
                ticker = _ticker(row.get("symbol"))
                if ticker in seen:
                    _fail("BROKER_REVIEW_DUPLICATE_HOLDING")
                seen.add(ticker)
                result["positions"][ticker] = _number(row.get("quantity"))
            result["holdings_complete"] = True
        elif path == "/api/v1/buying-power":
            if not isinstance(data, dict) or data.get("currency") not in ("USD", "KRW"):
                _fail("BROKER_REVIEW_TOSS")
            currency = data["currency"]
            if currency in seen_resources:
                _fail("BROKER_REVIEW_TOSS")
            seen_resources.add(currency)
            result["cash"].append({"alias": alias, "provider": "TOSS", "currency": currency,
                "kind": "BUYING_POWER_UNCERTIFIED", "amount": _decimal(_number(data.get("cashBuyingPower"))),
                "settled_cash_certified": False})
    if not selected:
        _fail("BROKER_REVIEW_ACCOUNT_SCOPE")
    if summary.get("requested_scope_complete") is not True or not result["holdings_complete"]:
        result["issues"].append("TOSS_SOURCE_PARTIAL")
    coverage = [{"alias": alias, "resource": "holdings", "status": "COMPLETE" if result["holdings_complete"] else "PARTIAL",
                 "row_count": _count(summary.get("holdings_count")), "page_count": int(result["holdings_complete"])}]
    history_complete, order_counts = summary.get("history_complete"), summary.get("order_counts")
    if not isinstance(history_complete, dict) or not isinstance(order_counts, dict):
        _fail("BROKER_REVIEW_TOSS")
    for resource in ("transactions", "OPEN", "CLOSED"):
        done = history_complete.get(resource) is True
        count = summary.get("transaction_count") if resource == "transactions" else order_counts.get(resource)
        coverage.append({"alias": alias, "resource": resource, "status": "COMPLETE" if done else "PARTIAL",
                         "row_count": _count(count), "page_count": None})
    return result, coverage, seq


def _history(value):
    if value is None:
        return {"provided": False, "status": "NOT_REQUESTED", "row_count": 0}
    if not isinstance(value, dict) or not isinstance(value.get("summary"), dict):
        _fail("BROKER_REVIEW_HISTORY")
    summary = value["summary"]
    status = summary.get("status")
    if status not in ("COMPLETE", "PARTIAL", "FAILED"):
        status = "PARTIAL"
    total = 0
    resources = summary.get("resources", {})
    if isinstance(resources, dict):
        total = sum(_count(item.get("row_count")) for item in resources.values() if isinstance(item, dict))
    return {"provided": True, "status": status, "row_count": total}


def _query_periods(toss_snapshots, history):
    """Project requested date windows; a future end is not a future fact."""
    result = []
    def append(scope, alias, start_key, end_key, definitions):
        try:
            if not isinstance(scope, dict):
                raise ValueError()
            start, end = scope.get(start_key), scope.get(end_key)
            if any(not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
                   for value in (start, end)) or date.fromisoformat(start) > date.fromisoformat(end):
                raise ValueError()
            for resource, field, expected_basis in definitions:
                if scope.get(field) != expected_basis:
                    raise ValueError()
                result.append({"alias": alias, "resource": resource, "from_date": start,
                               "to_date": end, "date_basis": expected_basis})
            return start, end
        except (TypeError, ValueError):
            _fail("BROKER_REVIEW_PERIOD")
    if history is not None:
        append(history.get("scope") if isinstance(history, dict) else None, "M", "from_date", "to_date", (
            ("orders", "orders_date_basis", "ORDER_DATE"),
            ("transactions", "transactions_date_basis", "BROKER_TRANSACTION_DATE")))
    for index, snapshot in enumerate(toss_snapshots, 1):
        scope = snapshot["summary"].get("scope")
        start, end = append(scope, f"T{index:02d}", "from", "to", (
            ("transactions", "transactions_date_basis", "KST_SETTLEMENT_DATE"),
            ("OPEN", "orders_date_basis", "KST_ORDERED_AT"),
            ("CLOSED", "orders_date_basis", "KST_ORDERED_AT")))
        for response in snapshot["raw_responses"]:
            if response.get("path") in ("/api/v1/transactions", "/api/v1/orders"):
                params = response.get("params")
                if not isinstance(params, dict) or params.get("from") != start or params.get("to") != end:
                    _fail("BROKER_REVIEW_PERIOD")
    return result


def build_review(meritz_snapshot, toss_snapshots, ledger_positions, *, observed_at, history=None, source_refs=None):
    """Build a private, account-number-free review from explicitly selected inputs.

    ``ledger_positions`` is preferably ``{positions: [{ticker, quantity}],
    error_count: int, observed_at: ISO}``; a simple ticker-to-quantity mapping or
    position list is accepted with its error count kept unknown. Meritz USD
    holdings remain market-unverified, rather than inferring a US market from
    their currency. ``source_refs`` contains SHA256 values only; keys are dropped.
    """
    now = _instant(observed_at)
    ledger, errors, ledger_at = _ledger(ledger_positions)
    if ledger_at is not None and _instant(ledger_at) > now:
        _fail("BROKER_REVIEW_FUTURE_SOURCE")
    if not isinstance(toss_snapshots, list) or not 1 <= len(toss_snapshots) <= 5:
        _fail("BROKER_REVIEW_TOSS")
    accounts, coverage = [], []
    account, rows = _meritz(meritz_snapshot, now)
    accounts.append(account)
    coverage.extend(rows)
    identities = set()
    for index, snapshot in enumerate(toss_snapshots, 1):
        account, rows, identity = _toss(snapshot, f"T{index:02d}", now)
        if identity in identities:
            _fail("BROKER_REVIEW_DUPLICATE_ACCOUNT")
        identities.add(identity)
        accounts.append(account)
        coverage.extend(rows)
    refs = [] if source_refs is None else (list(source_refs.values()) if isinstance(source_refs, dict) else source_refs)
    if not isinstance(refs, list) or len(refs) > 30 or any(not isinstance(ref, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", ref) for ref in refs):
        _fail("BROKER_REVIEW_SOURCE_REFERENCE")
    totals, position_rows, cash, times, issues = {}, [], [], [], []
    for account in accounts:
        for ticker, quantity in sorted(account["positions"].items()):
            if quantity == 0:
                continue
            totals[ticker] = totals.get(ticker, Decimal(0)) + quantity
            position_rows.append({"alias": account["alias"], "provider": account["provider"], "ticker": ticker,
                                  "quantity": _decimal(quantity), "currency": "USD"})
        cash.extend(account["cash"])
        times.extend(account["source_times"])
        issues.extend(account["issues"])
    complete_holdings = all(account["holdings_complete"] for account in accounts)
    differences = []
    for ticker in sorted(set(ledger) | set(totals)):
        current, broker = ledger.get(ticker, Decimal(0)), totals.get(ticker, Decimal(0))
        delta = broker - current
        state = "INCOMPLETE" if not complete_holdings else ("MATCH" if abs(delta) <= Decimal("0.00000001") else "DIFFERENCE")
        differences.append({"ticker": ticker, "ledger_quantity": _decimal(current),
                            "broker_quantity": _decimal(broker) if complete_holdings else None,
                            "observed_partial_quantity": _decimal(broker) if not complete_holdings else None,
                            "delta": _decimal(delta) if complete_holdings else None, "state": state})
    if errors is None or errors > 0:
        issues.append("LEDGER_HISTORY_UNCERTIFIED")
    oldest = min((_instant(stamp) for stamp in times), default=None)
    age = int((now - oldest).total_seconds()) if oldest else None
    result = {"contract": CONTRACT, "observed_at": now.isoformat(), "ledger_observed_at": ledger_at,
        "status": "PARTIAL" if not complete_holdings or issues else "NEEDS_REVIEW",
        "positions": position_rows, "comparison": differences, "cash": cash, "coverage": coverage,
        "query_periods": _query_periods(toss_snapshots, history),
        "accounts": [{"alias": account["alias"], "provider": account["provider"],
                      "excluded_rows": account["excluded_rows"], "holdings_complete": account["holdings_complete"],
                      "market_scope_certified": account["market_scope_certified"]} for account in accounts],
        "history": _history(history), "source_times": sorted(set(times)), "oldest_source_at": oldest.isoformat() if oldest else None,
        "source_age_seconds": age, "stale_at_review": age is None or age > FRESHNESS_SECONDS,
        "source_sha256": [ref.lower() for ref in refs], "ledger_error_count": errors,
        "issues": sorted(set(issues)), "holdings_traversal_complete": complete_holdings,
        "account_scope_certified": False, "market_scope_certified": False, "atomic_account_snapshot": False,
        "quantity_match_tolerance": "0.00000001", "settled_cash_certified": False, "financial_import_allowed": False, "db_writes": False,
        "execution_authority": False, "original_startpoint_changed": False}
    result["review_id"] = hashlib.sha256(json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return result
