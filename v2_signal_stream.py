"""Bounded declared-source replay with weekly latches and as-of vintages carried.

File-only research checkpoints, never production journal trust or activation.
Every chunk retains the original source validation and per-availability events.
"""
from copy import deepcopy
from datetime import datetime, timezone

import v2_signal_replay as signal
from v2_account_stream import environment_identity
from research_observations import ResearchError, digest, encode, instant, keys

CONTRACT = "chronos.v2_signal_stream.v1"
CHECKPOINT = "chronos.v2_signal_stream_checkpoint.v1"
RESULT = "chronos.v2_signal_stream_result.v1"
MAX_CHUNK, MAX_DECISIONS, MAX_BYTES = 256, 10000, 4_000_000


def _sha(value):
    from analyzers.annex_state import _hash
    _hash(value)
    return value


def header_from_spec(spec):
    value = deepcopy(spec)
    decisions = value.pop("decision_at")
    if not isinstance(decisions, list) or not decisions:
        raise ResearchError("SIGNAL_STREAM_FIRST_DECISION_REQUIRED")
    return {"contract": CONTRACT, "source": value, "first_decision_at": decisions[0], "environment": environment_identity()}


def _header(header):
    keys(header, ("contract", "source", "first_decision_at", "environment"))
    if (header["contract"] != CONTRACT or len(encode(header)) > MAX_BYTES - 4096
            or header["environment"] != environment_identity()):
        raise ResearchError("SIGNAL_STREAM_HEADER_OR_ENVIRONMENT")
    if not isinstance(header["source"], dict) or "decision_at" in header["source"]:
        raise ResearchError("SIGNAL_STREAM_SOURCE_HEADER")
    # This is the actual first requested decision, not an invented observation.
    signal._validate({**header["source"], "decision_at": [header["first_decision_at"]]})
    return header


def begin(header):
    header = deepcopy(_header(header))
    seed = digest(header)
    payload = {"contract": CHECKPOINT, "header": header, "header_sha256": seed,
               "count": 0, "carry": None, "input_prefix_sha256": seed, "row_head_sha256": None,
               "production_connected": False, "execution_authority": False, "source_authenticity_certified": False}
    return {"payload": payload, "sha256": digest(payload)}


def validate_checkpoint(checkpoint, expected_sha256):
    keys(checkpoint, ("payload", "sha256"))
    body = checkpoint["payload"]
    keys(body, ("contract", "header", "header_sha256", "count", "carry", "input_prefix_sha256", "row_head_sha256",
                "production_connected", "execution_authority", "source_authenticity_certified"))
    if (checkpoint["sha256"] != _sha(expected_sha256) or digest(body) != expected_sha256
            or body["contract"] != CHECKPOINT or body["header_sha256"] != digest(body["header"])
            or len(encode(checkpoint)) > MAX_BYTES
            or any(body[key] is not False for key in ("production_connected", "execution_authority", "source_authenticity_certified"))):
        raise ResearchError("SIGNAL_STREAM_CHECKPOINT_CHANGED")
    _header(body["header"])
    _sha(body["input_prefix_sha256"])
    if type(body["count"]) is not int or not 0 <= body["count"] <= MAX_DECISIONS:
        raise ResearchError("SIGNAL_STREAM_COUNT")
    if body["count"] == 0:
        if body["carry"] is not None or body["row_head_sha256"] is not None or body["input_prefix_sha256"] != body["header_sha256"]:
            raise ResearchError("SIGNAL_STREAM_EMPTY_STATE")
    else:
        carry = body["carry"]
        if (not isinstance(carry, dict) or carry.get("count") != body["count"]
                or carry.get("previous_sha256") != body["row_head_sha256"]):
            raise ResearchError("SIGNAL_STREAM_CARRY_BINDING")
        _sha(body["row_head_sha256"])
        keys(carry, ("source_spec_sha256", "count", "states", "cursor", "previous_sha256", "last_decision_at"))
        signal._reduce(carry["states"], {})
        last = instant(carry["last_decision_at"])
        groups = {instant(record["retrieved_at"]) for record in body["header"]["source"]["records"]}
        if (carry["source_spec_sha256"] != digest(body["header"]["source"])
                or type(carry["cursor"]) is not int or carry["cursor"] != sum(at <= last for at in groups)
                or not instant(body["header"]["first_decision_at"]) <= last <= datetime.now(timezone.utc)):
            raise ResearchError("SIGNAL_STREAM_CARRY_SOURCE_OR_TIMELINE")
        if carry["cursor"] == 0 and any(value != "UNKNOWN" for value in carry["states"].values()):
            raise ResearchError("SIGNAL_STREAM_CARRY_UNINITIALIZED")
    return body


