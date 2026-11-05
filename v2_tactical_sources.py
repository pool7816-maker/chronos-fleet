"""Offline, decision-sampled SKEW reference over the existing core/account streams.

This deliberately evaluates SKEW only at the supplied decision times. It is not
an event-complete reconstruction of the production hysteresis or all tactics.
Raw declarations are neither authenticated sources nor a freshness-policy
decision. Existing broader controls can only be retained or made stricter.
"""
from copy import deepcopy
from datetime import datetime, timezone

from config import ADAPTIVE_GROWTH_POLICY, MDD_LEVELS, SKEW_BRAKE
from analyzers.execution_lineage import (
    XNYS_TIMEZONE, _is_xnys_session, latest_completed_xnys_session,
)
from research_observations import ResearchError, day, digest, encode, instant, keys, number, text_field
import v2_account_sources as bridge
import v2_account_stream as account
import v2_signal_replay as signal
import v2_signal_stream as signals
import v2_source_account_stream as core_stream

CONTRACT = "chronos.v2_tactical_sources.v1"
SOURCE = "chronos.v2_skew_declarations.v1"
CHECKPOINT = "chronos.v2_tactical_sources_checkpoint.v1"
RESULT = "chronos.v2_tactical_sources_result.v1"
SAMPLING = "DECLARED_DECISION_TIMES_ONLY"
INITIALIZATION = "UNKNOWN_UNTIL_THRESHOLD_EVIDENCE"
QUALITY = "REQUIRE_LAST_COMPLETED_XNYS_SESSION"
MAX_BYTES, MAX_CHUNK, MAX_FRAMES = 4_000_000, 256, 10000
STATES = ("UNKNOWN", "ACTIVE", "INACTIVE")
FLAGS = ("source_authenticity_certified", "full_v2_control_certified",
         "event_complete_tactical_reconstruction_certified", "actual_valid_observations_or_oos_certified",
         "production_connected", "execution_authority")


def _rules_sha256():
    return digest({"skew_brake": SKEW_BRAKE, "mdd_levels": MDD_LEVELS,
                   "skew_controls": ADAPTIVE_GROWTH_POLICY["tactical_overrides"]["skew"]})


def _source(source):
    keys(source, ("contract", "data_kind", "sampling_model", "state_initialization",
                  "quality_requirement", "records"))
    if (source["contract"] != SOURCE or source["sampling_model"] != SAMPLING
            or source["state_initialization"] != INITIALIZATION or source["quality_requirement"] != QUALITY):
        raise ResearchError("TACTICAL_SOURCE_CONTRACT")
    if source["data_kind"] not in signal.DATA_KINDS:
        raise ResearchError("TACTICAL_SOURCE_DATA_KIND")
    records = source["records"]
    if not isinstance(records, list) or len(records) > 10000 or len(encode(source)) > MAX_BYTES:
        raise ResearchError("TACTICAL_SOURCE_RECORD_LIMIT")
    now, identities, ties = datetime.now(timezone.utc), set(), set()
    for record in records:
        keys(record, ("series", "unit", "observation_date", "value", "observed_at",
                      "released_at", "retrieved_at", "vintage", "source_ref"))
        if record["series"] != "SKEW" or record["unit"] != "INDEX":
            raise ResearchError("TACTICAL_SOURCE_SERIES_OR_UNIT")
        observed, released, retrieved = [instant(record[k]) for k in ("observed_at", "released_at", "retrieved_at")]
        date = day(record["observation_date"])
        if not observed <= released <= retrieved <= now:
            raise ResearchError("TACTICAL_SOURCE_CHRONOLOGY")
        if (observed.astimezone(XNYS_TIMEZONE).date() != date or not _is_xnys_session(date)
                or latest_completed_xnys_session(record["observed_at"])["latest_completed_session_date"] != date.isoformat()):
            raise ResearchError("TACTICAL_SOURCE_INCOMPLETE_SESSION")
        number(record["value"], 1e-12, 1e12)
        text_field(record["vintage"], limit=300)
        text_field(record["source_ref"], limit=2000)
        identity = (date, record["vintage"])
        tie = (date, released, retrieved)
        if identity in identities or tie in ties:
            raise ResearchError("TACTICAL_SOURCE_DUPLICATE_OR_AMBIGUOUS_VINTAGE")
        identities.add(identity)
        ties.add(tie)
    return source


