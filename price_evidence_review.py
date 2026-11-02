"""Offline, per-receipt price comparison. Never choose a winner or repair rows."""
from collections import Counter
import hashlib
from pathlib import Path

from qqq_retrospective_research import FILES as LEGACY_FILES, run as validate_legacy
from research_price_acquisition import plan as legacy_plan
from research_session_acquisition import ARTIFACT_FILES, inspect_files, _hash, _path
from research_observations import ResearchError, digest, encode, instant, keys, number, read_json
from source_quality_review import review as stored_review, load_candidate, _rounding_diagnostics

CONTRACT = "chronos.multi_receipt_price_review.v1"
SPECS_CONTRACT = "chronos.price_evidence_sources.v1"
SOURCE_KINDS = {"LEGACY_QQQ_RESEARCH_V1": "기존 QQQ 소급 연구", "SINGLE_SESSION_QQQ_V1": "단일 세션 QQQ 소급 연구"}
MAX_SOURCES = 8
MAX_PACKET_BYTES = 32_000_000
VALUE_FIELDS = ("close", "provider_adjusted_close", "dividend_usd", "stock_split")
EVIDENCE_STATES = {"NO_RESEARCH_OBSERVATION": "연구 관측 없음", "SINGLE_RESEARCH_OBSERVATION": "단일 연구 관측",
                   "MULTIPLE_EQUAL_OBSERVATIONS": "같은 값의 복수 연구 관측", "MULTIPLE_DIFFERING_OBSERVATIONS": "값이 다른 복수 연구 관측"}


def read_file(path, limit=4_000_000):
    path = _path(path)
    if not path.is_file(): raise ResearchError("PRICE_EVIDENCE_FILE_REQUIRED")
    before = path.stat()
    if before.st_size > limit: raise ResearchError("PRICE_EVIDENCE_FILE_SIZE")
    with path.open("rb") as stream: data = stream.read(limit+1)
    after = path.stat()
    if len(data) > limit or len(data) != before.st_size or before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
        raise ResearchError("PRICE_EVIDENCE_FILE_CHANGED")
    return data


def load_packets(specification):
    """Explicit selected files only; no glob, DB, SDK import, or acquisition."""
    keys(specification, ("contract", "sources"))
    sources = specification["sources"]
    if specification["contract"] != SPECS_CONTRACT or not isinstance(sources, list) or not 1 <= len(sources) <= MAX_SOURCES:
        raise ResearchError("PRICE_EVIDENCE_SPECS")
    result = []
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get("kind"), str) or source["kind"] not in SOURCE_KINDS:
            raise ResearchError("PRICE_EVIDENCE_KIND")
        single = source["kind"] == "SINGLE_SESSION_QQQ_V1"
        keys(source, ("kind", "directory", "receipt_sha256", *( ("plan_sha256",) if single else () )))
        if not isinstance(source["directory"], str) or not Path(source["directory"]).is_absolute():
            raise ResearchError("PRICE_EVIDENCE_ABSOLUTE_DIRECTORY_REQUIRED")
        _hash(source["receipt_sha256"])
        if single:
            identity = _hash(source["plan_sha256"])
            path = _path(source["directory"])
            if not path.is_dir() or path.name != identity: raise ResearchError("PRICE_EVIDENCE_DIRECTORY_IDENTITY")
            files = {name: read_file(path/name, 1_000_000).decode("utf-8") for name in ARTIFACT_FILES}
            result.append({"kind": source["kind"], "plan_sha256": identity,
                           "receipt_sha256": source["receipt_sha256"], "files": files})
        else:
            result.append({"kind": source["kind"], **load_candidate(source["directory"], source["receipt_sha256"])})
        if len(encode(result)) > MAX_PACKET_BYTES: raise ResearchError("PRICE_EVIDENCE_PACKET_SIZE")
    return result


