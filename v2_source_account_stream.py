"""Declared source/latch/account continuation; broader tactical controls stay supplied."""
from copy import deepcopy

import v2_account_sources as bridge
import v2_account_stream as account
import v2_signal_stream as signals
from research_observations import ResearchError, digest, encode, instant, keys

CONTRACT = "chronos.v2_source_account_stream.v1"
CHECKPOINT = "chronos.v2_source_account_stream_checkpoint.v1"
RESULT = "chronos.v2_source_account_stream_result.v1"
MAX_BYTES, MAX_CHUNK, MAX_FRAMES = 4_000_000, 256, 10000


def header_from_specs(signal_spec, account_spec, mode="METHODOLOGY_PERSISTENCE"):
    if mode not in bridge.MODES:
        raise ResearchError("SOURCE_ACCOUNT_STREAM_MODE")
    raw, projected, _, ignored = bridge._project_sources(signal_spec)
    frames = account_spec["foundation"]["frames"]
    if (not isinstance(frames, list) or not 1 <= len(frames) <= MAX_FRAMES
            or len(account_spec["events"]) != len(frames)
            or account_spec["foundation"]["data_kind"] != raw["data_kind"]
            or [frame["decision_at"] for frame in frames] != raw["decision_at"]):
        raise ResearchError("SOURCE_ACCOUNT_STREAM_GRID_OR_KIND")
    return {"contract": CONTRACT, "source": signals.header_from_spec(projected),
            "account": account.header_from_spec(account_spec), "mode": mode,
            "raw_signal_input_sha256": digest(raw), "ignored_non_friday_indeed_record_hashes": ignored}


def _header_from_checkpoint(body):
    return {"contract": CONTRACT, "source": body["source_checkpoint"]["payload"]["header"],
            "account": body["account_checkpoint"]["payload"]["header"], "mode": body["mode"],
            "raw_signal_input_sha256": body["raw_signal_input_sha256"],
            "ignored_non_friday_indeed_record_hashes": body["ignored_non_friday_indeed_record_hashes"]}


def _header(header):
    keys(header, ("contract", "source", "account", "mode", "raw_signal_input_sha256", "ignored_non_friday_indeed_record_hashes"))
    if header["contract"] != CONTRACT or header["mode"] not in bridge.MODES or len(encode(header)) > MAX_BYTES - 16384:
        raise ResearchError("SOURCE_ACCOUNT_STREAM_HEADER")
    signals._header(header["source"])
    account._header(header["account"])
    if header["source"]["source"]["data_kind"] != header["account"]["account"]["foundation"]["data_kind"]:
        raise ResearchError("SOURCE_ACCOUNT_STREAM_GRID_OR_KIND")
    account._sha(header["raw_signal_input_sha256"])
    ignored = header["ignored_non_friday_indeed_record_hashes"]
    if not isinstance(ignored, list) or len(ignored) > 10000 or len(set(ignored)) != len(ignored):
        raise ResearchError("SOURCE_ACCOUNT_STREAM_IGNORED_RECORDS")
    for value in ignored:
        account._sha(value)
    # A hand-authored JSONL header must obey the same exact-Friday projection
    # as the convenience bridge. It cannot bypass it by skipping that helper.
    _, _, _, non_friday = bridge._project_sources({**header["source"]["source"],
                        "decision_at": [header["source"]["first_decision_at"]]})
    if non_friday:
        raise ResearchError("SOURCE_ACCOUNT_STREAM_UNPROJECTED_INDEED")
    return header


def begin(header):
    header = deepcopy(_header(header))
    source = signals.begin(header["source"])
    book = account.begin(header["account"])
    seed = digest(header)
    payload = {"contract": CHECKPOINT, "header_sha256": seed, "mode": header["mode"],
               "raw_signal_input_sha256": header["raw_signal_input_sha256"],
               "ignored_non_friday_indeed_record_hashes": deepcopy(header["ignored_non_friday_indeed_record_hashes"]),
               "count": 0, "source_checkpoint": source, "account_checkpoint": book,
               "input_prefix_sha256": seed, "last_decision_at": None,
               "production_connected": False, "execution_authority": False,
               "source_authenticity_certified": False, "full_v2_control_certified": False}
    return {"payload": payload, "sha256": digest(payload)}


def validate_checkpoint(checkpoint, expected_sha256):
    keys(checkpoint, ("payload", "sha256"))
    body = checkpoint["payload"]
    keys(body, ("contract", "header_sha256", "mode", "raw_signal_input_sha256", "ignored_non_friday_indeed_record_hashes",
                "count", "source_checkpoint", "account_checkpoint", "input_prefix_sha256", "last_decision_at",
                "production_connected", "execution_authority", "source_authenticity_certified", "full_v2_control_certified"))
    if (checkpoint["sha256"] != account._sha(expected_sha256) or digest(body) != expected_sha256
            or body["contract"] != CHECKPOINT or len(encode(checkpoint)) > MAX_BYTES
            or any(body[key] is not False for key in ("production_connected", "execution_authority",
                                                    "source_authenticity_certified", "full_v2_control_certified"))):
        raise ResearchError("SOURCE_ACCOUNT_STREAM_CHECKPOINT_CHANGED")
    if type(body["count"]) is not int or not 0 <= body["count"] <= MAX_FRAMES:
        raise ResearchError("SOURCE_ACCOUNT_STREAM_COUNT")
    source = signals.validate_checkpoint(body["source_checkpoint"], body["source_checkpoint"]["sha256"])
    book = account.validate_checkpoint(body["account_checkpoint"], body["account_checkpoint"]["sha256"])
    _header(_header_from_checkpoint(body))
    if (source["count"] != body["count"] or book["count"] != body["count"]
            or body["header_sha256"] != digest(_header_from_checkpoint(body)) or body["mode"] not in bridge.MODES):
        raise ResearchError("SOURCE_ACCOUNT_STREAM_CHILD_BINDING")
    account._sha(body["input_prefix_sha256"])
    if not body["count"]:
        if body["last_decision_at"] is not None or body["input_prefix_sha256"] != body["header_sha256"]:
            raise ResearchError("SOURCE_ACCOUNT_STREAM_EMPTY_STATE")
    elif (body["last_decision_at"] != source["carry"]["last_decision_at"]
          or instant(body["last_decision_at"]) > instant(book["metrics"]["last_execution_at"])):
        raise ResearchError("SOURCE_ACCOUNT_STREAM_TIMELINE")
    return body