def header_from_specs(signal_spec, account_spec, tactical_source, mode="METHODOLOGY_PERSISTENCE"):
    return {"contract": CONTRACT, "core": core_stream.header_from_specs(signal_spec, account_spec, mode),
            "tactical_source": deepcopy(tactical_source), "rules_sha256": _rules_sha256()}


def _header(header):
    keys(header, ("contract", "core", "tactical_source", "rules_sha256"))
    # The checkpoint also contains each child header. Reserve room for both
    # copies and bounded continuation state rather than admitting an oversized
    # initial checkpoint that cannot subsequently be advanced.
    if header["contract"] != CONTRACT or len(encode(header)) > (MAX_BYTES - 65536) // 2:
        raise ResearchError("TACTICAL_SOURCE_HEADER_LIMIT")
    if header["rules_sha256"] != _rules_sha256():
        raise ResearchError("TACTICAL_SOURCE_RULES_CHANGED")
    core_stream._header(header["core"])
    _source(header["tactical_source"])
    if header["tactical_source"]["data_kind"] != header["core"]["source"]["source"]["data_kind"]:
        raise ResearchError("TACTICAL_SOURCE_DATA_KIND_MISMATCH")
    return header


def begin(header):
    header = deepcopy(_header(header))
    core = core_stream.begin(header["core"])["payload"]
    seed = digest(header)
    body = {"contract": CHECKPOINT, "header": header, "header_sha256": seed, "count": 0,
            "source_checkpoint": core["source_checkpoint"], "account_checkpoint": core["account_checkpoint"],
            "skew_state": "UNKNOWN", "last_decision_at": None, "input_prefix_sha256": seed,
            **dict.fromkeys(FLAGS, False)}
    checkpoint = {"payload": body, "sha256": digest(body)}
    if len(encode(checkpoint)) > MAX_BYTES:
        raise ResearchError("TACTICAL_SOURCE_CHECKPOINT_LIMIT")
    return checkpoint


def validate_checkpoint(checkpoint, expected_sha256):
    keys(checkpoint, ("payload", "sha256"))
    body = checkpoint["payload"]
    keys(body, ("contract", "header", "header_sha256", "count", "source_checkpoint", "account_checkpoint",
                "skew_state", "last_decision_at", "input_prefix_sha256", *FLAGS))
    if (checkpoint["sha256"] != account._sha(expected_sha256) or digest(body) != expected_sha256
            or body["contract"] != CHECKPOINT or len(encode(checkpoint)) > MAX_BYTES
            or any(body[k] is not False for k in FLAGS)):
        raise ResearchError("TACTICAL_SOURCE_CHECKPOINT_CHANGED")
    _header(body["header"])
    if (body["header_sha256"] != digest(body["header"]) or body["skew_state"] not in STATES
            or type(body["count"]) is not int or not 0 <= body["count"] <= MAX_FRAMES):
        raise ResearchError("TACTICAL_SOURCE_CHECKPOINT_BINDING")
    source = signals.validate_checkpoint(body["source_checkpoint"], body["source_checkpoint"]["sha256"])
    book = account.validate_checkpoint(body["account_checkpoint"], body["account_checkpoint"]["sha256"])
    if (source["count"] != body["count"] or book["count"] != body["count"]
            or source["header"] != body["header"]["core"]["source"]
            or book["header"] != body["header"]["core"]["account"]):
        raise ResearchError("TACTICAL_SOURCE_CHILD_BINDING")
    account._sha(body["input_prefix_sha256"])
    if not body["count"]:
        if (body["last_decision_at"] is not None or body["skew_state"] != "UNKNOWN"
                or body["input_prefix_sha256"] != body["header_sha256"]):
            raise ResearchError("TACTICAL_SOURCE_EMPTY_STATE")
    elif (body["last_decision_at"] != source["carry"]["last_decision_at"]
          or instant(body["last_decision_at"]) > instant(book["metrics"]["last_execution_at"])):
        raise ResearchError("TACTICAL_SOURCE_TIMELINE")
    return body


