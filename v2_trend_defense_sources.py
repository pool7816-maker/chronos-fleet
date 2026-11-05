"""Declared unadjusted QQQ cutloss source conditions over core/SKEW research.

The 60/120-session condition is evaluated only at declared decision times. It
does not reconstruct production holdings eligibility, actual adjusted Yahoo
prices, executions, or the ambiguous weekly/daily hourglass release. No IO.
"""
from copy import deepcopy
import math

from config import ADAPTIVE_GROWTH_POLICY
from research_observations import ResearchError, digest, encode, instant, keys, number
from analyzers.execution_lineage import latest_completed_xnys_session
import v2_account_stream as account
import v2_replay as foundation
import v2_signal_replay as signal
import v2_tactical_sources as skew

CONTRACT = "chronos.v2_trend_defense_sources.v1"
CHECKPOINT = "chronos.v2_trend_defense_checkpoint.v1"
RESULT = "chronos.v2_trend_defense_result.v1"
COMPARISON = "CLOSE_GT_ROUNDED_SMA_2DP"
PRICE_SEMANTICS = "UNADJUSTED_USD_NO_CORPORATE_ACTIONS"
SOURCE_CONDITION = "QQQ_60_120_SESSION_BREAK_NOT_HOLDINGS_ELIGIBILITY"
PERIODS = (60, 120)
STATES = ("UNKNOWN", "NORMAL", "CUTLOSS_1", "CUTLOSS_2")
MAX_BYTES, MAX_CHUNK, MAX_FRAMES = 4_000_000, 256, 10000
FLAGS = (*skew.FLAGS, "production_basis_equivalence_certified", "complete_cutloss_execution_certified")


def _caps():
    return ADAPTIVE_GROWTH_POLICY["tactical_overrides"]["cutloss_qld_caps"]


def _rules_sha256():
    return digest({"periods": PERIODS, "comparison_model": COMPARISON, "price_semantics": PRICE_SEMANTICS,
                   "source_condition": SOURCE_CONDITION, "cutloss_qld_caps": _caps()})


def header_from_specs(signal_spec, account_spec, skew_source, mode="METHODOLOGY_PERSISTENCE"):
    return {"contract": CONTRACT, "tactical": skew.header_from_specs(signal_spec, account_spec, skew_source, mode),
            "price_semantics": PRICE_SEMANTICS, "comparison_model": COMPARISON,
            "source_condition": SOURCE_CONDITION, "rules_sha256": _rules_sha256()}


def _header(header):
    keys(header, ("contract", "tactical", "price_semantics", "comparison_model", "source_condition", "rules_sha256"))
    if (header["contract"] != CONTRACT or header["price_semantics"] != PRICE_SEMANTICS
            or header["comparison_model"] != COMPARISON or header["source_condition"] != SOURCE_CONDITION):
        raise ResearchError("TREND_SOURCE_CONTRACT_OR_PRICE_BASIS")
    if header["rules_sha256"] != _rules_sha256():
        raise ResearchError("TREND_SOURCE_RULES_CHANGED")
    if signal.SERIES.get("QQQ_PRICE") != ("DAILY", "USD_UNADJUSTED_CLOSE"):
        raise ResearchError("TREND_SOURCE_CORE_PRICE_BASIS")
    skew._header(header["tactical"])
    base = header["tactical"]["core"]["account"]["account"]["foundation"]
    if base["price_semantics"] != PRICE_SEMANTICS or foundation.PRICE_SEMANTICS != PRICE_SEMANTICS:
        raise ResearchError("TREND_SOURCE_ACCOUNT_PRICE_BASIS")
    if len(encode(header)) > (MAX_BYTES - 65536) // 2:
        raise ResearchError("TREND_SOURCE_HEADER_LIMIT")
    return header


def _header_from_checkpoint(body):
    return {"contract": CONTRACT, "tactical": body["skew_checkpoint"]["payload"]["header"],
            "price_semantics": PRICE_SEMANTICS, "comparison_model": COMPARISON,
            "source_condition": SOURCE_CONDITION, "rules_sha256": body["rules_sha256"]}


def begin(header):
    header = deepcopy(_header(header))
    child = skew.begin(header["tactical"])
    seed = digest(header)
    body = {"contract": CHECKPOINT, "header_sha256": seed, "rules_sha256": header["rules_sha256"],
            "count": 0, "skew_checkpoint": child, "last_known_condition": "UNKNOWN", "last_review": None,
            "input_prefix_sha256": seed, **dict.fromkeys(FLAGS, False)}
    checkpoint = {"payload": body, "sha256": digest(body)}
    if len(encode(checkpoint)) > MAX_BYTES:
        raise ResearchError("TREND_SOURCE_CHECKPOINT_LIMIT")
    return checkpoint


