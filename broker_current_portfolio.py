"""Current broker holdings and cash observations for portfolio displays."""

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, localcontext

from broker_collection_plan import KST
from broker_collection_review import load_broker_collection_review
from broker_sync_snapshot import PROVIDERS, build_account_snapshot


CONTRACT = "chronos.broker_current_portfolio.v1"
CASH_BASES = {
    "meritz": (("balance", "MERITZ_BALANCE"), ("estimated_balance", "MERITZ_ESTIMATED_BALANCE")),
    "toss": (("buying_power", "TOSS_BUYING_POWER"),),
}


def _cash_rows(accounts):
    return [
        {"provider": provider, "currency": row["currency"], "basis": basis, "amount": row[field],
         "observed_at": account["cash"]["observed_at"]}
        for provider, account in accounts.items()
        for row in (account["cash"]["rows"] or [])
        for field, basis in CASH_BASES[provider]
    ]


def _total(rows, field):
    values = [row[field] for row in rows]
    if None in values:
        return None
    with localcontext() as context:
        context.prec = 64
        return format(sum(map(Decimal, values), Decimal(0)), "f")


def _shared_value(rows, field):
    values = {None if row[field] is None else Decimal(row[field]) for row in rows}
    if len(values) == 1 and None not in values:
        return format(values.pop(), "f")
    return None


def _positions(accounts):
    groups = defaultdict(list)
    for provider, account in accounts.items():
        for row in account["holdings"]["rows"]:
            if Decimal(row["quantity"]) != 0:
                # Without a common market identity, equal display symbols are
                # not evidence that two providers hold the same instrument.
                groups[row["symbol"], row["currency"], row["market"] or provider].append((provider, row))
    positions = []
    for (symbol, currency, _), group in sorted(groups.items()):
        rows = [row for _, row in group]
        positions.append({
            "symbol": symbol, "currency": currency, "market": rows[0]["market"],
            "quantity": _total(rows, "quantity"),
            "market_value": _total(rows, "market_value"),
            "cost": _total(rows, "cost"),
            "profit_loss": _total(rows, "profit_loss"),
            "price": _shared_value(rows, "price"),
            "average_price": _shared_value(rows, "average_price"),
            "providers": sorted({provider for provider, _ in group}),
        })
    return positions


def _reported_amounts(valuation, cash):
    balances = {}
    for row in cash:
        if row["basis"] != "MERITZ_ESTIMATED_BALANCE":
            balances.setdefault(row["currency"], []).append(row)
    # A display sum of observed funds, with source labels retained on every row.
    cash_totals = {currency: _total(rows, "amount") for currency, rows in balances.items()}
    asset_totals = {
        currency: _total([{"amount": value}, {"amount": cash_totals.get(currency, "0")}], "amount")
        for currency, value in valuation.items()
    }
    return cash_totals, asset_totals


def observed_usd_allocation(view):
    """Return USD observation weights for presentation, without execution authority."""
    total = view["reported_value_by_currency"].get("USD")
    cash = view["reported_cash_by_currency"].get("USD")
    if total is None or cash is None or Decimal(total) <= 0:
        return None
    usd_positions = [row for row in view["positions"] if row["currency"] == "USD"]
    if any(row["market"] != "US" for row in usd_positions):
        return None
    denominator = Decimal(total)
    values = defaultdict(Decimal)
    for row in usd_positions:
        values[row["symbol"]] += Decimal(row["market_value"])
    cash_equiv = Decimal(cash) + values.get("SGOV", Decimal(0))
    return {
        "total_value_usd": float(denominator),
        "market_values_usd": {symbol: float(value) for symbol, value in values.items()},
        "weights_pct": {symbol: float(100 * value / denominator) for symbol, value in values.items()},
        "cash_pct": float(100 * Decimal(cash) / denominator),
        "cash_equiv_weight_pct": float(100 * cash_equiv / denominator),
        "cash_equiv_value_usd": float(cash_equiv),
    }


def build_current_portfolio(review, *, now=None):
    """Consolidate only the supported account observations from the same collection run."""
    snapshot = build_account_snapshot(review, now=now, include_valuation=True)
    accounts = snapshot["accounts"]
    cash = _cash_rows(accounts)
    status = snapshot["status"]
    cohort_at, positions, valuation = None, None, {}
    reason = None if status == "CURRENT" else "INCOMPLETE_ACCOUNT_DATA"
    if status == "CURRENT":
        attempts = [review["resources"][f"{provider}.holdings"]["attempt"] for provider in PROVIDERS]
        if len({(item["run_evidence"], item["attempt_at"]) for item in attempts}) != 1:
            status, reason = "PARTIAL", "DIFFERENT_COLLECTION_ROUNDS"
        else:
            cohort_at = accounts[PROVIDERS[0]]["cohort_at"]
            positions = _positions(accounts)
            by_currency = {row["currency"]: [] for row in cash}
            for position in positions:
                by_currency.setdefault(position["currency"], []).append(position)
            valuation = {currency: _total(rows, "market_value") for currency, rows in sorted(by_currency.items())}
    cash_totals, asset_totals = _reported_amounts(valuation, cash) if positions is not None else ({}, {})
    return {
        **snapshot, "contract": CONTRACT, "status": status, "reason": reason,
        "cohort_at": cohort_at, "positions": positions, "valuation_by_currency": valuation, "cash": cash,
        "reported_cash_by_currency": cash_totals, "reported_value_by_currency": asset_totals,
    }


def load_current_portfolio(*, now=None):
    """Read protected local evidence without contacting the broker or touching the ledger."""
    now = datetime.now(timezone.utc) if now is None else now
    try:
        review = load_broker_collection_review(now=now, include_valuation=True)
        return build_current_portfolio(review, now=now)
    except (OSError, ValueError):
        snapshot = build_current_portfolio({"last_run_at": None, "resources": {}}, now=now)
        return {**snapshot, "reason": "BROKER_DATA_UNAVAILABLE"}
