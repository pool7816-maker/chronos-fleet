"""Controlled USD research schedule replay. Fractional adjusted-price units, never orders."""
from __future__ import annotations

from datetime import datetime, timezone
import math
import re

from research_observations import ResearchError, keys, text_field, number, day, instant, choice, digest

CONTRACT = "chronos.research_experiment.v1"
ROLES = {"CONTROL": "연구 기준", "OPPORTUNITY": "기회 후보", "STATIC": "정적 배분",
         "BAND": "밴드 후보", "BENCHMARK": "벤치마크"}


def validate_experiment(spec, *, now=None):
    now = now or datetime.now(timezone.utc)
    keys(spec, ("contract", "currency", "price_semantics", "initial_cash", "costs", "prices",
                "flows", "strategies", "oos_start", "price_source"), ("observation_sha256",))
    if spec["contract"] != CONTRACT or spec["currency"] != "USD" or spec["price_semantics"] != "ADJUSTED_CLOSE_RESEARCH":
        raise ResearchError("REPLAY_CONTRACT_INVALID")
    number(spec["initial_cash"], 0.01, 1e12)
    keys(spec["costs"], ("commission_bps", "slippage_bps"))
    number(spec["costs"]["commission_bps"], 0, 100)
    number(spec["costs"]["slippage_bps"], 0, 100)
    keys(spec["price_source"], ("reference", "retrieved_at", "vintage"))
    text_field(spec["price_source"]["reference"], limit=2000)
    text_field(spec["price_source"]["vintage"], limit=300)
    retrieved = instant(spec["price_source"]["retrieved_at"])
    if retrieved > now:
        raise ResearchError("REPLAY_PRICE_RETRIEVED_FUTURE")
    rows = spec["prices"]
    if not isinstance(rows, list) or not 2 <= len(rows) <= 3000:
        raise ResearchError("REPLAY_PRICE_SHAPE")
    sessions, closes, tickers = [], [], None
    for row in rows:
        keys(row, ("date", "close_at", "prices"))
        date_value, closed = day(row["date"]), instant(row["close_at"])
        if closed.date() != date_value or closed > retrieved or (closes and closed <= closes[-1]):
            raise ResearchError("REPLAY_CLOSE_TIME")
        if not isinstance(row["prices"], dict) or not 1 <= len(row["prices"]) <= 16:
            raise ResearchError("REPLAY_TICKERS")
        columns = sorted(row["prices"])
        if tickers is None:
            tickers = columns
        if columns != tickers or any(not re.fullmatch(r"[A-Z][A-Z0-9.=-]{0,15}", t) for t in columns):
            raise ResearchError("REPLAY_PRICE_GRID_INCOMPLETE")
        for price in row["prices"].values():
            number(price, 1e-8, 1e9)
        sessions.append(row["date"])
        closes.append(closed)
    if sessions != sorted(set(sessions)):
        raise ResearchError("REPLAY_SESSION_ORDER")
    flows = spec["flows"]
    if not isinstance(flows, dict) or len(flows) > len(rows):
        raise ResearchError("REPLAY_FLOWS_INVALID")
    for execution_date, amount in flows.items():
        if execution_date not in sessions:
            raise ResearchError("REPLAY_FLOW_SESSION")
        number(amount, 0, 1e12)
    strategies = spec["strategies"]
    if not isinstance(strategies, list) or not 2 <= len(strategies) <= 12:
        raise ResearchError("REPLAY_STRATEGIES_INVALID")
    ids, controls = set(), 0
    for strategy in strategies:
        keys(strategy, ("id", "label", "role", "definition", "frozen_at", "evidence_ref", "schedule"))
        identifier = strategy["id"]
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", identifier) or identifier in ids:
            raise ResearchError("REPLAY_STRATEGY_ID")
        ids.add(identifier)
        choice(strategy["role"], ROLES)
        controls += strategy["role"] == "CONTROL"
        for field in ("label", "definition", "evidence_ref"):
            text_field(strategy[field], limit=4000)
        frozen = instant(strategy["frozen_at"])
        if frozen > now:
            raise ResearchError("REPLAY_METHOD_FUTURE")
        schedule = strategy["schedule"]
        if not isinstance(schedule, list) or len(schedule) > len(rows):
            raise ResearchError("REPLAY_SCHEDULE_INVALID")
        scheduled = []
        for event in schedule:
            keys(event, ("execute_on", "decided_at", "information_cutoff", "weights"))
            execution = event["execute_on"]
            if execution not in sessions:
                raise ResearchError("REPLAY_EXECUTION_SESSION")
            i = sessions.index(execution)
            decided, cutoff = instant(event["decided_at"]), instant(event["information_cutoff"])
            last_known_close = closes[i - 1] if i else closes[0]
            if (cutoff > decided or frozen > decided or decided >= closes[i]
                    or (i and decided > last_known_close)):
                raise ResearchError("REPLAY_LOOKAHEAD")
            weights = event["weights"]
            if not isinstance(weights, dict) or not set(weights) <= set(tickers):
                raise ResearchError("REPLAY_WEIGHTS_TICKERS")
            if sum(number(v, 0, 1) for v in weights.values()) > 1 + 1e-12:
                raise ResearchError("REPLAY_WEIGHTS_SUM")
            scheduled.append(execution)
        if scheduled != sorted(set(scheduled)):
            raise ResearchError("REPLAY_SCHEDULE_ORDER")
    if controls != 1:
        raise ResearchError("REPLAY_CONTROL_REQUIRED")
    oos = spec["oos_start"]
    if oos is not None and (not isinstance(oos, str) or oos not in sessions or sessions.index(oos) == 0):
        raise ResearchError("REPLAY_OOS_SESSION")
    if "observation_sha256" in spec and (not isinstance(spec["observation_sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", spec["observation_sha256"])):
        raise ResearchError("REPLAY_OBSERVATION_HASH")
    return sessions, closes, tickers


def _rebalance(cash, units, prices, weights, rate):
    before = cash + math.fsum(units[t] * prices[t] for t in units)
    low, high = 0.0, before
    # Solve post-cost NAV rather than overbuying and creating negative cash.
    for _ in range(80):
        candidate = (low + high) / 2
        volume = math.fsum(abs(weights.get(t, 0) * candidate - units[t] * prices[t]) for t in units)
        if candidate + rate * volume > before:
            high = candidate
        else:
            low = candidate
    after = (low + high) / 2
    updated = {t: weights.get(t, 0) * after / prices[t] for t in units}
    deltas = {t: (updated[t] - units[t]) * prices[t] for t in units}
    volume = math.fsum(abs(v) for v in deltas.values())
    cost = volume * rate
    remaining = before - math.fsum(updated[t] * prices[t] for t in units) - cost
    tolerance = max(1e-7, before * 1e-10)
    if remaining < -tolerance or abs((remaining + math.fsum(updated[t] * prices[t] for t in units) + cost) - before) > tolerance:
        raise ResearchError("REPLAY_CAPITAL_CONSERVATION")
    return max(0.0, remaining), updated, cost, volume, deltas


def _metrics(rows):
    index, peak, mdd, underwater, longest = 1.0, 1.0, 0.0, 0, 0
    for row in rows:
        index *= 1 + row["return"]
        peak = max(peak, index)
        drawdown = index / peak - 1
        mdd = min(mdd, drawdown)
        underwater = underwater + 1 if drawdown < -1e-12 else 0
        longest = max(longest, underwater)
    return {"twr_pct": (index - 1) * 100, "mdd_pct": mdd * 100,
            "longest_underwater_sessions": longest, "unrecovered_at_end": underwater > 0,
            "cost_usd": math.fsum(row["cost"] for row in rows),
            "traded_notional_usd": math.fsum(row["traded_notional"] for row in rows),
            "turnover_over_mean_nav": math.fsum(row["traded_notional"] for row in rows) /
                                      (math.fsum(row["pre_trade_nav"] for row in rows) / len(rows))}


def run_experiment(spec, *, now=None, observation=None):
    sessions, closes, tickers = validate_experiment(spec, now=now)
    observation_binding = "NOT_ATTACHED"
    if "observation_sha256" in spec:
        if (not isinstance(observation, dict) or observation.get("sha256") != spec["observation_sha256"]
                or digest(observation.get("payload")) != observation["sha256"]):
            raise ResearchError("REPLAY_OBSERVATION_BINDING")
        payload = observation["payload"]
        if payload.get("contract") != "chronos.opportunity_observation.v1":
            raise ResearchError("REPLAY_OBSERVATION_CONTRACT")
        choice(payload["timing"], ("CONTEMPORANEOUS", "HINDSIGHT"))
        observed = instant(payload["cutoff"])
        recorded = instant(payload["recorded_at"])
        if observed > recorded:
            raise ResearchError("REPLAY_OBSERVATION_TIME")
        if payload["timing"] == "CONTEMPORANEOUS":
            for strategy in spec["strategies"]:
                if strategy["role"] == "OPPORTUNITY":
                    for event in strategy["schedule"]:
                        if max(observed, recorded) > instant(event["information_cutoff"]):
                            raise ResearchError("REPLAY_OBSERVATION_LOOKAHEAD")
            observation_binding = "DECLARED_CONTEMPORANEOUS_NOT_AUTHENTICATED"
        else:
            observation_binding = "HINDSIGHT_ONLY_NOT_PROSPECTIVE_SIGNAL"
    elif observation is not None:
        raise ResearchError("REPLAY_UNDECLARED_OBSERVATION")
    rate = (spec["costs"]["commission_bps"] + spec["costs"]["slippage_bps"]) / 10_000
    results = {}
    for strategy in spec["strategies"]:
        cash, units, previous = float(spec["initial_cash"]), dict.fromkeys(tickers, 0.0), float(spec["initial_cash"])
        schedule = {event["execute_on"]: event for event in strategy["schedule"]}
        history, trades = [], []
        for price_row in spec["prices"]:
            session, prices = price_row["date"], price_row["prices"]
            flow = spec["flows"].get(session, 0)
            cash += flow
            opening = previous + flow  # identical start-of-session contribution timing
            before = cash + math.fsum(units[t] * prices[t] for t in tickers)
            cost = volume = 0.0
            if session in schedule:
                event = schedule[session]
                cash, units, cost, volume, deltas = _rebalance(cash, units, prices, event["weights"], rate)
                trades.extend({"execute_on": session, "ticker": t, "notional_usd": delta,
                               "units": delta / prices[t], "decided_at": event["decided_at"]}
                              for t, delta in deltas.items() if abs(delta) > 1e-8)
            nav = cash + math.fsum(units[t] * prices[t] for t in tickers)
            if not math.isfinite(nav) or nav <= 0 or cash < 0:
                raise ResearchError("REPLAY_NAV_INVALID")
            history.append({"date": session, "nav": nav, "cash": cash, "units": dict(units),
                            "external_flow": flow, "pre_trade_nav": before, "cost": cost,
                            "traded_notional": volume, "return": nav / opening - 1})
            previous = nav
        oos_rows = [row for row in history if spec["oos_start"] and row["date"] >= spec["oos_start"]]
        frozen_before_oos = bool(oos_rows) and instant(strategy["frozen_at"]) <= closes[sessions.index(spec["oos_start"]) - 1]
        results[strategy["id"]] = {
            "label": strategy["label"], "role": strategy["role"], "history": history, "trades": trades,
            "metrics": _metrics(history), "oos_metrics": _metrics(oos_rows) if oos_rows else None,
            "oos_qualification": "DECLARED_UNVERIFIED" if frozen_before_oos else "NOT_QUALIFIED",
            "method_sha256": digest(strategy),
            "terminal_nav_usd": previous,
            "profit_after_modeled_cost_usd": previous - spec["initial_cash"] - sum(spec["flows"].values())}
    control_id = next(s["id"] for s in spec["strategies"] if s["role"] == "CONTROL")
    control = results[control_id]["metrics"]
    comparisons = {}
    for identifier, result in results.items():
        if identifier == control_id:
            continue
        metrics = result["metrics"]
        comparisons[identifier] = {
            "twr_difference_pp": metrics["twr_pct"] - control["twr_pct"],
            "mdd_reduction_pp": metrics["mdd_pct"] - control["mdd_pct"],
            "terminal_return_shortfall_pp": max(0, control["twr_pct"] - metrics["twr_pct"]),
            "positive_control_return_shortfall_pp": max(0, max(0, control["twr_pct"]) - max(0, metrics["twr_pct"])),
            "cost_difference_usd": metrics["cost_usd"] - control["cost_usd"],
            "false_defense_classification": "UNSET",
            "reentry_delay": "NOT_MEASURED_NO_EPISODE_CONTRACT",
            "causal_attribution": "NOT_ESTABLISHED"}
    payload = {"contract": "chronos.research_result.v1", "input_sha256": digest(spec),
               "control_id": control_id, "results": results, "comparisons": comparisons,
               "observation_sha256": spec.get("observation_sha256"), "observation_binding": observation_binding,
               "authority": "OFFLINE_RESEARCH_ONLY", "production_comparator_certified": False,
               "orders_enabled": False, "acceptance_criteria": "UNSET",
               "limitations": ["DECLARED_SCHEDULES_NOT_CERTIFIED_FULL_V2_REPLAY",
                               "TIMESTAMPS_AND_VINTAGES_USER_SUPPLIED_NOT_AUTHENTICATED",
                               "REVISED_ADJUSTED_PRICES_NOT_POINT_IN_TIME_CERTIFIED",
                               "FRACTIONAL_SYNTHETIC_UNITS_NOT_BROKER_SHARES",
                               "USD_ONLY_NO_FX_TAX_SETTLEMENT_OR_MARKET_IMPACT",
                               "ADJUSTED_RETURN_SERIES_NO_SEPARATE_DIVIDEND_CREDIT",
                               "NO_INDEPENDENT_EPISODES_OR_AUTOMATIC_PROMOTION"]}
    return {"payload": payload, "sha256": digest(payload)}
