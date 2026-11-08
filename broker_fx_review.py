"""Project pinned exchange-history evidence into a read-only review.

The caller verifies source manifests and reads protected history files first.
Completeness refers to the requested windows and their page traversal.
"""
from datetime import date
from decimal import Decimal
import re

from broker_meritz_fx_history import CONTRACT as MERITZ_HISTORY_CONTRACT


CONTRACT = "chronos.broker_fx_review.v1"
DATE_BASES = {"meritz": "BROKER_TRANSACTION_DATE", "toss": "KST_SETTLEMENT_DATE"}
STATUSES = ("COMPLETE", "PARTIAL", "FAILED")
ISSUES = (
    "MISSING_SOURCE", "COVERAGE_GAP", "OVERLAPPING_WINDOWS",
    "SOURCE_PARTIAL", "SOURCE_FAILED", "INVALID_SOURCE",
)
MAX_SOURCES = 128
MAX_ROWS = 25_000


class FxReviewError(ValueError):
    """A fixed diagnostic without source contents."""


def _day(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise FxReviewError("INVALID_RANGE")


def _range(from_date, to_date):
    start, end = _day(from_date), _day(to_date)
    if start > end:
        raise FxReviewError("INVALID_RANGE")
    return start.toordinal(), end.toordinal()


def _dates(start, end):
    return {"from_date": date.fromordinal(start).isoformat(), "to_date": date.fromordinal(end).isoformat()}


def _amount(value, *, nullable=False, signed=False):
    if nullable and value is None:
        return None
    if (not isinstance(value, str) or len(value) > 512
            or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value)
            or not signed and Decimal(value) < 0):
        raise FxReviewError("INVALID_SOURCE")
    return value


def _row(provider, direction, day, currency, amount_krw, amount_fx, rate, state,
         *, net_amount=None, commission=None, tax=None):
    return {
        "provider": provider, "direction": direction, "day": day, "currency": currency,
        "amount_krw": amount_krw, "amount_fx": amount_fx, "applied_rate": rate,
        "state": state, "date_basis": DATE_BASES[provider],
        "net_amount": net_amount, "commission": commission, "tax": tax,
    }


def _meritz_row(observation):
    direction = observation["exchange_kind"]
    state = observation["processing_state"]
    if (direction not in ("FOREIGN_BUY", "FOREIGN_SELL", "CANCELLATION")
            or state not in ("BROKER_REPORTED_EXCHANGE", "PROCESSING_UNCONFIRMED", "CANCELLATION_REVIEW")
            or (direction == "CANCELLATION") != (state == "CANCELLATION_REVIEW")):
        raise FxReviewError("INVALID_SOURCE")
    legs = observation["reported_legs"]
    if not isinstance(legs, list) or len(legs) != 2:
        raise FxReviewError("INVALID_SOURCE")
    krw, foreign = legs
    currency = foreign["currency"]
    if (krw["currency"] != "KRW" or currency == "KRW" or not isinstance(currency, str)
            or not re.fullmatch(r"[A-Z]{3}", currency)):
        raise FxReviewError("INVALID_SOURCE")
    amount_krw = _amount(krw["amount"], signed=True)
    amount_fx = _amount(foreign["amount"], signed=True)
    rate = _amount(observation["observed_applied_rate"], signed=True)
    if state == "BROKER_REPORTED_EXCHANGE" and min(map(Decimal, (amount_krw, amount_fx, rate))) <= 0:
        raise FxReviewError("INVALID_SOURCE")
    return _row("meritz", direction, observation["exchange_day"], currency, amount_krw, amount_fx, rate, state)


def _toss_row(observation):
    direction, currency = observation["transaction_type"], observation["currency"]
    cancelled = observation["is_cancellation"]
    rate = _amount(observation["exchange_rate"], nullable=True)
    if (direction not in ("EXCHANGE_IN", "EXCHANGE_OUT") or currency not in ("KRW", "USD")
            or type(cancelled) is not bool or observation["settled"] is not True
            or currency == "KRW" and rate is not None):
        raise FxReviewError("INVALID_SOURCE")
    amount = _amount(observation["amount"], nullable=True)
    return _row(
        "toss", direction, observation["settlement_date"], currency,
        amount if currency == "KRW" else None, amount if currency == "USD" else None, rate,
        "CANCELLATION_REVIEW" if cancelled else "UNPAIRED_CURRENCY_LEG",
        net_amount=_amount(observation["net_amount"], nullable=True),
        commission=_amount(observation["commission"]),
        tax=_amount(observation["tax"]),
    )