def validate_checkpoint(checkpoint, expected_sha256):
    keys(checkpoint, ("payload", "sha256"))
    body = checkpoint["payload"]
    keys(body, ("contract", "header_sha256", "rules_sha256", "count", "skew_checkpoint", "last_known_condition",
                "last_review", "input_prefix_sha256", *FLAGS))
    if (checkpoint["sha256"] != account._sha(expected_sha256) or digest(body) != expected_sha256
            or body["contract"] != CHECKPOINT or len(encode(checkpoint)) > MAX_BYTES
            or any(body[k] is not False for k in FLAGS)):
        raise ResearchError("TREND_SOURCE_CHECKPOINT_CHANGED")
    child = skew.validate_checkpoint(body["skew_checkpoint"], body["skew_checkpoint"]["sha256"])
    header = _header(_header_from_checkpoint(body))
    if (body["header_sha256"] != digest(header) or body["last_known_condition"] not in STATES
            or type(body["count"]) is not int or body["count"] != child["count"]):
        raise ResearchError("TREND_SOURCE_CHILD_BINDING")
    account._sha(body["input_prefix_sha256"])
    if not body["count"]:
        if (body["last_known_condition"] != "UNKNOWN" or body["last_review"] is not None
                or body["input_prefix_sha256"] != body["header_sha256"]):
            raise ResearchError("TREND_SOURCE_EMPTY_STATE")
    else:
        review = body["last_review"]
        if (not isinstance(review, dict) or digest(review.get("payload")) != review.get("sha256")
                or review["payload"]["state"] != body["last_known_condition"]
                or review["payload"]["decision_at"] != child["last_decision_at"]):
            raise ResearchError("TREND_SOURCE_REVIEW_BINDING")
    return body


def _review(records, decision_at, previous_state="UNKNOWN", previous_sha256=None):
    """Use only available vintages on an exact, completed 120-session grid."""
    cutoff, selected = instant(decision_at), {}
    for record in records:
        if record["series"] != "QQQ_PRICE" or instant(record["retrieved_at"]) > cutoff:
            continue
        # Header validation has checked observation <= release <= retrieval,
        # units, positive values, complete sessions and ambiguous vintages.
        key = record["observation_date"]
        rank = lambda r: (instant(r["released_at"]), instant(r["retrieved_at"]))
        if key not in selected or rank(record) > rank(selected[key]):
            selected[key] = record
    window = sorted(selected.values(), key=lambda r: r["observation_date"])[-max(PERIODS):]
    completed = latest_completed_xnys_session(decision_at)["latest_completed_session_date"]
    issues = []
    if len(window) != max(PERIODS):
        issues.append("QQQ_PRICE:120_SESSION_COVERAGE")
    if not window or window[-1]["observation_date"] != completed:
        issues.append("QQQ_PRICE:NOT_LAST_COMPLETED_SESSION")
    if window and not signal._continuous(window, "DAILY"):
        issues.append("QQQ_PRICE:SESSION_GAP")
    state, smas = previous_state, {}
    for period in PERIODS:
        mean = math.fsum(r["value"] for r in window[-period:]) / period if not issues else None
        rounded = round(mean, 2) if mean is not None else None
        smas[str(period)] = {"mean": mean, "rounded_2dp": rounded,
                             "broken": window[-1]["value"] <= rounded if rounded is not None else None}
    if not issues:
        state = "CUTLOSS_2" if smas["120"]["broken"] else "CUTLOSS_1" if smas["60"]["broken"] else "NORMAL"
    payload = {"decision_at": decision_at, "sampling_model": skew.SAMPLING, "comparison_model": COMPARISON,
               "price_semantics": PRICE_SEMANTICS, "source_condition": SOURCE_CONDITION,
               "previous_sha256": previous_sha256, "before": previous_state, "state": state,
               "effective_state": state if not issues else "UNKNOWN", "quality_issues": issues, "sma": smas,
               "selected_history_sha256": digest(window), "window_observations": len(window),
               "latest_source": deepcopy(window[-1]) if window else None,
               "source_available_at": max((r["retrieved_at"] for r in window), key=instant, default=None)}
    return {"payload": payload, "sha256": digest(payload)}


def apply_review(frame, review):
    """Source-condition restrictions are min/union; normal is an exact no-op."""
    result = deepcopy(frame)
    body = review["payload"]
    if (digest(body) != review["sha256"] or body["decision_at"] != frame["decision_at"]
            or body["effective_state"] not in STATES or body["comparison_model"] != COMPARISON
            or body["price_semantics"] != PRICE_SEMANTICS or body["source_condition"] != SOURCE_CONDITION):
        raise ResearchError("TREND_SOURCE_REVIEW_CHANGED_OR_GRID")
    controls = result["signals"]
    if type(controls["data_ready"]) is not bool:
        raise ResearchError("TREND_SOURCE_GATE_BOOLEAN")
    blocked = controls["blocked_buy_tickers"]
    if (not isinstance(blocked, list) or any(not isinstance(t, str) for t in blocked)
            or len(blocked) != len(set(blocked))):
        raise ResearchError("TREND_SOURCE_BLOCKED_TICKERS")
    cap = controls["qld_cap_pct"]
    if cap is not None:
        number(cap, 0, 100)
    if body["effective_state"] == "UNKNOWN":
        controls["data_ready"] = False
    elif body["effective_state"] in ("CUTLOSS_1", "CUTLOSS_2"):
        source_cap = _caps()[body["effective_state"].lower()] * 100
        controls["qld_cap_pct"] = source_cap if cap is None else min(cap, source_cap)
        controls["blocked_buy_tickers"] = sorted(set(blocked) | {"QLD"})
    return result