def _source(packet, evidence_read_at):
    if not isinstance(packet, dict) or not isinstance(packet.get("kind"), str) or packet["kind"] not in SOURCE_KINDS:
        raise ResearchError("PRICE_EVIDENCE_KIND")
    single = packet["kind"] == "SINGLE_SESSION_QQQ_V1"
    keys(packet, ("kind", "receipt_sha256", "files", *(("plan_sha256",) if single else ())))
    _hash(packet["receipt_sha256"])
    files = packet["files"]
    keys(files, ARTIFACT_FILES if single else LEGACY_FILES)
    limit = 1_000_000 if single else 4_000_000
    if any(not isinstance(v, str) or len(v.encode("utf-8")) > limit for v in files.values()):
        raise ResearchError("PRICE_EVIDENCE_FILE_SIZE")
    if single:
        result = inspect_files({name: value.encode("utf-8") for name, value in files.items()},
            _hash(packet["plan_sha256"]), expected_receipt_sha256=packet["receipt_sha256"], read_at=evidence_read_at)
        rows = [result["row"]]
        receipt = read_json(files["receipt.json"].encode("utf-8"))
        proposal = read_json(files["request.json"].encode("utf-8"))["plan"]
        options = proposal["payload"]["history_options"]
        options_scope = "RECORDED_EXPLICIT_HISTORY_OPTIONS_CACHED_METADATA_ONLY"
        known_at = result["known_at"]
    else:
        receipt = read_json(files["acquisition.json"].encode("utf-8"))
        proposal = receipt["plan"]; p = proposal["payload"]
        # Preserve v1 bytes/validator while enforcing JSON types in this reader.
        expected = legacy_plan(p["start"], p["end"], p["reviewed_at"])
        if encode(proposal) != encode(expected): raise ResearchError("PRICE_EVIDENCE_LEGACY_PLAN_TYPES")
        normalized = read_json(files["provider_normalized.json"].encode("utf-8"))
        if not isinstance(normalized.get("rows"), list) or not 1 <= len(normalized["rows"]) <= 500:
            raise ResearchError("PRICE_EVIDENCE_ROW_LIMIT")
        if type(receipt.get("rows")) is not int: raise ResearchError("PRICE_EVIDENCE_ROW_COUNT")
        result = validate_legacy({"receipt_sha256":packet["receipt_sha256"], "files":files}, read_at=evidence_read_at)["payload"]
        rows, known_at = result["rows"], result["known_at"]
        options = {name:p[name] for name in ("provider", "tickers", "start", "end", "auto_adjust", "back_adjust", "repair")}
        options_scope = "V1_RECORDED_PLAN_NOT_FULL_SDK_CALL_TRACE"
    for row in rows:
        keys(row, ("session", "ticker", *VALUE_FIELDS))
        if row["ticker"] != "QQQ": raise ResearchError("PRICE_EVIDENCE_TICKER")
        for name in VALUE_FIELDS: number(row[name], 1e-12 if name in VALUE_FIELDS[:2] else 0, 1e12)
        if number(row["stock_split"]) != 0: raise ResearchError("PRICE_EVIDENCE_SPLIT_UNSUPPORTED")
    identity = {"kind":packet["kind"], "receipt_sha256":packet["receipt_sha256"], "plan_sha256":proposal["sha256"]}
    metadata = {**identity, "source_id":digest(identity), "label":SOURCE_KINDS[packet["kind"]],
        "input_sha256":digest(packet), "file_sha256":{name:hashlib.sha256(v.encode("utf-8")).hexdigest() for name,v in files.items()},
        "known_at":known_at, "reviewed_at":proposal["payload"]["reviewed_at"],
        "period_start":rows[0]["session"], "period_end":rows[-1]["session"], "sessions":len(rows),
        "recorded_request_options":options, "request_options_scope":options_scope,
        "library_version":receipt.get("library_version"), "price_semantics":"DECLARED_USD_UNADJUSTED_CLOSE",
        "availability":"RETROSPECTIVE_NOT_HISTORICAL_VINTAGE", "source_authenticity_certified":False}
    return metadata, rows


