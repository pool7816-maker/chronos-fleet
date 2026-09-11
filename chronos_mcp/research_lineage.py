"""Bounded explicit company-document checks, not financial/content QA certification."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import re


ROLE_DATES = {
    "CARD_B": ("last_analyzed_at", "analysis_as_of"),
    "CARD_C": ("forecast_as_of",),
    "STATE": ("last_decided_at",),
    "DECISION": ("decision_as_of", "as_of"),
    "QA": ("date", "as_of"),
    "MODEL_REVIEW": ("date",),
    # An event scorecard evaluates an OLD forecast; only resolution is today's date.
    "EVENT": ("resolved_as_of",),
}


def inspect_identity(record, obj: dict, company: str, issue) -> None:
    meta = record.metadata
    from chronos_mcp.research import normalize_company
    ticker = obj.get("ticker")
    if ticker is not None and (not isinstance(ticker, str) or normalize_company(ticker) != company):
        meta["date_conflict"] = True  # existing fail-closed role selection gate
        issue("CONTENT_TICKER_CONFLICT", record.path)
    dates = {}
    fields = ("state_as_of", "analysis_date", "as_of_date", *ROLE_DATES.get(meta["role"], ()))
    for key in fields:
        value = obj.get(key)
        if value is None:
            continue
        try:
            if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T.*)?", value):
                raise ValueError("unsupported date representation")
            if "T" in value:
                stamp = datetime.fromisoformat(value)
                if stamp.tzinfo is None:
                    raise ValueError("explicit timezone required")
                parsed = stamp.astimezone(timezone(timedelta(hours=9))).date().isoformat()
            else:
                parsed = date.fromisoformat(value).isoformat()
        except ValueError:
            meta["date_conflict"] = True
            issue("INVALID_CONTENT_DATE", record.path)
            continue
        dates[key] = parsed
        if meta.get("analysis_date") and parsed != meta["analysis_date"]:
            meta["date_conflict"] = True
            issue("CONTENT_DATE_CONFLICT", record.path)
    meta["content_dates"] = dates
    if meta["role"] == "QA":
        meta["source_qa_status"] = str(obj.get("status") or "UNSET")[:80]
        meta["source_qa_is_self_report"] = True
        if obj.get("status") != "PASS":
            issue("SOURCE_QA_NOT_PASS_OR_UNSET", record.path)


def check_dependencies(current, candidates, objects, load_object, issue, load_bytes):
    """Resolve only explicit known references against already-discovered candidates.

    At most one historical hop, no arbitrary paths/URLs, fuzzy names, inferred hash
    encodings, automatic policy change, or full-bundle VERIFIED claim.
    """
    links, additional = [], []
    current_cards = [r for r in current if r.metadata["role"] == "CARD_C"
                     and r.metadata.get("selection_state") == "LATEST_CANDIDATE"]

    def link(source, field, targets, state, **details):
        entry = {"source_record_id": source.metadata["record_id"], "field": field,
                 "state": state, "target_record_ids": [t.metadata["record_id"] for t in targets], **details}
        links.append(entry)
        if state not in ("RESOLVED_REFERENCE", "MATCH", "RAW_SHA256_MATCH", "DECLARED_LINK_VERIFIED"):
            issue(state, source.path)

    def retain(target):
        if target not in current and target not in additional:
            target.metadata["selection_state"] = "REFERENCED_HISTORY_NOT_LATEST"
            additional.append(target)

    for source in current:
        if source.metadata.get("selection_state") not in ("LATEST_CANDIDATE", "REVIEW_REQUIRED"):
            continue  # compare_previous is history, not a current forecast consumer
        obj = objects.get(source.metadata["record_id"], {})
        if not obj:
            continue
        role = source.metadata["role"]
        handshake = obj.get("history_handshake")
        if isinstance(handshake, dict):
            for field, target_role in (("prior_cardB", "CARD_B"), ("prior_frozen", "CARD_C"), ("prior_decide_state", "STATE")):
                name = handshake.get(field)
                if name is None:
                    continue
                if not isinstance(name, str) or len(name) > 240 or any(c in name for c in ("/", "\\", ":")) or Path(name).name != name:
                    link(source, field, [], "UNSAFE_HISTORY_REFERENCE")
                    continue
                matches = [r for r in candidates if r.path.name == name and r.metadata["role"] == target_role
                           and r.metadata.get("ticker") == source.metadata.get("ticker")]
                if len(matches) != 1:
                    link(source, field, matches, "MISSING_OR_AMBIGUOUS_HISTORY_REFERENCE")
                    continue
                target = matches[0]
                target_obj = load_object(target)
                source_day, target_day = source.metadata.get("analysis_date"), target.metadata.get("analysis_date")
                if not target_obj or target.metadata.get("date_conflict") or not source_day or not target_day or target_day >= source_day:
                    link(source, field, [target], "INVALID_HISTORY_REFERENCE")
                    continue
                retain(target)
                link(source, field, [target], "RESOLVED_REFERENCE", target_sha256=target.sha256,
                     scope="ONE_HOP_EXISTENCE_IDENTITY_DATE_ONLY_NOT_SEMANTIC_QA")
        if role == "CARD_C":
            expected = obj.get("input_cardB_hash")
            if "input_cardB_ref" in obj:
                from company_research_integrity import verify_link
                ref = obj["input_cardB_ref"]
                name = ref.get("filename") if isinstance(ref, dict) else None
                matches = [r for r in candidates if r.metadata["role"] == "CARD_B"
                           and r.metadata.get("ticker") == source.metadata.get("ticker")
                           and r.path.name == name]
                if len(matches) != 1:
                    link(source, "input_cardB_ref", matches, "DECLARED_LINK_TARGET_MISSING_OR_AMBIGUOUS")
                else:
                    target = matches[0]
                    load_object(target)
                    try:
                        if target.metadata.get("date_conflict") or source.metadata.get("date_conflict"):
                            raise ValueError("document identity/date conflict")
                        verification = verify_link(load_bytes(target), obj, target.path.name)
                        if verification["sha256"] != target.sha256:
                            raise ValueError("dependency changed during validation")
                    except (ValueError, OSError, RuntimeError, RecursionError):
                        link(source, "input_cardB_ref", [target], "DECLARED_LINK_INVALID")
                    else:
                        retain(target)
                        link(source, "input_cardB_ref", [target], "DECLARED_LINK_VERIFIED",
                             hash_basis="FILE_BYTES_SHA256", semantic_qa_verified=False,
                             producer_authenticity_verified=False)
            elif expected is None:
                link(source, "input_cardB_hash", [], "CARD_B_HASH_NOT_PROVIDED")
            else:
                day = obj.get("cardB_last_analyzed_at") or source.metadata.get("analysis_date")
                matches = [r for r in candidates if r.metadata["role"] == "CARD_B"
                           and r.metadata.get("ticker") == source.metadata.get("ticker")
                           and r.metadata.get("analysis_date") == day]
                for target in matches:
                    load_object(target)
                exact = [r for r in matches if r.metadata.get("readable") and not r.metadata.get("date_conflict")
                         and isinstance(expected, str) and r.sha256 == expected.lower()]
                if len(exact) == 1:
                    retain(exact[0])
                    link(source, "input_cardB_hash", exact, "RAW_SHA256_MATCH", hash_basis="FILE_BYTES_SHA256")
                else:
                    # The producing tool did not declare its serialization algorithm.
                    # A different digest is NOT proof the user's file is corrupted.
                    link(source, "input_cardB_hash", matches, "CARD_B_HASH_NOT_VERIFIED",
                         hash_basis="RAW_SHA256_ONLY_CHECKED_PRODUCER_ENCODING_UNKNOWN")
        field = {"DECISION": "forecast_id", "STATE": "last_forecast_id", "MODEL_REVIEW": "new_forecast_id"}.get(role)
        if field and obj.get(field) is not None:
            matches = [r for r in current_cards if objects.get(r.metadata["record_id"], {}).get("forecast_id") == obj[field]]
            link(source, field, matches, "MATCH" if len(matches) == 1 else "FORECAST_ID_CONFLICT")
    return {"state": "PARTIAL", "reference_usable": any(r.metadata.get("readable") for r in current), "checks": links,
            "scope": "EXPLICIT_JSON_REFERENCES_ONE_HOP_AND_RAW_SHA256",
            "unverified": ["BRIEF_AND_MANIFEST_SEMANTICS", "PRODUCER_QA_CLAIMS", "TRANSITIVE_DEPENDENCIES", "CLOUD_LATEST"]}, additional