def advance(checkpoint, chunk, *, expected_checkpoint_sha256):
    body = deepcopy(validate_checkpoint(checkpoint, expected_checkpoint_sha256))
    keys(chunk, ("start_index", "decision_at"))
    dates = chunk["decision_at"]
    if (type(chunk["start_index"]) is not int or chunk["start_index"] != body["count"]
            or not isinstance(dates, list) or not 1 <= len(dates) <= MAX_CHUNK
            or body["count"] + len(dates) > MAX_DECISIONS or len(encode(chunk)) > MAX_BYTES):
        raise ResearchError("SIGNAL_STREAM_CHUNK_SEQUENCE_OR_SIZE")
    if not body["count"] and dates[0] != body["header"]["first_decision_at"]:
        raise ResearchError("SIGNAL_STREAM_FIRST_DECISION_CHANGED")
    execution = signal._run({**body["header"]["source"], "decision_at": deepcopy(dates)}, carry=body["carry"])
    rows = execution["result"]["payload"]["rows"]
    for date in dates:
        body["input_prefix_sha256"] = digest({"previous": body["input_prefix_sha256"], "decision_at": date})
    body.update(count=body["count"] + len(rows), carry=execution["carry"], row_head_sha256=rows[-1]["sha256"])
    result = {"payload": body, "sha256": digest(body)}
    if len(encode(result)) > MAX_BYTES:
        raise ResearchError("SIGNAL_STREAM_CHECKPOINT_LIMIT")
    return {"checkpoint": result, "rows": rows, "chunk_input_sha256": digest(chunk)}


def finish(checkpoint, *, expected_checkpoint_sha256):
    body = validate_checkpoint(checkpoint, expected_checkpoint_sha256)
    if not body["count"]:
        raise ResearchError("SIGNAL_STREAM_NO_DECISIONS")
    payload = {"contract": RESULT, "header_sha256": body["header_sha256"], "decision_count": body["count"],
               "input_prefix_sha256": body["input_prefix_sha256"], "row_head_sha256": body["row_head_sha256"],
               "states": deepcopy(body["carry"]["states"]), "last_decision_at": body["carry"]["last_decision_at"],
               "derived_core_features": list(signal.DERIVED), "initialization": signal.INITIALIZATION,
               "full_v2_control_certified": False, "source_authenticity_certified": False,
               "production_connected": False, "execution_authority": False}
    return {"payload": payload, "sha256": digest(payload)}


def replay(spec, *, chunk_size=64):
    """Small convenience wrapper; the stream API itself does not retain rows."""
    if type(chunk_size) is not int or not 1 <= chunk_size <= MAX_CHUNK:
        raise ResearchError("SIGNAL_STREAM_CHUNK_SIZE")
    dates = spec["decision_at"]
    if not isinstance(dates, list) or not 1 <= len(dates) <= MAX_DECISIONS:
        raise ResearchError("SIGNAL_STREAM_DECISION_COUNT")
    checkpoint = begin(header_from_spec(spec))
    rows = []
    for index in range(0, len(dates), chunk_size):
        output = advance(checkpoint, {"start_index": index, "decision_at": dates[index:index+chunk_size]},
                         expected_checkpoint_sha256=checkpoint["sha256"])
        checkpoint = output["checkpoint"]
        rows.extend(output["rows"])
    return {"result": finish(checkpoint, expected_checkpoint_sha256=checkpoint["sha256"]), "rows": rows}
