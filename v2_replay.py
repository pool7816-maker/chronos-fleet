"""Offline v2 path foundation: supplied frozen features, research ledger, no IO.

This is not a historical signal reconstruction, full-v2 control, or tax/account
performance certification. All fills belong only to the in-memory research book.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import math
import re

from config import ADAPTIVE_GROWTH_POLICY, ADAPTIVE_RUNTIME_POLICY, MDD_LEVELS
from research_observations import ResearchError, choice, digest, encode, instant, keys, number, text_field
from analyzers.adaptive_engine import effective_bands, plan_contribution_shadow
from analyzers.deep_buy_ammo import build_ammo_snapshot, verify_ammo_snapshot
from analyzers.execution_lineage import (
    XNYS_TIMEZONE, latest_completed_xnys_session, trading_sessions_after,
    validate_execution_plan_identity,
)
from analyzers.execution_planner import (
    _commission, _max_whole_shares, _deep_buy_cap_quantity, plan_deep_buy_scenario,
)
from analyzers.regime import _judge_annex_d_4tier
from strategy_registry import destination_asset_tickers

CONTRACT = "chronos.v2_path_foundation.v1"
RESULT_CONTRACT = "chronos.v2_path_result.v1"
DATA_KINDS = {"SYNTHETIC": "합성 검사", "PROVIDED_FROZEN_INPUTS": "제공 동결 입력"}
EXECUTION_MODEL = "NEXT_SESSION_LIMIT_CASH_ONLY"
PRICE_SEMANTICS = "UNADJUSTED_USD_NO_CORPORATE_ACTIONS"
MAX_BYTES = 4_000_000
SIGNALS = ("layer0_active", "layer1_score", "qqq_mdd", "sma20_confirmed",
           "sma60_confirmed", "economic_quadrant", "qld_cap_pct", "risk_buys_blocked",
           "blocked_buy_tickers", "contribution_park_fraction", "data_ready")


def engine_identity():
    """Freeze policy and normalized source, without claiming loaded-code alignment."""
    root = Path(__file__).resolve().parent
    paths = set(root.glob("*.py"))
    for directory in ("analyzers", "advisor"):
        paths.update((root / directory).rglob("*.py"))
    paths.update(root / name for name in (
        "docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md",
        "docs/METHODOLOGY_DIGEST.md", "docs/THRESHOLDS.md"))
    hashes = {p.relative_to(root).as_posix(): hashlib.sha256(
        p.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in sorted(paths)}
    return {"policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
            "policy_revision": ADAPTIVE_GROWTH_POLICY["policy_revision"],
            "policy_sha256": digest(ADAPTIVE_GROWTH_POLICY),
            "runtime_sha256": digest(ADAPTIVE_RUNTIME_POLICY),
            "mdd_levels_sha256": digest(MDD_LEVELS), "source_sha256": digest(hashes)}


def _bool(value):
    if type(value) is not bool:
        raise ResearchError("V2_PATH_BOOLEAN_REQUIRED")
    return value


def _integer(value, low=0, high=10**9):
    if type(value) is not int or not low <= value <= high:
        raise ResearchError("V2_PATH_INTEGER_REQUIRED")
    return value


def _lineage(source, cutoff):
    keys(source, ("observed_at", "released_at", "retrieved_at", "vintage", "source_ref"))
    observed, released, retrieved = (instant(source[k]) for k in
                                     ("observed_at", "released_at", "retrieved_at"))
    if not observed <= released <= retrieved <= cutoff:
        raise ResearchError("V2_PATH_SOURCE_LOOKAHEAD")
    text_field(source["vintage"], limit=300)
    text_field(source["source_ref"], limit=2000)
    return observed


def validate_spec(spec):
    """Check declared chronology; supplied provenance is not source authentication."""
    keys(spec, ("contract", "engine_identity", "data_kind", "execution_model", "price_semantics",
                "initial", "costs", "frames"))
    if (spec["contract"] != CONTRACT or spec["execution_model"] != EXECUTION_MODEL
            or spec["price_semantics"] != PRICE_SEMANTICS):
        raise ResearchError("V2_PATH_CONTRACT")
    choice(spec["data_kind"], DATA_KINDS)
    if spec["engine_identity"] != engine_identity():
        raise ResearchError("V2_PATH_ENGINE_CHANGED")
    if len(encode(spec)) > MAX_BYTES:
        raise ResearchError("V2_PATH_SIZE")
    keys(spec["initial"], ("cash_usd", "positions"))
    number(spec["initial"]["cash_usd"], 0, 1e12)
    # SGOV is the explicitly supported cash vehicle, not a growth-role slot.
    allowed = set(destination_asset_tickers()) | {"SGOV"}
    positions = spec["initial"]["positions"]
    if not isinstance(positions, dict) or not set(positions) <= allowed:
        raise ResearchError("V2_PATH_POSITIONS")
    for quantity in positions.values():
        _integer(quantity)
    keys(spec["costs"], ("commission_bps", "minimum_commission_usd"))
    number(spec["costs"]["commission_bps"], 0, 500)
    number(spec["costs"]["minimum_commission_usd"], 0, 100)
    frames = spec["frames"]
    if not isinstance(frames, list) or not 1 <= len(frames) <= 500:
        raise ResearchError("V2_PATH_FRAMES")
    previous_execution, grid = None, None
    now = datetime.now(timezone.utc)
    cycles = set()
    for frame in frames:
        keys(frame, ("decision_at", "execution_at", "decision_prices", "execution_prices",
                     "signals", "signal_source", "contribution_usd", "ammo_approval"))
        decided, execution = instant(frame["decision_at"]), instant(frame["execution_at"])
        if execution > now:
            raise ResearchError("V2_PATH_FUTURE_EXECUTION")
        if execution <= decided or (previous_execution and decided <= previous_execution):
            raise ResearchError("V2_PATH_TIMELINE")
        completed = latest_completed_xnys_session(frame["decision_at"])["latest_completed_session_date"]
        execution_session = latest_completed_xnys_session(frame["execution_at"])["latest_completed_session_date"]
        if (execution_session != execution.astimezone(XNYS_TIMEZONE).date().isoformat()
                or trading_sessions_after(completed, execution_session) != 1):
            raise ResearchError("V2_PATH_NEXT_SESSION_REQUIRED")
        prices, execution_prices = frame["decision_prices"], frame["execution_prices"]
        if (not isinstance(prices, dict) or not isinstance(execution_prices, dict)
                or not prices or not set(prices) <= allowed or "QLD" not in prices
                or "QQQM" not in prices or not set(positions) <= set(prices)):
            raise ResearchError("V2_PATH_PRICE_GRID")
        if grid is None:
            grid = set(prices)
        if grid != set(prices) or grid != set(execution_prices):
            raise ResearchError("V2_PATH_PRICE_GRID")
        for ticker, quote in prices.items():
            keys(quote, ("value", "source"))
            number(quote["value"], 1e-6, 1e8)
            observed = _lineage(quote["source"], decided)
            if observed.astimezone(XNYS_TIMEZONE).date().isoformat() != completed:
                raise ResearchError("V2_PATH_PRICE_NOT_LAST_COMPLETED")
            if latest_completed_xnys_session(observed.isoformat())["latest_completed_session_date"] != completed:
                raise ResearchError("V2_PATH_INCOMPLETE_PRICE_SESSION")
            number(execution_prices[ticker], 1e-6, 1e8)
        signals = frame["signals"]
        keys(signals, SIGNALS)
        for field in ("layer0_active", "sma20_confirmed", "sma60_confirmed",
                      "risk_buys_blocked", "data_ready"):
            _bool(signals[field])
        _integer(signals["layer1_score"], 0, 4)
        if signals["qqq_mdd"] is not None:
            number(signals["qqq_mdd"], -1, 0)
        elif signals["data_ready"]:
            raise ResearchError("V2_PATH_MDD_MISSING")
        if signals["qld_cap_pct"] is not None:
            number(signals["qld_cap_pct"], 0, 100)
        if signals["economic_quadrant"] is not None:
            choice(signals["economic_quadrant"], ("Reflation", "Goldilocks", "Deflation", "Stagflation"))
        blocked = signals["blocked_buy_tickers"]
        if (not isinstance(blocked, list) or any(not isinstance(t, str) for t in blocked)
                or len(blocked) != len(set(blocked))
                or not set(blocked) <= allowed):
            raise ResearchError("V2_PATH_BLOCKED_TICKERS")
        number(signals["contribution_park_fraction"], 0, 1)
        _lineage(frame["signal_source"], decided)
        number(frame["contribution_usd"], 0, 1e10)
        approval = frame["ammo_approval"]
        if approval is not None:
            keys(approval, ("cycle_id",))
            text_field(approval["cycle_id"], limit=100)
            if approval["cycle_id"] in cycles or cycles:
                raise ResearchError("V2_PATH_CYCLE_RESET_UNSUPPORTED")
            cycles.add(approval["cycle_id"])
            if not signals["data_ready"] or signals["qqq_mdd"] is None or signals["qqq_mdd"] > MDD_LEVELS["level1"]:
                raise ResearchError("V2_PATH_CYCLE_WITHOUT_ENGAGEMENT")
        previous_execution = execution
    return grid


def _market_state(signals):
    if not signals["data_ready"]:
        return "BLOCKED_DATA"
    score = signals["layer1_score"]
    return _judge_annex_d_4tier(int(signals["layer0_active"]), int(score >= 2), score,
                               signals["qqq_mdd"] <= MDD_LEVELS["level2"])["tier"]


def _nav(cash, positions, prices):
    return cash + math.fsum(positions[t] * prices[t] for t in positions)


def _valuation(cash, positions, prices):
    mvs = {t: positions[t] * prices[t] for t in positions}
    raw = {t: value for t, value in mvs.items() if t != "SGOV"}
    return mvs, raw, cash + mvs.get("SGOV", 0.0)


def _context(frame, cash, positions, market_state, gear, ammo):
    prices = {t: q["value"] for t, q in frame["decision_prices"].items()}
    mvs, _, _ = _valuation(cash, positions, prices)
    date = latest_completed_xnys_session(frame["decision_at"])["latest_completed_session_date"]
    controls = frame["signals"]
    # This is a research book, never a production strategy authority/DB snapshot.
    return {"prices": prices, "market_values": mvs, "cash_usd": cash,
            "cash_accounting_usd": cash, "total_value_usd": _nav(cash, positions, prices),
            "market_state": market_state, "priority": 4, "actions_usable": True,
            "data_quality": {"level": "ok" if controls["data_ready"] else "blocked"},
            "portfolio_status": {"usable_for_actions": True, "origin": "RESEARCH_LEDGER"},
            "as_of_matrix": {"decision_generated_at": frame["decision_at"],
                             "portfolio_snapshot_date": date,
                             "price_observation_dates": {t: date for t in prices}},
            "strategy_controls": {"block_all_risk_buys": controls["risk_buys_blocked"],
                                  "blocked_buy_tickers": controls["blocked_buy_tickers"]},
            "deep_buy_qld_cap_pct": controls["qld_cap_pct"],
            "crisis_scenario": {"gear_state": gear}, "deep_buy_ammo": ammo or {},
            "qqq_mdd": controls["qqq_mdd"]}


def _fill_order(order, *, cash, positions, frame, costs, market_state, engaged):
    """Fixed decision quantity/limit. No future-price resizing; fills change only book."""
    ticker, quantity, limit = order["ticker"], order["quantity"], order["limit_price_usd"]
    fill = {**order, "status": "FILLED", "fill_price_usd": None, "commission_usd": 0.0}
    price = frame["execution_prices"][ticker]
    if quantity <= 0:
        fill["status"] = "NO_WHOLE_SHARE"
        return cash, positions, fill
    if price > limit + 1e-12:
        fill["status"] = "LIMIT_NOT_FILLED"
        return cash, positions, fill
    notional, fee = quantity * price, _commission(quantity * price, costs)
    if notional + fee > cash + 1e-9:
        fill["status"] = "BLOCKED_CASH"
        return cash, positions, fill
    next_cash, next_positions = cash - notional - fee, dict(positions)
    next_positions[ticker] += quantity
    mvs, raw, equiv = _valuation(next_cash, next_positions, frame["execution_prices"])
    total = _nav(next_cash, next_positions, frame["execution_prices"])
    weights = {t: v / total * 100 for t, v in raw.items()}
    weights["CASH_EQUIV"] = equiv / total * 100
    bands = effective_bands(market_state, economic_quadrant=frame["signals"]["economic_quadrant"],
                            qld_effective_cap_pct=frame["signals"]["qld_cap_pct"],
                            weights_pct=weights, deep_buy_engaged=engaged)
    cap = (bands.get(ticker) or {}).get("hard_cap")
    if order["purpose"] == "DEEP_BUY":
        cap_context = {"total_value_usd": _nav(cash, positions, frame["execution_prices"]),
                       "market_values": {t: positions[t] * frame["execution_prices"][t] for t in positions},
                       "deep_buy_qld_cap_pct": frame["signals"]["qld_cap_pct"]}
        checked = _deep_buy_cap_quantity(cap_context, ticker, quantity, price, costs)
        if checked["quantity"] != quantity:
            fill["status"] = "BLOCKED_POST_FILL_CAP"
            return cash, positions, fill
    if cap is not None and mvs[ticker] / total > cap + 1e-10:
        fill["status"] = "BLOCKED_POST_FILL_CAP"
        return cash, positions, fill
    before = _nav(cash, positions, frame["execution_prices"])
    if next_cash < -1e-9 or abs(before - _nav(next_cash, next_positions, frame["execution_prices"]) - fee) > max(1e-7, before * 1e-10):
        raise ResearchError("V2_PATH_CAPITAL_CONSERVATION")
    fill.update(fill_price_usd=price, commission_usd=fee, notional_usd=notional)
    return max(0.0, next_cash), next_positions, fill


def replay(spec):
    """Complete this foundation's declared path, with hash-linked research-only rows."""
    spec = deepcopy(spec)
    identity = engine_identity()
    grid = validate_spec(spec)
    positions = {t: spec["initial"]["positions"].get(t, 0) for t in sorted(grid)}
    cash = float(spec["initial"]["cash_usd"])
    costs = dict(spec["costs"])
    rows, gear, ammo, completed_tranches = [], "standby", None, []
    previous_hash, total_flow, total_fees = digest(spec), 0.0, 0.0
    for index, frame in enumerate(spec["frames"]):
        signals = frame["signals"]
        market_state = _market_state(signals)
        prices = {t: q["value"] for t, q in frame["decision_prices"].items()}
        before = {"cash_usd": cash, "positions": dict(positions),
                  "nav_usd": _nav(cash, positions, prices), "gear": gear}
        flow = float(frame["contribution_usd"])
        _, raw, equiv = _valuation(cash, positions, prices)
        allocations, orders = None, []
        if (flow > 0 and market_state != "BLOCKED_DATA"
                and ammo is None and frame["ammo_approval"] is None):
            allocations = plan_contribution_shadow(
                market_state=market_state, market_values_usd=raw,
                cash_equiv_value_usd=equiv, contribution_usd=flow,
                momentum_ready=False, economic_quadrant=signals["economic_quadrant"],
                qld_effective_cap_pct=signals["qld_cap_pct"],
                blocked_buy_tickers=signals["blocked_buy_tickers"],
                contribution_park_fraction=(1.0 if signals["risk_buys_blocked"]
                                            else signals["contribution_park_fraction"]))
            # Combine repeated restore-stage allocations before a single commission.
            budgets = {}
            for item in allocations.get("allocations", []):
                if item["ticker"] != "CASH_EQUIV":
                    budgets[item["ticker"]] = budgets.get(item["ticker"], 0.0) + item["amount_usd"]
            remaining_flow = flow
            for ticker, budget in sorted(budgets.items()):
                budget = min(budget, remaining_flow)
                if ticker not in prices:
                    raise ResearchError("V2_PATH_ALLOCATION_PRICE_MISSING")
                quantity = _max_whole_shares(budget, prices[ticker], costs)
                remaining_flow -= quantity * prices[ticker] + (_commission(quantity * prices[ticker], costs) if quantity else 0.0)
                orders.append({"ticker": ticker, "quantity": quantity,
                               "limit_price_usd": prices[ticker], "budget_usd": budget,
                               "purpose": "CONTRIBUTION", "tranche": None})
        cash += flow
        total_flow += flow
        if frame["ammo_approval"] is not None:
            _, _, approval_equiv = _valuation(cash, positions, prices)
            ammo = build_ammo_snapshot(cash_equiv_usd=approval_equiv,
                as_of_date=frame["decision_at"][:10], portfolio_revision=index,
                cycle_id=frame["ammo_approval"]["cycle_id"], approved_at=frame["decision_at"],
                evidence={"origin": "EXPLICIT_RESEARCH_CYCLE_ASSUMPTION",
                          "source_sha256": digest(frame["signal_source"])})
            assert verify_ammo_snapshot(ammo)["valid"]
        context = _context(frame, cash, positions, market_state, gear, ammo)
        deep_plan = None
        if market_state != "BLOCKED_DATA":
            deep_plan = plan_deep_buy_scenario(context,
                sma20_confirmed=signals["sma20_confirmed"], sma60_confirmed=signals["sma60_confirmed"],
                cost_overrides=costs)
            if not validate_execution_plan_identity(deep_plan)["valid"]:
                raise ResearchError("V2_PATH_PLAN_HASH")
            for item in deep_plan.get("orders", []):
                if item["tranche"] in completed_tranches:
                    raise ResearchError("V2_PATH_TRANCHE_REUSE")
                orders.append({"ticker": item["ticker"], "quantity": item["quantity"],
                               "limit_price_usd": prices[item["ticker"]],
                               "budget_usd": deep_plan["tranche_budget_usd"],
                               "purpose": "DEEP_BUY", "tranche": item["tranche"]})
        decision = {"market_state": market_state, "gear": gear, "allocations": allocations,
                    "deep_plan": deep_plan, "orders": orders, "ammo_snapshot": deepcopy(ammo),
                    "source_sha256": digest({"prices": frame["decision_prices"],
                                             "signals": signals, "source": frame["signal_source"]})}
        pre_fill_nav = _nav(cash, positions, frame["execution_prices"])
        fills = []
        # Deep-buy tranches have precedence over ordinary contribution restores.
        ordered = sorted(orders, key=lambda o: o["purpose"] != "DEEP_BUY")
        for order in ordered:
            cash, positions, fill = _fill_order(order, cash=cash, positions=positions,
                frame=frame, costs=costs, market_state=market_state,
                engaged=(ammo is not None))
            fills.append(fill)
            if fill["status"] == "FILLED" and fill["tranche"]:
                completed_tranches.append(fill["tranche"])
                gear = {"SCOUT": "scout_qqq", "MAIN1": "main_qqq", "MAIN2": "main_qld"}[fill["tranche"]]
        fees = math.fsum(f["commission_usd"] for f in fills)
        nav = _nav(cash, positions, frame["execution_prices"])
        if abs(pre_fill_nav - nav - fees) > max(1e-7, pre_fill_nav * 1e-10):
            raise ResearchError("V2_PATH_FRAME_CONSERVATION")
        total_fees += fees
        row = {"index": index, "decision_at": frame["decision_at"], "execution_at": frame["execution_at"],
               "input_sha256": digest(frame), "previous_sha256": previous_hash,
               "decision": decision, "decision_sha256": digest(decision), "before": before,
               "flow_usd": flow, "fills": fills,
               "after": {"cash_usd": cash, "positions": dict(positions), "nav_usd": nav, "gear": gear},
               "conservation": {"pre_fill_nav_usd": pre_fill_nav, "fees_usd": fees,
                                "post_fill_nav_usd": nav, "verified": True}}
        previous_hash = digest(row)
        rows.append({"payload": row, "sha256": previous_hash})
    if engine_identity() != identity:
        raise ResearchError("V2_PATH_ENGINE_CHANGED_DURING_REPLAY")
    result = {"contract": RESULT_CONTRACT, "input_sha256": digest(spec), "engine_identity": identity,
              "data_kind": spec["data_kind"], "scope": "FROZEN_FEATURES_V2_CASH_BUY_PATH_FOUNDATION",
              "execution_model": EXECUTION_MODEL, "price_semantics": PRICE_SEMANTICS,
              "execution_authority": False, "orders_enabled": False,
              "full_v2_control_certified": False, "historical_signal_reconstruction_certified": False,
              "source_authenticity_certified": False, "public_availability_certified": False,
              "account_or_tax_performance_certified": False, "runtime_source_alignment_certified": False,
              "corporate_actions_supported": False, "settlement_lag_supported": False,
              "fx_conversion_supported": False, "momentum_enabled": False,
              "contribution_during_cycle": "CASH_ONLY", "sgov_redemption_supported": False,
              "hard_cap_sales_supported": False, "cycle_reset_supported": False,
              "total_contribution_usd": total_flow, "total_commission_usd": total_fees,
              "initial_ammo_usd": ammo["initial_ammo_usd"] if ammo else None,
              "completed_tranches": completed_tranches, "rows": rows}
    if len(encode(result)) > MAX_BYTES:
        raise ResearchError("V2_PATH_RESULT_SIZE")
    return {"payload": result, "sha256": digest(result)}


def verify_result(spec, result):
    """Recompute, rather than accepting a self-consistent forged hash chain."""
    if not isinstance(result, dict) or set(result) != {"payload", "sha256"}:
        raise ResearchError("V2_PATH_RESULT_SHAPE")
    if digest(result["payload"]) != result["sha256"] or replay(spec) != result:
        raise ResearchError("V2_PATH_RESULT_MISMATCH")
    return True