def _review(source, decision_at, qqq_mdd, state):
    """A declared decision sample; unavailable data never supplies a release."""
    cutoff = instant(decision_at)
    available = [r for r in source["records"] if instant(r["retrieved_at"]) <= cutoff]
    record = max(available, key=lambda r: (day(r["observation_date"]), instant(r["released_at"]),
                                         instant(r["retrieved_at"])), default=None)
    completed = latest_completed_xnys_session(decision_at)["latest_completed_session_date"]
    current = record is not None and record["observation_date"] == completed
    issues = []
    if not current:
        issues.append("SKEW:MISSING_LAST_COMPLETED_SESSION")
    if qqq_mdd is None:
        issues.append("QQQ_MDD:UNAVAILABLE")
    before = state
    override = qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level2"]
    if override:
        state = "INACTIVE"
    elif current:
        if record["value"] >= SKEW_BRAKE["trigger"]:
            state = "ACTIVE"
        elif record["value"] < SKEW_BRAKE["release"]:
            state = "INACTIVE"
    # A deadband cannot seed INACTIVE. Missing data preserves the last latch,
    # while the effective state stays UNKNOWN and cannot release broad gates.
    effective = state if not issues else "UNKNOWN"
    if effective == "UNKNOWN" and not issues:
        issues.append("SKEW:INITIAL_STATE_UNRESOLVED")
    payload = {"decision_at": decision_at, "sampling_model": SAMPLING, "before": before,
               "state": state, "effective_state": effective, "override_level2": override,
               "qqq_mdd": qqq_mdd, "quality_issues": issues,
               "selected_source": deepcopy(record), "source_available_at": record["retrieved_at"] if record else None}
    return {"payload": payload, "sha256": digest(payload)}


def apply_review(frame, review):
    """Tighten supplied controls only; an INACTIVE review is an exact no-op."""
    result = deepcopy(frame)
    body = review["payload"]
    if digest(body) != review["sha256"]:
        raise ResearchError("TACTICAL_SOURCE_REVIEW_CHANGED")
    if body["decision_at"] != result["decision_at"] or body["effective_state"] not in STATES:
        raise ResearchError("TACTICAL_SOURCE_REVIEW_GRID")
    controls = result["signals"]
    # Never silently repair an invalid supplied broad control by normalizing
    # duplicates or clamping an out-of-range fraction while applying the brake.
    if type(controls["data_ready"]) is not bool:
        raise ResearchError("TACTICAL_SOURCE_GATE_BOOLEAN")
    blocked = controls["blocked_buy_tickers"]
    if (not isinstance(blocked, list) or any(not isinstance(t, str) for t in blocked)
            or len(blocked) != len(set(blocked))):
        raise ResearchError("TACTICAL_SOURCE_BLOCKED_TICKERS")
    number(controls["contribution_park_fraction"], 0, 1)
    if body["effective_state"] == "UNKNOWN":
        controls["data_ready"] = False
    elif body["effective_state"] == "ACTIVE":
        cfg = ADAPTIVE_GROWTH_POLICY["tactical_overrides"]["skew"]
        if cfg["block_qld_buys"]:
            controls["blocked_buy_tickers"] = sorted(set(controls["blocked_buy_tickers"]) | {"QLD"})
        controls["contribution_park_fraction"] = max(controls["contribution_park_fraction"], cfg["contribution_cash_fraction"])
    return result


