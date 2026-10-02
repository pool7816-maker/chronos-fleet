"""Annex D persistence design prototype: pure projection, no production writes.

Quality is a caller declaration. This module validates the lifecycle and rule
arithmetic; it cannot authenticate sources or approve a production state switch.
"""
from __future__ import annotations

from copy import deepcopy
import re

import config
from research_observations import ResearchError, digest, encode, instant, keys, number, choice

RULE_VERSION = "annex_d_persistence_v1"
SNAPSHOT_CONTRACT = "chronos.annex_state_inputs.v1"
CHECKPOINT_CONTRACT = "chronos.annex_state_checkpoint.v1"
SIGNALS = ("icsa", "nfci_leverage", "vix_term", "indeed", "sahm", "hy", "move", "qqq_sma120")
STATES = {"UNKNOWN": "미확정", "ACTIVE": "발동 유지", "INACTIVE": "해제 확인"}
QUALITIES = {"VALID": "확인 가능", "MISSING": "자료 없음", "STALE": "기준 시점 경과",
             "GAP": "연속 관측 부족", "FAILED": "계산·출처 오류"}
MAX_BYTES = 4_000_000


def rules_sha256():
    return digest({"version": RULE_VERSION, "layer0": config.LAYER0_THRESHOLDS,
                   "layer1": config.LAYER1_THRESHOLDS, "mdd_levels": config.MDD_LEVELS})


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ResearchError("ANNEX_HASH_REQUIRED")
    return value


def _count(value):
    if type(value) is not int or not 0 <= value <= 100000:
        raise ResearchError("ANNEX_OBSERVATION_COUNT")
    return value


def _bool(value):
    if type(value) is not bool:
        raise ResearchError("ANNEX_BOOLEAN_REQUIRED")
    return value


def evaluate_predicate(signal, measurements):
    """Canonical threshold arithmetic on already derived, quality-gated measures."""
    choice(signal, SIGNALS)
    l0, l1 = config.LAYER0_THRESHOLDS, config.LAYER1_THRESHOLDS
    if signal == "icsa":
        keys(measurements, ("ma4", "w52_low"))
        average, low = number(measurements["ma4"], 1e-12), number(measurements["w52_low"], 1e-12)
        pct = (average - low) / low
        t = l0["icsa"]
        result = (average >= t["trigger_abs"] and pct >= t["trigger_pct"],
                  average < t["release_abs"] and pct < t["release_pct"])
    elif signal in ("nfci_leverage", "vix_term", "qqq_sma120"):
        keys(measurements, ("trigger_count", "release_count"))
        triggered, released = _count(measurements["trigger_count"]), _count(measurements["release_count"])
        if triggered and released:
            raise ResearchError("ANNEX_CONTRADICTORY_RUNS")
        if signal == "nfci_leverage":
            t = l0[signal]
            required_trigger, required_release = t["trigger_weeks"], t["release_weeks"]
        else:
            t = l0[signal] if signal == "vix_term" else l1[signal]
            required_trigger, required_release = t["trigger_days"], t["release_days"]
        result = (triggered >= required_trigger, released >= required_release)
    elif signal == "indeed":
        keys(measurements, ("yoy",))
        yoy = number(measurements["yoy"], -1)
        result = (yoy <= l0[signal]["trigger_yoy"], yoy > l0[signal]["release_yoy"])
    else:
        keys(measurements, ("value",))
        value = number(measurements["value"])
        result = (value >= l1[signal]["trigger"], value < l1[signal]["release"])
    if all(result):
        raise ResearchError("ANNEX_CONTRADICTORY_THRESHOLDS")
    return result


def reduce_latches(states, predicates):
    """No invocation-based counters: hold between thresholds and across missing input."""
    keys(states, SIGNALS)
    for value in states.values():
        choice(value, STATES)
    keys(predicates, (), SIGNALS)
    result = dict(states)
    for signal, predicate in predicates.items():
        if not isinstance(predicate, tuple) or len(predicate) != 2:
            raise ResearchError("ANNEX_PREDICATE_SHAPE")
        trigger, release = (_bool(value) for value in predicate)
        if trigger and release:
            raise ResearchError("ANNEX_CONTRADICTORY_PREDICATE")
        if trigger:
            result[signal] = "ACTIVE"
        elif release:
            result[signal] = "INACTIVE"
    return result