def review(raw, snapshot_at, packets, *, evidence_read_at):
    """Pure replay: a later research receipt never becomes an earlier vintage."""
    if instant(evidence_read_at) < instant(snapshot_at): raise ResearchError("PRICE_EVIDENCE_REVERSED_REVIEW_CLOCK")
    if not isinstance(packets, list) or not 1 <= len(packets) <= MAX_SOURCES or len(encode(packets)) > MAX_PACKET_BYTES:
        raise ResearchError("PRICE_EVIDENCE_PACKET_LIMIT")
    baseline = stored_review(raw, snapshot_at)
    validated = sorted((_source(p, evidence_read_at) for p in packets), key=lambda item:item[0]["source_id"])
    ids = [m["source_id"] for m, _ in validated]
    if len(ids) != len(set(ids)): raise ResearchError("PRICE_EVIDENCE_DUPLICATE_SOURCE")
    by_session = {}
    for meta, rows in validated:
        for row in rows:
            by_session.setdefault(row["session"], []).append({"source_id":meta["source_id"], "known_at":meta["known_at"],
                "known_after_snapshot":instant(meta["known_at"]) > instant(snapshot_at),
                **{name:row[name] for name in VALUE_FIELDS}})
    p = baseline["payload"]
    sessions, evidence_counts = [], Counter()
    covered_gaps = uncovered_gaps = differing_sessions = 0
    for stored in p["sessions"]:
        observations = []
        for original in by_session.get(stored["session"], []):
            close, values = original["close"], stored["stored_values"]
            comparison = ("RETROSPECTIVE_GAP_CANDIDATE" if not values else
                          "CONFLICT_HAS_EXACT_MATCH" if len(values)>1 and close in values else
                          "EXACT_NUMERIC_MATCH" if len(values)==1 and values[0]==close else "NUMERIC_OR_SEMANTICS_DIFFER")
            observations.append({**original, "comparison":comparison,
                "rounding_diagnostics":_rounding_diagnostics(values, close, original["provider_adjusted_close"]),
                "stored_minus_candidate_usd":[v-close for v in values],
                "original_price_semantics_verified":False, "resolution_authorized":False})
        different = [name for name in VALUE_FIELDS if len({o[name] for o in observations}) > 1]
        state = ("NO_RESEARCH_OBSERVATION" if not observations else "SINGLE_RESEARCH_OBSERVATION" if len(observations)==1
                 else "MULTIPLE_DIFFERING_OBSERVATIONS" if different else "MULTIPLE_EQUAL_OBSERVATIONS")
        evidence_counts[state] += 1
        differing_sessions += bool(different)
        if stored["state"] == "MISSING_STORED_DATE":
            covered_gaps += bool(observations); uncovered_gaps += not observations
        sessions.append({"session":stored["session"], "stored_state":stored["state"],
            "stored_row_ids":stored["stored_row_ids"], "stored_values":stored["stored_values"],
            "evidence_state":state, "evidence_label":EVIDENCE_STATES[state], "observations":observations,
            "differing_fields":different, "resolution_authorized":False, "winner_selected":False})
    schema_available = p["state"] != "UNAVAILABLE_PRICE_SCHEMA"
    window = {s["session"] for s in sessions}
    summary = {"stored_snapshot_summary":{k:p["summary"][k] for k in ("captured_rows", "row_classifications", "window_sessions", "price_states")}, "sources":len(validated),
        "research_rows":sum(len(rows) for _, rows in validated), "unique_research_sessions":len(by_session),
        "research_sessions_in_snapshot_window":len(set(by_session)&window) if schema_available else None,
        "research_sessions_outside_snapshot_window":len(set(by_session)-window) if schema_available else None,
        "evidence_states":dict(sorted(evidence_counts.items())) if schema_available else None,
        "missing_stored_sessions_with_research":covered_gaps if schema_available else None,
        "missing_stored_sessions_without_research":uncovered_gaps if schema_available else None,
        "sessions_with_differing_research_values":differing_sessions if schema_available else None}
    payload = {"contract":CONTRACT, "state":p["state"], "scope":"OFFLINE_MULTI_RECEIPT_SNAPSHOT_COMPARISON",
        "snapshot_at":snapshot_at, "evidence_read_at":evidence_read_at, "source_sha256":p["source_sha256"],
        "stored_review_sha256":baseline["sha256"], "window_start":p["window_start"],
        "latest_completed_session":p["latest_completed_session"], "sources":[m for m,_ in validated],
        "packets_sha256":digest(sorted(packets,key=lambda x:digest(x))), "summary":summary,
        "price_rows":p["price_rows"], "sessions":sessions, "delivery":p["delivery"],
        "clock_policy":"FIXED_SNAPSHOT_SEPARATE_RESEARCH_READ_CLOCK_NO_VINTAGE_INFERENCE",
        "freshness_policy_status":"UNSET", "freshness_permission_granted":False,
        "source_authenticity_certified":False, "historical_public_availability_certified":False,
        "price_repair_authorized":False, "backfill_authorized":False, "winner_selected":False,
        "production_connected":False, "execution_authority":False, "db_writes":False, "external_network_used":False}
    return {"payload":payload, "sha256":digest(payload)}