def advance(checkpoint, chunk, *, expected_checkpoint_sha256):
    body = deepcopy(validate_checkpoint(checkpoint, expected_checkpoint_sha256))
    keys(chunk, ("start_index", "frames", "events"))
    frames, events = chunk["frames"], chunk["events"]
    if (type(chunk["start_index"]) is not int or chunk["start_index"] != body["count"]
            or not isinstance(frames, list) or not 1 <= len(frames) <= MAX_CHUNK
            or not isinstance(events, list) or len(events) != len(frames)
            or body["count"] + len(frames) > MAX_FRAMES or len(encode(chunk)) > MAX_BYTES):
        raise ResearchError("TACTICAL_SOURCE_CHUNK_SEQUENCE_OR_SIZE")
    source = signals.advance(body["source_checkpoint"],
        {"start_index": body["count"], "decision_at": [f["decision_at"] for f in frames]},
        expected_checkpoint_sha256=body["source_checkpoint"]["sha256"])
    derived, reviews = deepcopy(chunk), []
    records = body["header"]["core"]["source"]["source"]["records"]
    for index, (frame, row) in enumerate(zip(derived["frames"], source["rows"])):
        bridge._apply_frame(frame, row, records, body["header"]["core"]["mode"])
        review = _review(body["header"]["tactical_source"], frame["decision_at"],
                         row["payload"]["runtime_core"]["qqq_mdd"], body["skew_state"])
        body["skew_state"] = review["payload"]["state"]
        derived["frames"][index] = apply_review(frame, review)
        reviews.append(review)
    book = account.advance(body["account_checkpoint"], derived,
                           expected_checkpoint_sha256=body["account_checkpoint"]["sha256"])
    if body["header"]["rules_sha256"] != _rules_sha256():
        raise ResearchError("TACTICAL_SOURCE_RULES_CHANGED_DURING_REPLAY")
    for frame, event in zip(frames, events):
        body["input_prefix_sha256"] = digest({"previous": body["input_prefix_sha256"], "frame": frame, "event": event})
    body.update(count=body["count"] + len(frames), source_checkpoint=source["checkpoint"],
                account_checkpoint=book["checkpoint"], last_decision_at=frames[-1]["decision_at"])
    checkpoint = {"payload": body, "sha256": digest(body)}
    if len(encode(checkpoint)) > MAX_BYTES:
        raise ResearchError("TACTICAL_SOURCE_CHECKPOINT_LIMIT")
    return {"checkpoint": checkpoint, "chunk_input_sha256": digest(chunk),
            "rows": [{"signal": s, "tactical": t, "account": a}
                     for s, t, a in zip(source["rows"], reviews, book["rows"])]}


def finish(checkpoint, *, expected_checkpoint_sha256):
    body = validate_checkpoint(checkpoint, expected_checkpoint_sha256)
    source = signals.finish(body["source_checkpoint"], expected_checkpoint_sha256=body["source_checkpoint"]["sha256"])
    book = account.finish(body["account_checkpoint"], expected_checkpoint_sha256=body["account_checkpoint"]["sha256"])
    payload = {"contract": RESULT, "scope": "SIX_CORE_SOURCES_AND_DECISION_SAMPLED_SKEW_REFERENCE",
               "sampling_model": SAMPLING, "quality_requirement": QUALITY,
               "header_sha256": body["header_sha256"], "input_prefix_sha256": body["input_prefix_sha256"],
               "frame_count": body["count"], "skew_state": body["skew_state"],
               "signal_result": source, "account_result": book,
               "derived_core_features": list(signal.DERIVED), "derived_tactical_features": ["SKEW_BRAKE"],
               "remaining_tactical_controls": "PROVIDED_FROZEN_INPUTS",
               "momentum_source_reconstruction": "NOT_IMPLEMENTED", **dict.fromkeys(FLAGS, False)}
    return {"payload": payload, "sha256": digest(payload)}


def replay(signal_spec, account_spec, tactical_source, *, mode="METHODOLOGY_PERSISTENCE", chunk_size=64):
    if type(chunk_size) is not int or not 1 <= chunk_size <= MAX_CHUNK:
        raise ResearchError("TACTICAL_SOURCE_CHUNK_SIZE")
    checkpoint = begin(header_from_specs(signal_spec, account_spec, tactical_source, mode))
    rows = []
    frames, events = account_spec["foundation"]["frames"], account_spec["events"]
    for index in range(0, len(frames), chunk_size):
        result = advance(checkpoint, {"start_index": index, "frames": frames[index:index+chunk_size],
                                     "events": events[index:index+chunk_size]}, expected_checkpoint_sha256=checkpoint["sha256"])
        checkpoint = result["checkpoint"]
        rows.extend(result["rows"])
    return {"result": finish(checkpoint, expected_checkpoint_sha256=checkpoint["sha256"]), "rows": rows}