def advance(checkpoint, chunk, *, expected_checkpoint_sha256):
    body = deepcopy(validate_checkpoint(checkpoint, expected_checkpoint_sha256))
    keys(chunk, ("start_index", "frames", "events"))
    frames, events = chunk["frames"], chunk["events"]
    if (type(chunk["start_index"]) is not int or chunk["start_index"] != body["count"]
            or not isinstance(frames, list) or not 1 <= len(frames) <= MAX_CHUNK
            or not isinstance(events, list) or len(events) != len(frames)
            or body["count"] + len(frames) > MAX_FRAMES or len(encode(chunk)) > MAX_BYTES):
        raise ResearchError("TREND_SOURCE_CHUNK_SEQUENCE_OR_SIZE")
    records = body["skew_checkpoint"]["payload"]["header"]["core"]["source"]["source"]["records"]
    derived, reviews = deepcopy(chunk), []
    for index, frame in enumerate(frames):
        review = _review(records, frame["decision_at"], body["last_known_condition"],
                         body["last_review"]["sha256"] if body["last_review"] else None)
        body.update(last_known_condition=review["payload"]["state"], last_review=review)
        derived["frames"][index] = apply_review(frame, review)
        reviews.append(review)
    child = skew.advance(body["skew_checkpoint"], derived,
                         expected_checkpoint_sha256=body["skew_checkpoint"]["sha256"])
    if body["rules_sha256"] != _rules_sha256():
        raise ResearchError("TREND_SOURCE_RULES_CHANGED_DURING_REPLAY")
    for frame, event in zip(frames, events):
        body["input_prefix_sha256"] = digest({"previous": body["input_prefix_sha256"], "frame": frame, "event": event})
    body.update(count=body["count"] + len(frames), skew_checkpoint=child["checkpoint"])
    checkpoint = {"payload": body, "sha256": digest(body)}
    if len(encode(checkpoint)) > MAX_BYTES:
        raise ResearchError("TREND_SOURCE_CHECKPOINT_LIMIT")
    return {"checkpoint": checkpoint, "chunk_input_sha256": digest(chunk),
            "rows": [{**row, "trend": review} for row, review in zip(child["rows"], reviews)]}


def finish(checkpoint, *, expected_checkpoint_sha256):
    body = validate_checkpoint(checkpoint, expected_checkpoint_sha256)
    child = skew.finish(body["skew_checkpoint"], expected_checkpoint_sha256=body["skew_checkpoint"]["sha256"])
    payload = {"contract": RESULT, "scope": "SIX_CORE_SKEW_AND_CUTLOSS_SOURCE_CONDITION_REFERENCE",
               "sampling_model": skew.SAMPLING, "comparison_model": COMPARISON, "price_semantics": PRICE_SEMANTICS,
               "source_condition": SOURCE_CONDITION, "header_sha256": body["header_sha256"],
               "input_prefix_sha256": body["input_prefix_sha256"], "review_head_sha256": body["last_review"]["sha256"],
               "frame_count": body["count"], "last_known_condition": body["last_known_condition"],
               "tactical_result": child, "derived_core_features": list(signal.DERIVED),
               "derived_tactical_features": ["SKEW_BRAKE", "CUTLOSS_SOURCE_CONDITION"],
               "remaining_tactical_controls": "PROVIDED_FROZEN_INPUTS", "momentum_source_reconstruction": "NOT_IMPLEMENTED",
               "hourglass_source_reconstruction": "NOT_IMPLEMENTED_RELEASE_RULE_REQUIRES_CLARIFICATION",
               **dict.fromkeys(FLAGS, False)}
    return {"payload": payload, "sha256": digest(payload)}


def replay(signal_spec, account_spec, skew_source, *, mode="METHODOLOGY_PERSISTENCE", chunk_size=64):
    if type(chunk_size) is not int or not 1 <= chunk_size <= MAX_CHUNK:
        raise ResearchError("TREND_SOURCE_CHUNK_SIZE")
    checkpoint = begin(header_from_specs(signal_spec, account_spec, skew_source, mode))
    rows = []
    frames, events = account_spec["foundation"]["frames"], account_spec["events"]
    for index in range(0, len(frames), chunk_size):
        output = advance(checkpoint, {"start_index": index, "frames": frames[index:index+chunk_size],
                                     "events": events[index:index+chunk_size]}, expected_checkpoint_sha256=checkpoint["sha256"])
        checkpoint = output["checkpoint"]
        rows.extend(output["rows"])
    return {"result": finish(checkpoint, expected_checkpoint_sha256=checkpoint["sha256"]), "rows": rows}
