"""Read-only shadow provenance, independent from production direction.

Prefer the verified v10 long history, retain isolated temporary compatibility.
These references never confer execution authority or authenticate live state.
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
    if isinstance(reference, dict) and reference.get("contract") == "chronos.annex_shadow_reference.v2":
        from annex_long_binding import validate_reference as validate_long
        return validate_long(reference)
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
    import annex_history_schema as long_schema
    long_tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'annex_shadow_%'")}
    # The old prototype is retained for explicit isolated legacy tests. An
    # existing v10 history always takes precedence and never falls back on error.
    if long_tables and (not schema.installed(con) or long_tables != set(long_schema.TABLES)
                        or con.execute("SELECT 1 FROM annex_shadow_head LIMIT 1").fetchone()
                        or con.execute("SELECT 1 FROM annex_shadow_checkpoint LIMIT 1").fetchone()):
        from annex_long_binding import capture_reference as capture_long
        return capture_long(con, read_at)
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


def attach_available_to_planning(planning):
    """Default read-only consumer, including v9 absence. No page-load mutation."""
    from decision_snapshot import active_connection
    # Evidence owns a recording cutoff and attaches explicitly in that snapshot.
    if active_connection() is not None:
        return planning
    from database import require_database_path, DatabaseResolutionError
    from pathlib import Path
    import sqlite3
    con = None
    try:
        con = sqlite3.connect(Path(require_database_path()).resolve(strict=True).as_uri()+"?mode=ro",uri=True,timeout=.25)
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        return attach_to_planning(planning,capture_reference(con,planning["built_at"]))
    except (sqlite3.Error, OSError, DatabaseResolutionError):
        from annex_long_binding import unavailable_reference
        return attach_to_planning(planning,unavailable_reference(planning["built_at"],"AUDIT_OR_SOURCE_INVALID"))
    finally:
        if con is not None:
            con.rollback();con.close()
