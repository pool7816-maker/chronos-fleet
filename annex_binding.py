"""Read-only temporary shadow provenance, independent from production direction.

This reference is not an execution gate or an authenticated live state. Its
status may only describe verified temporary journal/source parity at read time.
"""
from copy import deepcopy
import re
from research_observations import ResearchError, digest, instant, keys
import annex_journal as journal
import annex_journal_schema as schema
import annex_sources as sources

CONTRACT = "chronos.annex_shadow_reference.v1"
STATES = ("EMPTY", "MATCH", "BLOCKED_DATA", "SOURCE_CHANGED")
FIELDS = ("contract", "scope", "state", "read_at", "checkpoint_sha256", "rules_sha256", "batch_sha256",
          "source_sha256", "sequence", "checkpoint_at", "producer_sha256", "execution_authority",
          "production_connected", "production_state_alignment_certified")


def validate_reference(reference):
    keys(reference, FIELDS)
    if (reference["contract"] != CONTRACT or reference["scope"] != "TEMP_SHADOW_REFERENCE_ONLY"
            or reference["state"] not in STATES or any(reference[k] is not False for k in
            ("execution_authority", "production_connected", "production_state_alignment_certified"))):
        raise ResearchError("ANNEX_REFERENCE_CONTRACT")
    at = instant(reference["read_at"])
    hashes = ("checkpoint_sha256", "rules_sha256", "batch_sha256", "source_sha256", "producer_sha256")
    if reference["state"] == "EMPTY":
        if any(reference[k] is not None for k in (*hashes, "sequence", "checkpoint_at")):
            raise ResearchError("ANNEX_EMPTY_REFERENCE")
    else:
        if any(not isinstance(reference[k], str) or not re.fullmatch("[0-9a-f]{64}", reference[k]) for k in hashes):
            raise ResearchError("ANNEX_REFERENCE_HASH")
        if type(reference["sequence"]) is not int or not 1 <= reference["sequence"] <= journal.MAX_CHECKPOINTS:
            raise ResearchError("ANNEX_REFERENCE_SEQUENCE")
        if instant(reference["checkpoint_at"]) > at:
            raise ResearchError("ANNEX_REFERENCE_FUTURE")
    return reference


def capture_reference(con, read_at):
    """Explicit existing transaction; absent schema adds no packet field or writes."""
    if not con.in_transaction:
        raise ResearchError("ANNEX_REFERENCE_TRANSACTION_REQUIRED")
    if not schema.installed(con):
        return None
    head = journal.read_head(con)
    result = dict.fromkeys(FIELDS)
    result.update(contract=CONTRACT, scope="TEMP_SHADOW_REFERENCE_ONLY", state="EMPTY", read_at=read_at,
                  execution_authority=False, production_connected=False, production_state_alignment_certified=False)
    if head:
        c, b = head["checkpoint"], head["batch"]
        p = c["payload"]
        if instant(p["decision_at"]) > instant(read_at):
            raise ResearchError("ANNEX_REFERENCE_FUTURE")
        raw = sources.capture_raw(con, read_at)
        current = sources.derive(raw, read_at, b["payload"]["weekly_age_limits"])["snapshot"]
        comparable = ("quality", "measurements", "price_layer")
        same = digest(raw) == p["source_sha256"] and all(current[k] == b["payload"]["snapshot"][k] for k in comparable)
        result.update(state=("SOURCE_CHANGED" if not same else "BLOCKED_DATA" if p["market_state"] == "BLOCKED_DATA" else "MATCH"),
                      checkpoint_sha256=c["sha256"], rules_sha256=p["rules_sha256"], batch_sha256=b["sha256"],
                      source_sha256=p["source_sha256"], sequence=p["sequence"], checkpoint_at=p["decision_at"],
                      producer_sha256=digest(b["payload"]["producer_identity"]))
    return deepcopy(validate_reference(result))


def attach_to_planning(planning, reference):
    """Preserve all existing calculation/gate values, add only explicit provenance."""
    result = deepcopy(planning)
    if reference is not None:
        result["annex_shadow"] = deepcopy(validate_reference(reference))
    return result