def _validate_snapshot(snapshot):
    keys(snapshot, ("contract", "rules_sha256", "decision_at", "source_sha256",
                    "quality", "measurements", "price_layer", "source_available_at"))
    if snapshot["contract"] != SNAPSHOT_CONTRACT or snapshot["rules_sha256"] != rules_sha256():
        raise ResearchError("ANNEX_RULES_CHANGED")
    _hash(snapshot["source_sha256"])
    cutoff = instant(snapshot["decision_at"])
    keys(snapshot["quality"], SIGNALS)
    keys(snapshot["price_layer"], ("quality", "qqq_mdd"))
    if snapshot["source_available_at"] is not None:
        if instant(snapshot["source_available_at"]) > cutoff:
            raise ResearchError("ANNEX_SOURCE_LOOKAHEAD")
    elif ("VALID" in snapshot["quality"].values() or snapshot["price_layer"].get("quality") == "VALID"):
        raise ResearchError("ANNEX_SOURCE_AVAILABILITY_MISSING")
    keys(snapshot["quality"], SIGNALS)
    keys(snapshot["measurements"], SIGNALS)
    for signal in SIGNALS:
        quality = choice(snapshot["quality"][signal], QUALITIES)
        if quality == "VALID":
            evaluate_predicate(signal, snapshot["measurements"][signal])
        elif snapshot["measurements"][signal] is not None:
            raise ResearchError("ANNEX_INVALID_QUALITY_WITH_MEASUREMENTS")
    keys(snapshot["price_layer"], ("quality", "qqq_mdd"))
    quality = choice(snapshot["price_layer"]["quality"], QUALITIES)
    if quality == "VALID":
        number(snapshot["price_layer"]["qqq_mdd"], -1, 0)
    elif snapshot["price_layer"]["qqq_mdd"] is not None:
        raise ResearchError("ANNEX_INVALID_PRICE_QUALITY")
    if len(encode(snapshot)) > MAX_BYTES:
        raise ResearchError("ANNEX_SIZE")
    return cutoff


def _validate_checkpoint(checkpoint):
    keys(checkpoint, ("payload", "sha256"))
    body = checkpoint["payload"]
    fields = ("contract", "rules_sha256", "sequence", "decision_at", "source_sha256",
              "input_sha256", "previous_sha256", "latched", "effective", "quality", "price_layer", "source_available_at",
              "layer0_active", "layer1_score", "market_state", "single_confirmation_watch",
              "transitions", "scope", "execution_authority", "production_connected")
    keys(body, fields)
    if digest(body) != checkpoint["sha256"]:
        raise ResearchError("ANNEX_CHECKPOINT_HASH")
    if (body["contract"] != CHECKPOINT_CONTRACT or body["rules_sha256"] != rules_sha256()
            or body["scope"] != "DESIGN_RESEARCH_ONLY"
            or body["execution_authority"] is not False or body["production_connected"] is not False):
        raise ResearchError("ANNEX_CHECKPOINT_CONTRACT")
    _count(body["sequence"])
    if body["sequence"] < 1:
        raise ResearchError("ANNEX_SEQUENCE")
    _hash(body["source_sha256"])
    _hash(body["input_sha256"])
    if body["previous_sha256"] is not None:
        _hash(body["previous_sha256"])
    cutoff = instant(body["decision_at"])
    if body["source_available_at"] is not None and instant(body["source_available_at"]) > cutoff:
        raise ResearchError("ANNEX_SOURCE_LOOKAHEAD")
    if (body["sequence"] == 1) != (body["previous_sha256"] is None):
        raise ResearchError("ANNEX_SEQUENCE_LINK")
    keys(body["latched"], SIGNALS)
    keys(body["effective"], SIGNALS)
    keys(body["quality"], SIGNALS)
    for signal in SIGNALS:
        choice(body["latched"][signal], STATES)
        choice(body["effective"][signal], STATES)
        quality = choice(body["quality"][signal], QUALITIES)
        expected = body["latched"][signal] if quality == "VALID" else "UNKNOWN"
        if body["effective"][signal] != expected:
            raise ResearchError("ANNEX_EFFECTIVE_STATE_QUALITY")
    keys(body["price_layer"], ("quality", "qqq_mdd"))
    price_quality = choice(body["price_layer"]["quality"], QUALITIES)
    if price_quality == "VALID":
        number(body["price_layer"]["qqq_mdd"], -1, 0)
    elif body["price_layer"]["qqq_mdd"] is not None:
        raise ResearchError("ANNEX_INVALID_PRICE_QUALITY")
    choice(body["market_state"], ("BLOCKED_DATA", "Green", "Amber", "Orange", "Red"))
    _bool(body["single_confirmation_watch"])
    if not isinstance(body["transitions"], list) or len(body["transitions"]) > len(SIGNALS):
        raise ResearchError("ANNEX_TRANSITIONS")
    seen = set()
    for transition in body["transitions"]:
        keys(transition, ("signal", "before", "after"))
        signal = choice(transition["signal"], SIGNALS)
        choice(transition["before"], STATES)
        choice(transition["after"], STATES)
        if signal in seen or transition["before"] == transition["after"]:
            raise ResearchError("ANNEX_TRANSITIONS")
        seen.add(signal)
    if len(encode(checkpoint)) > MAX_BYTES:
        raise ResearchError("ANNEX_SIZE")
    # Full authenticity requires replay_chain; a valid self-hash alone is insufficient.
    return body