def _project_history(provider, start, end, history):
    if history is None:
        return "FAILED", []
    summary = history["summary"]
    status = summary["status"]
    if provider == "meritz":
        if (history["contract"] != MERITZ_HISTORY_CONTRACT or history["provider"] != provider
                or history["status"] != status or summary["provider"] != provider):
            raise FxReviewError("INVALID_SOURCE")
        scope, observations = history["scope"], history["observations"]
        basis, pagination = scope["date_basis"], summary["page_traversal_complete"]
        project = _meritz_row
    else:
        if history["broker"] != "TOSS" or summary["broker"] != "TOSS" or history["read_only"] is not True:
            raise FxReviewError("INVALID_SOURCE")
        scope, observations = history["private_scope"], history["rows"]
        basis, pagination = summary["date_basis"], summary["pagination_complete"]
        project = _toss_row
    row_count = summary["row_count"]
    if (status not in STATUSES or pagination is not (status == "COMPLETE")
            or summary["financial_import_allowed"] is not False or basis != DATE_BASES[provider]
            or _range(scope["from_date"], scope["to_date"]) != (start, end)
            or not isinstance(observations, list) or type(row_count) is not int
            or row_count != len(observations) or row_count > MAX_ROWS
            or status == "FAILED" and observations):
        raise FxReviewError("INVALID_SOURCE")
    rows = []
    for item in observations:
        row = project(item)
        if not start <= _day(row["day"]).toordinal() <= end:
            raise FxReviewError("INVALID_SOURCE")
        rows.append(row)
    return status, rows


def _coverage(provider, windows, start, end):
    """Separate unqueried dates from explicitly failed or overlapping windows."""
    issues = set()
    if not windows:
        issues.add("MISSING_SOURCE")
    ordered = sorted(windows, key=lambda item: item[:2])
    cursor, gaps, overlaps = start, [], set()
    for index, (first, last, _) in enumerate(ordered):
        if first < cursor:
            overlaps.update((furthest, index))
        elif first > cursor:
            gaps.append(_dates(cursor, first - 1))
        if last >= cursor:
            furthest = index
            cursor = last + 1
    if cursor <= end:
        gaps.append(_dates(cursor, end))
    if gaps:
        issues.add("COVERAGE_GAP")
    if overlaps:
        issues.add("OVERLAPPING_WINDOWS")

    scope_rows, inspected = [], []
    for index, (first, last, history) in enumerate(ordered):
        if index in overlaps:
            status, rows = "FAILED", []
        else:
            try:
                status, rows = _project_history(provider, first, last, history)
            except (FxReviewError, KeyError, TypeError):
                issues.add("INVALID_SOURCE")
                status, rows = "FAILED", []
            else:
                if status != "COMPLETE":
                    issues.add("SOURCE_" + status)
        if len(scope_rows) + len(rows) > MAX_ROWS:
            raise FxReviewError("REVIEW_ROW_LIMIT")
        scope_rows.extend(rows)
        inspected.append({**_dates(first, last), "status": status, "row_count": len(rows)})

    status = "COMPLETE" if not issues else (
        "PARTIAL" if any(window["status"] != "FAILED" for window in inspected) else "FAILED"
    )
    coverage = {
        "status": status, "date_basis": DATE_BASES[provider], "row_count": len(scope_rows),
        "windows": inspected, "gaps": gaps, "issues": [code for code in ISSUES if code in issues],
    }
    return coverage, scope_rows


def build_review(sources, *, from_date, to_date):
    """Combine provider windows without pairing, deduplicating or totaling amounts."""
    start, end = _range(from_date, to_date)
    if not isinstance(sources, list) or len(sources) > MAX_SOURCES:
        raise FxReviewError("INVALID_SOURCES")
    groups = {provider: [] for provider in DATE_BASES}
    for source in sources:
        if not isinstance(source, dict):
            raise FxReviewError("INVALID_SOURCE")
        provider = source.get("provider")
        pin = source.get("manifest_sha256")
        first, last = _range(source.get("from_date"), source.get("to_date"))
        if (not isinstance(provider, str) or provider not in DATE_BASES or not isinstance(pin, str)
                or not re.fullmatch(r"[0-9a-f]{64}", pin) or not start <= first <= last <= end
                or "history" not in source):
            raise FxReviewError("INVALID_SOURCE")
        groups[provider].append((first, last, source["history"]))

    coverage, rows = {}, []
    for provider, windows in groups.items():
        coverage[provider], projected = _coverage(provider, windows, start, end)
        if len(rows) + len(projected) > MAX_ROWS:
            raise FxReviewError("REVIEW_ROW_LIMIT")
        rows.extend(projected)

    statuses = {item["status"] for item in coverage.values()}
    status = statuses.pop() if len(statuses) == 1 else "PARTIAL"
    return {
        "contract": CONTRACT, **_dates(start, end), "status": status, "coverage": coverage,
        "rows": sorted(rows, key=lambda row: row["day"], reverse=True),
        "canonical_write": False, "financial_import_allowed": False,
        "historical_coverage_certified": False, "settlement_certified": False, "stock_trade_fx_certified": False,
    }
