"""Declared point-in-time source replay; runtime kernels and methodology audit.

File-only research. No source authentication, production migration, orders or
complete tactical reconstruction. Unknown initial latch states are not invented.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import math

from config import LAYER0_THRESHOLDS as L0, LAYER1_THRESHOLDS as L1, MDD_LEVELS, QQQ_CONSEC_REQUIRED
from research_observations import ResearchError, choice, day, digest, encode, instant, keys, number, text_field
from analyzers.execution_lineage import XNYS_TIMEZONE, _is_xnys_session, latest_completed_xnys_session
from analyzers.annex_state import evaluate_predicate, reduce_latches, SIGNALS as LATCHES, rules_sha256
from analyzers.regime_source_kernels import judge_icsa, judge_nfci, judge_indeed, judge_vix_term
from analyzers.regime import _judge_annex_d_4tier, _judge_layer1_confirmation
from v2_replay import DATA_KINDS, MAX_BYTES, engine_identity as path_engine_identity, replay as replay_path

CONTRACT = "chronos.v2_signal_sources.v1"
RESULT_CONTRACT = "chronos.v2_signal_history.v1"
INITIALIZATION = "UNKNOWN_UNTIL_THRESHOLD_EVIDENCE"
AVAILABILITY = "RELEASED_AND_RETRIEVED_BY_CUTOFF"
SERIES = {
    "QQQ_PRICE": ("DAILY", "USD_UNADJUSTED_CLOSE"),
    "VIX": ("DAILY", "INDEX"), "VIX3M": ("DAILY", "INDEX"), "MOVE": ("DAILY", "INDEX"),
    "HY_SPREAD": ("DAILY", "PERCENT"),
    "SAHM_RULE": ("MONTHLY", "PERCENT_POINT"),
    "ICSA": ("WEEKLY", "PERSONS_SA"),
    "NFCI_LEVERAGE": ("WEEKLY", "INDEX"), "INDEED_POSTINGS": ("WEEKLY", "INDEX"),
}
DERIVED = ("layer0_active", "layer1_score", "qqq_mdd", "sma20_confirmed", "sma60_confirmed", "data_ready")


def engine_identity():
    """Bind loaded threshold dictionaries as well as normalized engine sources."""
    return {**path_engine_identity(), "annex_rules_sha256": rules_sha256(),
            "signal_thresholds_sha256": digest({"layer0": L0, "layer1": L1,
                                              "qqq_consec_required": QQQ_CONSEC_REQUIRED})}


def _session(at):
    return day(latest_completed_xnys_session(at)["latest_completed_session_date"])


def _validate(spec):
    keys(spec, ("contract", "engine_identity", "data_kind", "availability_model",
                "state_initialization", "max_observation_age_days", "records", "decision_at"))
    if (spec["contract"] != CONTRACT or spec["availability_model"] != AVAILABILITY
            or spec["state_initialization"] != INITIALIZATION):
        raise ResearchError("V2_SIGNAL_CONTRACT")
    choice(spec["data_kind"], DATA_KINDS)
    if spec["engine_identity"] != engine_identity():
        raise ResearchError("V2_SIGNAL_ENGINE_CHANGED")
    if len(encode(spec)) > MAX_BYTES:
        raise ResearchError("V2_SIGNAL_SIZE")
    limits = spec["max_observation_age_days"]
    keys(limits, ("ICSA", "NFCI_LEVERAGE", "INDEED_POSTINGS", "SAHM_RULE"))
    for value in limits.values():
        if type(value) is not int or not 0 <= value <= 365:
            raise ResearchError("V2_SIGNAL_AGE_LIMIT")
    decisions = spec["decision_at"]
    if not isinstance(decisions, list) or not 1 <= len(decisions) <= 500:
        raise ResearchError("V2_SIGNAL_DECISIONS")
    parsed = [instant(value) for value in decisions]
    now = datetime.now(timezone.utc)
    if any(at > now for at in parsed) or any(a >= b for a, b in zip(parsed, parsed[1:])):
        raise ResearchError("V2_SIGNAL_DECISION_ORDER")
    records = spec["records"]
    if not isinstance(records, list) or len(records) > 10000:
        raise ResearchError("V2_SIGNAL_RECORDS")
    unique, availability_ties, periods = set(), set(), {}
    for record in records:
        keys(record, ("series", "unit", "observation_date", "value", "observed_at",
                      "released_at", "retrieved_at", "vintage", "source_ref"))
        name = choice(record["series"], SERIES)
        frequency, unit = SERIES[name]
        if record["unit"] != unit:
            raise ResearchError("V2_SIGNAL_UNIT")
        date = day(record["observation_date"])
        observed, released, retrieved = [instant(record[k]) for k in
                                         ("observed_at", "released_at", "retrieved_at")]
        if not observed <= released <= retrieved <= now:
            raise ResearchError("V2_SIGNAL_LINEAGE_ORDER")
        local_date = observed.astimezone(XNYS_TIMEZONE).date() if frequency == "DAILY" else observed.date()
        if local_date != date:
            raise ResearchError("V2_SIGNAL_OBSERVATION_DATE")
        if frequency == "DAILY" and (not _is_xnys_session(date) or _session(record["observed_at"]) != date):
            raise ResearchError("V2_SIGNAL_INCOMPLETE_SESSION")
        value = number(record["value"], -1e12, 1e12)
        if name in ("QQQ_PRICE", "VIX", "VIX3M", "MOVE", "ICSA", "INDEED_POSTINGS") and value <= 0:
            raise ResearchError("V2_SIGNAL_POSITIVE_VALUE")
        if name == "HY_SPREAD" and value < 0:
            raise ResearchError("V2_SIGNAL_NEGATIVE_VALUE")
        text_field(record["vintage"], limit=300)
        text_field(record["source_ref"], limit=2000)
        identity = (name, date, record["vintage"])
        tie = (name, date, released, retrieved)
        if identity in unique or tie in availability_ties:
            raise ResearchError("V2_SIGNAL_DUPLICATE_OR_AMBIGUOUS_VINTAGE")
        unique.add(identity)
        availability_ties.add(tie)
        if frequency != "DAILY":
            period = tuple(date.isocalendar()[:2]) if frequency == "WEEKLY" else (date.year, date.month)
            previous = periods.setdefault((name, period), date)
            if previous != date:
                raise ResearchError("V2_SIGNAL_MULTIPLE_PERIOD_OBSERVATIONS")
    return parsed


def _continuous(history, frequency):
    if not history:
        return False
    dates = [day(r["observation_date"]) for r in history]
    for a, b in zip(dates, dates[1:]):
        if frequency == "WEEKLY":
            if b - a != timedelta(days=7):
                return False
        else:
            following = a + timedelta(days=1)
            while not _is_xnys_session(following):
                following += timedelta(days=1)
            if b != following:
                return False
    return True


def _streak(history, predicate, frequency="DAILY"):
    """Count distinct consecutive observations; a missing period breaks the run."""
    count, following = 0, None
    for record in reversed(history):
        at = day(record["observation_date"])
        if following is not None:
            expected = at + timedelta(days=7 if frequency == "WEEKLY" else 1)
            if frequency == "DAILY":
                while not _is_xnys_session(expected):
                    expected += timedelta(days=1)
            if expected != following:
                break
        if not predicate(record["value"]):
            break
        count += 1
        following = at
    return count


def _snapshot(selected, at, limits):
    history = {name: sorted((r for (s, _), r in selected.items() if s == name),
                            key=lambda r: r["observation_date"]) for name in SERIES}
    completed = _session(at)
    issues = []
    for name, hist in history.items():
        latest = day(hist[-1]["observation_date"]) if hist else None
        if latest is None:
            issues.append(name + ":MISSING")
        elif SERIES[name][0] == "DAILY":
            if latest != completed:
                issues.append(name + ":NOT_LAST_COMPLETED_SESSION")
        elif (completed - latest).days > limits[name]:
            issues.append(name + ":DECLARED_AGE_LIMIT_EXCEEDED")
    weekly = {}
    for name, n in (("ICSA", 52), ("INDEED_POSTINGS", 53), ("NFCI_LEVERAGE", 3)):
        hist = history[name][-n:]
        weekly[name] = len(hist) >= n and _continuous(hist, "WEEKLY")
        if not weekly[name]:
            issues.append(name + ":WEEKLY_COVERAGE")
    qqq = history["QQQ_PRICE"]
    start = completed - timedelta(days=365)
    first = start
    while not _is_xnys_session(first):
        first += timedelta(days=1)
    window = [r for r in qqq if day(r["observation_date"]) >= start]
    qqq_ready = bool(window and day(window[0]["observation_date"]) == first
                     and day(window[-1]["observation_date"]) == completed
                     and _continuous(window, "DAILY"))
    if not qqq_ready:
        issues.append("QQQ_PRICE:365_DAY_COVERAGE")
    prices = [r["value"] for r in window]
    mdd = round((prices[-1] - max(prices)) / max(prices), 4) if qqq_ready else None
    sma = {}
    for period in (20, 60, 120):
        flags = []
        # Only a complete session grid can certify consecutive days.
        for i in range(max(period - 1, len(prices) - 10), len(prices)):
            average = math.fsum(prices[i-period+1:i+1]) / period
            flags.append({"value": prices[i], "above": prices[i] > average,
                          "above_collector": prices[i] > round(average, 2),
                          "below_methodology": prices[i] < average})
        def tail(field):
            count = 0
            for flag in reversed(flags):
                if not flag[field]:
                    break
                count += 1
            return count
        sma[period] = {"above": flags[-1]["above_collector" if period == 120 else "above"] if flags else None,
                       "above_days": tail("above") if qqq_ready else None,
                       "below_days": tail("below_methodology") if qqq_ready else None}
    def pairs(name, n):
        return [(r["observation_date"], r["value"]) for r in history[name][-n:]]
    layers = {"icsa": judge_icsa(pairs("ICSA", 60)),
              "nfci_leverage": judge_nfci(pairs("NFCI_LEVERAGE", 12)),
              "indeed": judge_indeed(pairs("INDEED_POSTINGS", 60))}
    vix_map = {r["observation_date"]: r["value"] for r in history["VIX"]}
    ratios = [{"observation_date": r["observation_date"],
               "value": r["value"] / vix_map[r["observation_date"]]}
              for r in history["VIX3M"] if r["observation_date"] in vix_map]
    term_ready = bool(ratios and day(ratios[-1]["observation_date"]) == completed
                      and len(ratios[-5:]) == 5 and _continuous(ratios[-5:], "DAILY"))
    if not term_ready:
        issues.append("VIX_TERM:SESSION_COVERAGE")
    layers["vix_term"] = judge_vix_term([(r["observation_date"], r["value"]) for r in ratios[-20:]])
    current = {name: hist[-1]["value"] if hist else None for name, hist in history.items()}
    # Collector's existing <= rounded SMA classification is deliberately preserved here.
    status = None if sma[120]["above"] is None else "유지" if sma[120]["above"] else "붕괴"
    layer1 = _judge_layer1_confirmation(current["SAHM_RULE"], current["HY_SPREAD"], current["MOVE"], status)
    predicates = {}
    h = history["ICSA"][-52:]
    if weekly["ICSA"]:
        ma4 = sum(r["value"] for r in h[-4:]) / 4
        low = min(r["value"] for r in h)
        predicates["icsa"] = evaluate_predicate("icsa", {"ma4": ma4, "w52_low": low})
    h = history["NFCI_LEVERAGE"]
    if h:
        t = L0["nfci_leverage"]
        predicates["nfci_leverage"] = evaluate_predicate("nfci_leverage", {
            "trigger_count": _streak(h, lambda v: v > t["trigger"], "WEEKLY"),
            "release_count": _streak(h, lambda v: v < t["release"], "WEEKLY")})
    if ratios:
        t = L0["vix_term"]
        predicates["vix_term"] = evaluate_predicate("vix_term", {
            "trigger_count": _streak(ratios, lambda v: v < t["trigger"]),
            "release_count": _streak(ratios, lambda v: v > t["release"])})
    if weekly["INDEED_POSTINGS"]:
        h = history["INDEED_POSTINGS"]
        yoy = (h[-1]["value"] - h[-53]["value"]) / h[-53]["value"]
        predicates["indeed"] = evaluate_predicate("indeed", {"yoy": yoy})
    for latch, name in (("sahm", "SAHM_RULE"), ("hy", "HY_SPREAD"), ("move", "MOVE")):
        if current[name] is not None:
            predicates[latch] = evaluate_predicate(latch, {"value": current[name]})
    if qqq_ready:
        predicates["qqq_sma120"] = evaluate_predicate("qqq_sma120", {
            "trigger_count": sma[120]["below_days"], "release_count": sma[120]["above_days"]})
    return {"history": history, "issues": sorted(set(issues)), "layer0": layers, "layer1": layer1,
            "qqq_mdd": mdd, "sma": sma, "predicates": predicates, "current": current}


def _reduce(states, predicates):
    return reduce_latches(states, predicates)


def _tier(active, score, mdd, ready):
    return (_judge_annex_d_4tier(int(active), int(score >= L1["active_threshold"]), score,
                               mdd <= MDD_LEVELS["level2"])["tier"] if ready else "BLOCKED_DATA")


def replay(spec):
    return _run(spec)["result"]


def _run(spec, *, carry=None):
    """Bounded private step; the public v1 contract/500 limit remain unchanged."""
    cutoffs = _validate(spec)
    events = defaultdict(list)
    for record in spec["records"]:
        events[instant(record["retrieved_at"])].append(record)
    groups = sorted(events.items())
    selected, states, cursor, rows, previous_hash = {}, dict.fromkeys(LATCHES, "UNKNOWN"), 0, [], None
    source_spec_sha256 = digest({key: value for key, value in spec.items() if key != "decision_at"})
    count = 0
    if carry is not None:
        keys(carry, ("source_spec_sha256", "count", "states", "cursor", "previous_sha256", "last_decision_at"))
        from analyzers.annex_state import _hash
        _hash(carry["previous_sha256"])
        if (carry["source_spec_sha256"] != source_spec_sha256 or type(carry["count"]) is not int or carry["count"] < 1
                or type(carry["cursor"]) is not int or not 0 <= carry["cursor"] <= len(groups)):
            raise ResearchError("V2_SIGNAL_CARRY_BINDING")
        last = instant(carry["last_decision_at"])
        if cutoffs[0] <= last or carry["cursor"] != sum(available <= last for available, _ in groups):
            raise ResearchError("V2_SIGNAL_CARRY_TIMELINE")
        states = _reduce(carry["states"], {})
        cursor, previous_hash, count = carry["cursor"], carry["previous_sha256"], carry["count"]
        if cursor == 0 and any(value != "UNKNOWN" for value in states.values()):
            raise ResearchError("V2_SIGNAL_CARRY_UNINITIALIZED")
        # Reconstruct selected vintages from the same sealed input. Only the
        # declared latch state crosses a chunk; no source rows are duplicated.
        for _, records in groups[:cursor]:
            for record in records:
                key = (record["series"], record["observation_date"])
                previous = selected.get(key)
                rank = lambda value: (instant(value["released_at"]), instant(value["retrieved_at"]))
                if previous is None or rank(record) > rank(previous):
                    selected[key] = record
    identity = deepcopy(spec["engine_identity"])
    for cutoff_text, cutoff in zip(spec["decision_at"], cutoffs):
        transitions = []
        while cursor < len(groups) and groups[cursor][0] <= cutoff:
            available, records = groups[cursor]
            changed = False
            for record in records:
                key = (record["series"], record["observation_date"])
                previous = selected.get(key)
                rank = lambda r: (instant(r["released_at"]), instant(r["retrieved_at"]))
                if previous is None or rank(record) > rank(previous):
                    selected[key] = record
                    changed = True
            if changed:
                snap = _snapshot(selected, available.isoformat(), spec["max_observation_age_days"])
                updated = _reduce(states, snap["predicates"])
                for name in LATCHES:
                    if updated[name] != states[name]:
                        transitions.append({"available_at": available.isoformat(), "signal": name,
                                            "before": states[name], "after": updated[name]})
                states = updated
            cursor += 1
        snap = _snapshot(selected, cutoff_text, spec["max_observation_age_days"])
        ready = not snap["issues"]
        score0 = sum(v["triggered"] for v in snap["layer0"].values())
        score1 = snap["layer1"]["score"]
        runtime = {"layer0_active": score0 >= L0["active_threshold"], "layer1_score": score1,
                   "qqq_mdd": snap["qqq_mdd"],
                   "sma20_confirmed": bool(ready and snap["sma"][20]["above_days"] >= QQQ_CONSEC_REQUIRED),
                   "sma60_confirmed": bool(ready and snap["sma"][60]["above"]
                                           and snap["current"]["VIX"] < 30), "data_ready": ready}
        runtime["market_state"] = _tier(runtime["layer0_active"], score1, snap["qqq_mdd"], ready)
        known = all(value != "UNKNOWN" for value in states.values())
        method0 = sum(states[k] == "ACTIVE" for k in LATCHES[:4]) >= L0["active_threshold"]
        method1 = sum(states[k] == "ACTIVE" for k in LATCHES[4:])
        method = {"states": dict(states), "fully_initialized": known,
                  "layer0_active": method0 if known else None, "layer1_score": method1 if known else None,
                  "market_state": _tier(method0, method1, snap["qqq_mdd"], ready and known)}
        differing = []
        for name, value in snap["layer0"].items():
            if states[name] != "UNKNOWN" and bool(value["triggered"]) != (states[name] == "ACTIVE"):
                differing.append(name)
        for name, field in (("sahm", "sahm"), ("hy", "hy"), ("move", "move"), ("qqq_sma120", "qqq_sma120")):
            if states[name] != "UNKNOWN" and bool(snap["layer1"][field]["triggered"]) != (states[name] == "ACTIVE"):
                differing.append(name)
        references = {name: {"selected_history_sha256": digest(hist), "observations": len(hist),
                            "first_observation_date": hist[0]["observation_date"] if hist else None,
                            "latest": {"observation_date": hist[-1]["observation_date"],
                                       "vintage": hist[-1]["vintage"],
                                       "record_sha256": digest(hist[-1])} if hist else None}
                      for name, hist in snap["history"].items()}
        body = {"decision_at": cutoff_text, "previous_sha256": previous_hash,
                "runtime_core": runtime, "methodology_reference": method, "signal_differences": differing,
                "coverage_issues": snap["issues"], "layer0": snap["layer0"], "layer1": snap["layer1"],
                "sma": {str(k): v for k, v in snap["sma"].items()}, "selected_sources": references,
                "transitions_since_previous_decision": transitions}
        row = {"payload": body, "sha256": digest(body)}
        rows.append(row)
        previous_hash = row["sha256"]
    if identity != engine_identity():
        raise ResearchError("V2_SIGNAL_ENGINE_CHANGED_DURING_REPLAY")
    result = {"contract": RESULT_CONTRACT, "scope": "DECLARED_SOURCES_RUNTIME_CORE_AND_METHODOLOGY_AUDIT",
              "input_sha256": digest(spec), "engine_identity": identity, "data_kind": spec["data_kind"],
              "availability_model": AVAILABILITY, "state_initialization": INITIALIZATION,
              "age_limits_scope": "USER_DECLARED_RESEARCH_COVERAGE",
              "full_v2_control_certified": False, "production_hysteresis_alignment_certified": False,
              "source_authenticity_certified": False, "operational_data_quality_certified": False,
              "runtime_source_alignment_certified": False, "corporate_actions_supported": False,
              "execution_authority": False, "rows": rows}
    if len(encode(result)) > MAX_BYTES:
        raise ResearchError("V2_SIGNAL_RESULT_SIZE")
    return {"result": {"payload": result, "sha256": digest(result)},
            "carry": {"source_spec_sha256": source_spec_sha256, "count": count + len(rows),
                      "states": dict(states), "cursor": cursor, "previous_sha256": previous_hash,
                      "last_decision_at": spec["decision_at"][-1]}}


def verify_result(spec, result):
    if (not isinstance(result, dict) or set(result) != {"payload", "sha256"}
            or digest(result["payload"]) != result["sha256"] or replay(spec) != result):
        raise ResearchError("V2_SIGNAL_RESULT_MISMATCH")
    return True


def replay_with_path(spec, path_spec):
    """Replace six core features; explicitly supplied tactical inputs remain visible."""
    result = replay(spec)
    if spec["data_kind"] != path_spec.get("data_kind"):
        raise ResearchError("V2_SIGNAL_PATH_DATA_KIND")
    path = deepcopy(path_spec)
    frames = path.get("frames")
    if not isinstance(frames, list) or [f.get("decision_at") for f in frames] != spec["decision_at"]:
        raise ResearchError("V2_SIGNAL_PATH_CUTOFFS")
    for frame, row in zip(frames, result["payload"]["rows"]):
        body = row["payload"]
        provided_gate = frame["signals"]["data_ready"]
        if type(provided_gate) is not bool:
            raise ResearchError("V2_SIGNAL_PATH_DATA_GATE_BOOLEAN")
        for name in DERIVED:
            frame["signals"][name] = body["runtime_core"][name]
        # Core source coverage cannot lift a broader supplied data/tactical block.
        frame["signals"]["data_ready"] = provided_gate and body["runtime_core"]["data_ready"]
        cutoff = instant(frame["decision_at"])
        used = [r for r in spec["records"] if instant(r["retrieved_at"]) <= cutoff]
        if not used:
            raise ResearchError("V2_SIGNAL_PATH_SOURCES_MISSING")
        if used:
            frame["signal_source"] = {"observed_at": min(used, key=lambda r: instant(r["observed_at"]))["observed_at"],
                "released_at": max(used, key=lambda r: instant(r["released_at"]))["released_at"],
                "retrieved_at": max(used, key=lambda r: instant(r["retrieved_at"]))["retrieved_at"],
                "vintage": row["sha256"], "source_ref": "computed-source-trace:" + row["sha256"]}
    path_result = replay_path(path)
    combined = {"signal_result": result, "derived_path_spec": path, "path_result": path_result,
                "derived_features": list(DERIVED), "tactical_features": "PROVIDED_FROZEN_INPUTS",
                "data_gate_scope": "SOURCE_COVERAGE_AND_PROVIDED_DATA_READY",
                "full_v2_control_certified": False, "execution_authority": False}
    if len(encode(combined)) > MAX_BYTES:
        raise ResearchError("V2_SIGNAL_PATH_RESULT_SIZE")
    return combined

