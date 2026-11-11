"""Coherent, read-only account observations from committed collection evidence."""
from datetime import datetime, timedelta, timezone

from broker_collection_plan import KST
from broker_collection_review import DETAIL_LIMIT, _currency, _instant, _safe_symbol, load_broker_collection_review
from broker_collection_state import _pin
from broker_monitor import _DUE
from broker_review import _number


CONTRACT = "chronos.broker_account_snapshot.v1"
PROVIDERS = ("meritz", "toss")
_BAD_OBSERVATION = (AttributeError, KeyError, OverflowError, TypeError, ValueError)
_BINDING_FIELDS = ("run_evidence", "evidence_sha256", "account_scope_sha256", "attempt_at", "stored_at", "row_count")
_VALUATION_FIELDS = ("market_value", "price", "cost", "average_price", "profit_loss", "sellable_quantity")


def _unavailable(status, *, observed_at=None, row_count=None):
    return {"status": status, "observed_at": observed_at, "row_count": row_count, "rows": None}


def _valuation_number(value, *, nonnegative=False):
    try:
        parsed = _number(value, nonnegative=nonnegative)
        if parsed.as_tuple().exponent >= -30:
            return format(parsed, "f")
    except ValueError:
        pass
    return None


def _row(provider, kind, value, *, include_valuation=False):
    currency = _currency(value["currency"])
    if currency is None:
        raise ValueError("SNAPSHOT_CURRENCY")
    if kind == "holdings":
        symbol = _safe_symbol(value["symbol"])
        if symbol is None:
            raise ValueError("SNAPSHOT_SYMBOL")
        _number(value["quantity"], nonnegative=False)
        row = {"symbol": symbol, "currency": currency, "quantity": value["quantity"]}
        if include_valuation:
            quantity = _valuation_number(row["quantity"])
            if quantity is None:
                raise ValueError("SNAPSHOT_QUANTITY")
            row.update(quantity=quantity, market=_safe_symbol(value.get("market")))
            row.update({field: _valuation_number(value.get(field), nonnegative=field in ("price", "average_price"))
                        for field in _VALUATION_FIELDS})
            if row["price"] is not None and _number(row["price"]) == 0:
                row["price"] = None
            if (row["price"] is None and _number(quantity, nonnegative=False) != 0
                    and row["market_value"] is not None and _number(row["market_value"], nonnegative=False) == 0):
                row["market_value"] = None
        return row
    fields = ("balance", "estimated_balance") if provider == "meritz" else ("buying_power",)
    for field in fields:
        _number(value[field], nonnegative=provider == "toss")
    cash = {field: value[field] for field in fields}
    if include_valuation:
        cash = {field: _valuation_number(amount, nonnegative=provider == "toss") for field, amount in cash.items()}
        if None in cash.values():
            raise ValueError("SNAPSHOT_CASH")
    return {"currency": currency, **cash}


def _observation(value, provider, kind, now, latest_run, required_day, *, include_valuation=False):
    if value is None:
        return _unavailable("MISSING"), None
    try:
        attempt = value["attempt"]
        if attempt is None:
            return _unavailable("MISSING"), None
        if attempt["status"] in ("PARTIAL", "FAILED"):
            return _unavailable("INCOMPLETE"), None
        complete = value["complete"]
        if attempt["status"] != "COMPLETE" or complete["status"] != "COMPLETE":
            raise ValueError("SNAPSHOT_COMPLETION")
        if any(attempt[field] != complete[field] for field in _BINDING_FIELDS):
            return _unavailable("INCONSISTENT"), None
        run_pin, account_pin = (_pin(attempt[field]) for field in ("run_evidence", "account_scope_sha256"))
        _pin(attempt["evidence_sha256"])
        stored_at, cohort_at = _instant(attempt["stored_at"]), _instant(attempt["attempt_at"])
        if latest_run is None or not stored_at <= cohort_at <= latest_run <= now:
            raise ValueError("SNAPSHOT_TIME")
        count, rows = attempt["row_count"], complete["rows"]
        if type(count) is not int or count < 0 or type(rows) is not list or len(rows) != min(count, DETAIL_LIMIT):
            raise ValueError("SNAPSHOT_COUNT")
        observation = {"observed_at": stored_at.isoformat(), "row_count": count}
        if stored_at.date() < required_day:
            return _unavailable("STALE", **observation), None
        if count > DETAIL_LIMIT:
            return _unavailable("TRUNCATED", **observation), None
        projected = [_row(provider, kind, row, include_valuation=include_valuation) for row in rows]
        if provider == "toss" and kind == "cash" and sorted(row["currency"] for row in projected) != ["KRW", "USD"]:
            raise ValueError("SNAPSHOT_TOSS_CASH")
        return {"status": "CURRENT", **observation, "rows": projected}, (run_pin, account_pin, cohort_at)
    except _BAD_OBSERVATION:
        return _unavailable("MALFORMED"), None


def _withheld(value, status):
    return {**value, "status": status, "rows": None}


def _account(provider, resources, now, latest_run, required_day, *, include_valuation=False):
    holdings, holding_scope = _observation(resources.get(f"{provider}.holdings"), provider, "holdings",
                                           now, latest_run, required_day, include_valuation=include_valuation)
    cash, cash_scope = _observation(resources.get(f"{provider}.cash"), provider, "cash",
                                    now, latest_run, required_day, include_valuation=include_valuation)
    if holding_scope is not None and holding_scope == cash_scope:
        return {"status": "CURRENT", "cohort_at": holding_scope[2].isoformat(), "holdings": holdings, "cash": cash}
    if holding_scope is not None:
        holdings = _withheld(holdings, "INCONSISTENT" if cash_scope is not None else "UNPAIRED")
    if cash_scope is not None:
        cash = _withheld(cash, "INCONSISTENT" if holding_scope is not None else "UNPAIRED")
    return {"status": "UNAVAILABLE", "cohort_at": None, "holdings": holdings, "cash": cash}


def build_account_snapshot(review, *, now=None, include_valuation=False):
    """Pair the newest complete, fresh observations from one verified run per provider.

    `observed_at` is the evidence storage time. Holdings and cash in the same
    run are sequential observations, and each cash field keeps its source meaning.
    Absent observations are represented by None rather than zero or empty rows.
    """
    now = datetime.now(timezone.utc) if now is None else now
    try:
        if not isinstance(now, datetime) or now.utcoffset() is None or type(review["resources"]) is not dict:
            raise ValueError()
        now = now.astimezone(KST)
        latest_run = _instant(review["last_run_at"]) if review["last_run_at"] is not None else None
        if latest_run is not None and latest_run > now:
            raise ValueError()
    except _BAD_OBSERVATION:
        raise ValueError("ACCOUNT_SNAPSHOT_UNAVAILABLE") from None
    required_day = now.date() - timedelta(days=now.time() < _DUE)
    accounts = {provider: _account(provider, review["resources"], now, latest_run, required_day,
                                   include_valuation=include_valuation)
                for provider in PROVIDERS}
    available = sum(account["status"] == "CURRENT" for account in accounts.values())
    status = "CURRENT" if available == len(PROVIDERS) else "PARTIAL" if available else "UNAVAILABLE"
    return {"contract": CONTRACT, "checked_at": now.isoformat(),
            "last_run_at": latest_run.isoformat() if latest_run else None, "status": status, "accounts": accounts,
            "settled_cash_certified": False, "financial_import_allowed": False}


def load_account_snapshot(*, now=None):
    """Read the local committed collection chain and project account observations."""
    now = datetime.now(timezone.utc) if now is None else now
    return build_account_snapshot(load_broker_collection_review(now=now), now=now)
