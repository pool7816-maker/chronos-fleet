"""Simulate new USD contributions at a fixed, explicitly selected core stage."""

from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP

from analyzers.adaptive_engine import _restore_allocations, effective_bands
from config import ADAPTIVE_GROWTH_POLICY
from strategy_registry import destination_strategic_tickers


_CASH = "CASH_EQUIV"
_CASH_KEYS = set(ADAPTIVE_GROWTH_POLICY["cash_equiv"]["components"]) | {
    _CASH, "CASH", "USD", "KRW", "SETTLED_CASH", "BUYING_POWER", "CREDIT",
}
_BOUNDARIES = ("hard_floor", "soft_min", "target", "soft_max", "hard_cap")


def _number(value, label):
    try:
        number = Decimal(str(value))
    except (ValueError, InvalidOperation):
        raise ValueError(f"{label} must be a finite nonnegative number") from None
    if not number.is_finite() or number < 0:
        raise ValueError(f"{label} must be a finite nonnegative number")
    return number


def _money(value, label):
    return int((_number(value, label) * 100).to_integral_value(rounding=ROUND_HALF_UP))


def _fraction(value, label):
    number = _number(value, label)
    if number > 1:
        raise ValueError(f"{label} exceeds 1")
    return number


def _portion(cents, fraction):
    return int((cents * Decimal(str(fraction))).to_integral_value(rounding=ROUND_FLOOR))


def _tickers(items):
    if isinstance(items, str):
        raise ValueError("expected a collection of tickers")
    result = set()
    for ticker in items:
        if not isinstance(ticker, str) or not ticker.strip():
            raise ValueError("ticker must be a nonempty string")
        result.add(ticker.strip().upper())
    return result


def _assets(market_values):
    result = {}
    for ticker, value in market_values.items():
        key, = _tickers([ticker])
        if key in _CASH_KEYS or key in result:
            raise ValueError(f"duplicate, cash or credit input in market_values_usd: {key}")
        result[key] = _money(value, key)
    return result


def _core_bands(core_bands):
    result = {}
    for ticker, band in core_bands.items():
        key, = _tickers([ticker])
        if key in result or key in _CASH_KEYS or key in {"QQQM", "QLD"}:
            raise ValueError(f"invalid or duplicate core ticker: {key}")
        boundaries = [_fraction(band.get(name), name) for name in _BOUNDARIES]
        if boundaries != sorted(boundaries):
            raise ValueError(f"unordered core band: {key}")
        result[key] = dict(zip(_BOUNDARIES, map(float, boundaries)))
    if not result:
        raise ValueError("core bands required")
    return result


def _fund_period(balances, period, core, eligible, satellite_value, default_qld_cap):
    state = period.get("market_state")
    if state not in ADAPTIVE_GROWTH_POLICY["growth_by_state"]:
        raise ValueError(f"unknown market state: {state}")
    deposit = _money(period.get("contribution_usd"), "contribution_usd")
    total = sum(balances.values()) + deposit
    if total <= 0:
        raise ValueError("a positive portfolio or contribution is required")
    qld_cap = period.get("qld_effective_cap_pct", default_qld_cap)
    if qld_cap is not None:
        qld_cap = float(_number(qld_cap, "qld_effective_cap_pct"))
        if qld_cap > 100:
            raise ValueError("qld_effective_cap_pct exceeds 100")
    blocked = _tickers(period.get("blocked_buy_tickers", ()))
    park = _fraction(period.get("contribution_park_fraction", 0), "contribution_park_fraction")
    ready = period.get("data_ready", True)
    if type(ready) is not bool:
        raise ValueError("data_ready must be boolean")
    production = effective_bands(state, qld_effective_cap_pct=qld_cap)
    growth = {ticker: production[ticker] for ticker in ("QLD", "QQQM")}
    bands = {ticker: band for ticker, band in {**core, **growth}.items()
             if ticker in (eligible | growth.keys()) and ticker not in blocked}
    # A stressed QLD cap can be lower than its state's floor or target.
    bands = {ticker: {key: min(band[key], band["hard_cap"]) for key in _BOUNDARIES}
             for ticker, band in bands.items()}
    virtual = {ticker: balances.get(ticker, 0) for ticker in bands}
    if "QQQM" in virtual:
        virtual["QQQM"] += satellite_value
    floor_gap = any(virtual[ticker] < _portion(total, band["hard_floor"])
                    for ticker, band in bands.items())
    accumulation = ADAPTIVE_GROWTH_POLICY["accumulation"][state]
    available = _portion(deposit, 1 - park) if ready else 0
    momentum_cash = 0
    if state in ("Green", "Amber"):
        if floor_gap:
            budget = _portion(available, 1 - Decimal(str(accumulation["cash_equiv"])))
        else:
            budget = _portion(available, accumulation["restore"])
            momentum_cash = _portion(available, accumulation["momentum"])
    else:
        budget = _portion(available, accumulation.get("hard_floor_restore_max", 0))
    budget = min(budget, available)
    reserved_cash = deposit - budget
    remaining = budget
    rows = []

    def add(ticker, cents, stage):
        if cents > 0:
            balances[ticker] = balances.get(ticker, 0) + cents
            rows.append({"ticker": ticker, "stage": stage, "amount_usd": cents / 100})

    def restore(stages):
        nonlocal remaining
        # The canonical water-fill ranks relative shortages. Bound each rounded
        # row in cents so several sub-cent shares cannot overrun a deposit or cap.
        planned, _ = _restore_allocations(
            budget_usd=remaining / 100, weights_pct={}, total_after_funding_usd=total / 100,
            bands=bands, current_values_usd={k: v / 100 for k, v in virtual.items()},
            stages=stages,
        )
        for row in planned:
            ticker, stage = row["ticker"], row["stage"]
            room = max(0, _portion(total, bands[ticker][stage]) - virtual[ticker])
            cents = min(remaining, room, _money(row["amount_usd"], "allocation"))
            add(ticker, cents, stage)
            remaining -= cents
            virtual[ticker] += cents

    restore(("hard_floor",))
    if state in ("Green", "Amber"):
        cash_min = _portion(total, production[_CASH]["soft_min"])
        gap = max(0, cash_min - balances[_CASH] - reserved_cash)
        extra_cash = min(remaining, gap)
        add(_CASH, extra_cash, "CASH_SOFT_MIN")
        remaining -= extra_cash
        restore(("soft_min", "target"))
    add(_CASH, reserved_cash + remaining, "STATE_CASH" if ready else "DATA_HOLD")
    return {
        "market_state": state, "contribution_usd": deposit / 100, "allocations": rows,
        "hard_floor_breached": floor_gap, "momentum_shadow_cash_usd": momentum_cash / 100,
        "total_after_usd": total / 100, "cash_equiv_after_usd": balances[_CASH] / 100,
        "growth_bucket_after_pct": round((balances.get("QQQM", 0) + satellite_value) / total * 100, 4),
        "balances_after_usd": {key: value / 100 for key, value in balances.items()},
    }