def project(previous, snapshot):
    """Return a candidate checkpoint; callers cannot turn this into DB persistence."""
    cutoff = _validate_snapshot(snapshot)
    rules = snapshot["rules_sha256"]
    input_hash = digest(snapshot)
    before = _validate_checkpoint(previous) if previous is not None else None
    if before:
        old_cutoff = instant(before["decision_at"])
        if cutoff < old_cutoff:
            raise ResearchError("ANNEX_OUT_OF_ORDER")
        if cutoff == old_cutoff:
            if input_hash != before["input_sha256"]:
                raise ResearchError("ANNEX_SAME_CUTOFF_CONFLICT")
            return deepcopy(previous)
    states = dict(before["latched"]) if before else dict.fromkeys(SIGNALS, "UNKNOWN")
    predicates = {signal: evaluate_predicate(signal, snapshot["measurements"][signal])
                  for signal in SIGNALS if snapshot["quality"][signal] == "VALID"}
    latched = reduce_latches(states, predicates)
    effective = {signal: latched[signal] if snapshot["quality"][signal] == "VALID" else "UNKNOWN"
                 for signal in SIGNALS}
    usable = all(value != "UNKNOWN" for value in effective.values()) and snapshot["price_layer"]["quality"] == "VALID"
    score0 = sum(effective[k] == "ACTIVE" for k in SIGNALS[:4])
    score1 = sum(effective[k] == "ACTIVE" for k in SIGNALS[4:])
    active0, state, watch = None, "BLOCKED_DATA", False
    if usable:
        # The production 4-tier function remains the single mapping authority.
        from analyzers.regime import _judge_annex_d_4tier
        active0 = score0 >= config.LAYER0_THRESHOLDS["active_threshold"]
        mapped = _judge_annex_d_4tier(int(active0),
                    int(score1 >= config.LAYER1_THRESHOLDS["active_threshold"]), score1,
                    snapshot["price_layer"]["qqq_mdd"] <= config.MDD_LEVELS["level2"])
        state, watch = mapped["tier"], mapped["single_confirmation_watch"]["active"]
    transitions = [{"signal": signal, "before": states[signal], "after": latched[signal]}
                   for signal in SIGNALS if states[signal] != latched[signal]]
    body = {"contract": CHECKPOINT_CONTRACT, "rules_sha256": rules,
            "sequence": before["sequence"] + 1 if before else 1, "decision_at": snapshot["decision_at"],
            "source_sha256": snapshot["source_sha256"], "input_sha256": input_hash,
            "previous_sha256": previous["sha256"] if previous else None, "latched": latched,
            "effective": effective, "quality": deepcopy(snapshot["quality"]),
            "price_layer": deepcopy(snapshot["price_layer"]), "source_available_at": snapshot["source_available_at"],
            "layer0_active": active0,
            "layer1_score": score1 if usable else None, "market_state": state,
            "single_confirmation_watch": watch, "transitions": transitions,
            "scope": "DESIGN_RESEARCH_ONLY", "execution_authority": False, "production_connected": False}
    if rules != rules_sha256():
        raise ResearchError("ANNEX_RULES_CHANGED_DURING_PROJECT")
    return {"payload": body, "sha256": digest(body)}


def replay_chain(entries):
    """Rebuild from UNKNOWN; reject even self-consistent forged checkpoint chains."""
    if not isinstance(entries, list) or len(entries) > 500 or len(encode(entries)) > MAX_BYTES:
        raise ResearchError("ANNEX_CHAIN_SIZE")
    previous = None
    for entry in entries:
        keys(entry, ("snapshot", "checkpoint"))
        candidate = project(previous, entry["snapshot"])
        if candidate != entry["checkpoint"]:
            raise ResearchError("ANNEX_CHAIN_MISMATCH")
        previous = candidate
    return deepcopy(previous)