def advance(checkpoint, chunk, *, expected_checkpoint_sha256):
    body = deepcopy(validate_checkpoint(checkpoint, expected_checkpoint_sha256))
    keys(chunk, ("start_index", "frames", "events"))
    frames, events = chunk["frames"], chunk["events"]
    if (type(chunk["start_index"]) is not int or chunk["start_index"] != body["count"]
            or not isinstance(frames, list) or not 1 <= len(frames) <= MAX_CHUNK
            or not isinstance(events, list) or len(events) != len(frames)
            or body["count"] + len(frames) > MAX_FRAMES or len(encode(chunk)) > MAX_BYTES):
        raise ResearchError("SOURCE_ACCOUNT_STREAM_CHUNK_SEQUENCE_OR_SIZE")
    source = signals.advance(body["source_checkpoint"],
        {"start_index": body["count"], "decision_at": [frame["decision_at"] for frame in frames]},
        expected_checkpoint_sha256=body["source_checkpoint"]["sha256"])
    derived = deepcopy(chunk)
    records = source["checkpoint"]["payload"]["header"]["source"]["records"]
    for frame, row in zip(derived["frames"], source["rows"]):
        bridge._apply_frame(frame, row, records, body["mode"])
    book = account.advance(body["account_checkpoint"], derived,
                           expected_checkpoint_sha256=body["account_checkpoint"]["sha256"])
    for frame, event in zip(frames, events):
        body["input_prefix_sha256"] = digest({"previous": body["input_prefix_sha256"], "frame": frame, "event": event})
    body.update(count=body["count"] + len(frames), source_checkpoint=source["checkpoint"],
                account_checkpoint=book["checkpoint"], last_decision_at=frames[-1]["decision_at"])
    result = {"payload": body, "sha256": digest(body)}
    if len(encode(result)) > MAX_BYTES:
        raise ResearchError("SOURCE_ACCOUNT_STREAM_CHECKPOINT_LIMIT")
    return {"checkpoint": result,
            "rows": [{"signal": signal_row, "account": account_row} for signal_row, account_row in zip(source["rows"], book["rows"])],
            "chunk_input_sha256": digest(chunk)}


def finish(checkpoint, *, expected_checkpoint_sha256):
    body = validate_checkpoint(checkpoint, expected_checkpoint_sha256)
    source = signals.finish(body["source_checkpoint"], expected_checkpoint_sha256=body["source_checkpoint"]["sha256"])
    book = account.finish(body["account_checkpoint"], expected_checkpoint_sha256=body["account_checkpoint"]["sha256"])
    payload = {"contract": RESULT, "scope": "DECLARED_SIX_CORE_SOURCES_AND_PROVIDED_BROADER_CONTROLS",
               "mode": body["mode"], "header_sha256": body["header_sha256"], "frame_count": body["count"],
               "input_prefix_sha256": body["input_prefix_sha256"], "raw_signal_input_sha256": body["raw_signal_input_sha256"],
               "ignored_non_friday_indeed_record_hashes": body["ignored_non_friday_indeed_record_hashes"],
               "signal_result": source, "account_result": book,
               "remaining_tactical_controls": "PROVIDED_FROZEN_INPUTS",
               "source_authenticity_certified": False, "full_v2_control_certified": False,
               "actual_valid_observations_or_oos_certified": False, "production_connected": False, "execution_authority": False}
    return {"payload": payload, "sha256": digest(payload)}


def replay(signal_spec, account_spec, *, mode="METHODOLOGY_PERSISTENCE", chunk_size=64):
    """In-memory convenience; CLI emits/checkpoints each bounded chunk instead."""
    if type(chunk_size) is not int or not 1 <= chunk_size <= MAX_CHUNK:
        raise ResearchError("SOURCE_ACCOUNT_STREAM_CHUNK_SIZE")
    checkpoint = begin(header_from_specs(signal_spec, account_spec, mode))
    rows = []
    frames, events = account_spec["foundation"]["frames"], account_spec["events"]
    for index in range(0, len(frames), chunk_size):
        output = advance(checkpoint, {"start_index": index, "frames": frames[index:index+chunk_size],
                                     "events": events[index:index+chunk_size]},
                         expected_checkpoint_sha256=checkpoint["sha256"])
        checkpoint = output["checkpoint"]
        rows.extend(output["rows"])
    return {"result": finish(checkpoint, expected_checkpoint_sha256=checkpoint["sha256"]), "rows": rows}