def simulate_core_transition_contributions(
    *, market_values_usd, cash_equiv_value_usd, periods, core_bands,
    retiring_tickers, new_buy_tickers=None, qld_effective_cap_pct=None,
):
    """Project a sequence of hypothetical deposits without prices, trades or promotion.

    market_values_usd contains each security once, excluding cash equivalents.
    cash_equiv_value_usd includes SGOV and converted ledger cash once. Balances
    and contributions are rounded to cents. No forecast returns or fees accrue.
    Pass the stage's explicit new_buy_tickers to preserve stage-zero eligibility.
    """
    balances = _assets(market_values_usd)
    balances[_CASH] = _money(cash_equiv_value_usd, "cash_equiv_value_usd")
    original_total = sum(balances.values())
    core = _core_bands(core_bands)
    retiring = _tickers(retiring_tickers)
    eligible = _tickers(new_buy_tickers) if new_buy_tickers is not None else core.keys() - retiring
    if not eligible <= core.keys():
        raise ValueError("new_buy_tickers must belong to core_bands")
    strategic = destination_strategic_tickers() | retiring | {
        ticker for ticker, band in core.items() if band["target"] > 0
    }
    satellite_value = sum(value for key, value in balances.items() if key not in strategic)
    results = []
    for index, period in enumerate(periods, 1):
        result = _fund_period(balances, period, core, eligible, satellite_value, qld_effective_cap_pct)
        results.append({"period": index, **result})
    if not results:
        raise ValueError("at least one scenario period is required")
    return {
        "state": "SCENARIO_READY", "review_only": True, "orders_enabled": False,
        "automatic_phase_advance": False, "initial_total_usd": original_total / 100,
        "total_contributions_usd": (sum(balances.values()) - original_total) / 100,
        "periods": results,
    }


def compare_core_funding(*, market_values_usd, cash_equiv_value_usd, market_state,
                         selected_stage, destination_stage, after_contributions_usd,
                         qld_effective_cap_pct=None):
    """Compare static band gaps on the same USD book, without pricing trades."""
    current = _assets(market_values_usd)
    current[_CASH] = _money(cash_equiv_value_usd, "cash_equiv_value_usd")
    after = dict(after_contributions_usd)
    dca_cash = after.pop(_CASH)
    post_dca = _assets(after)
    post_dca[_CASH] = _money(dca_cash, "cash_equiv_value_usd")
    variable = effective_bands(market_state, qld_effective_cap_pct=qld_effective_cap_pct)
    results = []
    for route, stage, values in (
        ("DEPOSITS_ONLY", selected_stage, post_dca),
        ("STAGED", selected_stage, current),
        ("ALL_AT_ONCE", destination_stage, current),
    ):
        total = sum(values.values())
        if total <= 0:
            continue
        bands = stage["bands"]
        eligible = stage["new_buy_tickers"]
        sell_excess = sum(max(0, values.get(ticker, 0) - _portion(total, band["hard_cap"]))
                          for ticker, band in bands.items()
                          if band["target"] > 0 or ticker in stage["retiring_tickers"])
        restore_gap = sum(max(0, _portion(total, bands[ticker]["hard_floor"]) - values.get(ticker, 0))
                          for ticker in eligible)
        target_gap = sum(max(0, _portion(total, bands[ticker]["target"]) - values.get(ticker, 0))
                         for ticker in eligible)
        cash = variable[_CASH]
        cash_gap = max(0, _portion(total, cash.get("soft_min", cash["target"])) - values[_CASH])
        qld_excess = max(0, values.get("QLD", 0) - _portion(total, variable["QLD"]["hard_cap"]))
        results.append({
            "route": route, "total_usd": total / 100,
            "core_cap_excess_usd": sell_excess / 100,
            "core_floor_gap_usd": restore_gap / 100,
            "core_target_gap_usd": target_gap / 100,
            "cash_gap_usd": cash_gap / 100, "qld_cap_excess_usd": qld_excess / 100,
            "retiring_value_usd": sum(values.get(t, 0) for t in stage["retiring_tickers"]) / 100,
        })
    return results
