"""Bounded, compact v10 shadow provenance. Never changes execution authority."""
from copy import deepcopy
import re
import sqlite3
import time

import annex_history as history
import annex_history_schema as schema
import annex_sources as sources
from research_observations import ResearchError, digest, instant, keys

CONTRACT = "chronos.annex_shadow_reference.v2"
SCOPE = "LONG_SHADOW_REFERENCE_ONLY"
FIELDS = ("contract", "scope", "state", "read_at", "checkpoint_sha256", "rules_sha256", "batch_sha256",
          "source_sha256", "sequence", "checkpoint_at", "producer_sha256", "execution_authority",
          "production_connected", "production_state_alignment_certified", "audit_sha256", "history_authenticated", "reason_code")
STATES = ("EMPTY", "MATCH", "BLOCKED_DATA", "SOURCE_CHANGED", "UNAVAILABLE")
REASONS = ("AUDIT_BUDGET_EXCEEDED", "AUDIT_OR_SOURCE_INVALID", "CHECKPOINT_FROM_FUTURE", "SHADOW_INPUTS_BLOCKED", "CURRENT_SOURCE_DIFFERS")
HASHES = ("checkpoint_sha256", "rules_sha256", "batch_sha256", "source_sha256", "producer_sha256", "audit_sha256")


def validate_reference(ref):
    keys(ref, FIELDS)
    if (ref["contract"] != CONTRACT or ref["scope"] != SCOPE or ref["state"] not in STATES
            or any(ref[k] is not False for k in ("execution_authority", "production_connected",
                      "production_state_alignment_certified", "history_authenticated"))):
        raise ResearchError("ANNEX_LONG_REFERENCE_CONTRACT")
    at = instant(ref["read_at"])
    if ref["state"] in ("EMPTY", "UNAVAILABLE"):
        if any(ref[k] is not None for k in (*HASHES, "sequence", "checkpoint_at")):
            raise ResearchError("ANNEX_LONG_REFERENCE_UNVERIFIED_HEAD")
    else:
        if any(not isinstance(ref[k], str) or not re.fullmatch("[0-9a-f]{64}", ref[k]) for k in HASHES):
            raise ResearchError("ANNEX_LONG_REFERENCE_HASH")
        if type(ref["sequence"]) is not int or not 1 <= ref["sequence"] <= schema.MAX_CHECKPOINTS:
            raise ResearchError("ANNEX_LONG_REFERENCE_SEQUENCE")
        if instant(ref["checkpoint_at"]) > at:
            raise ResearchError("ANNEX_LONG_REFERENCE_FUTURE")
    expected = {"EMPTY":None,"MATCH":None,"BLOCKED_DATA":"SHADOW_INPUTS_BLOCKED","SOURCE_CHANGED":"CURRENT_SOURCE_DIFFERS"}
    if (ref["state"] == "UNAVAILABLE" and ref["reason_code"] not in REASONS[:3]
            or ref["state"] in expected and ref["reason_code"] != expected[ref["state"]]):
        raise ResearchError("ANNEX_LONG_REFERENCE_REASON")
    return ref


def unavailable_reference(read_at, reason_code):
    ref = {**dict.fromkeys(FIELDS), "contract":CONTRACT,"scope":SCOPE,"state":"UNAVAILABLE","read_at":read_at,
           "execution_authority":False,"production_connected":False,"production_state_alignment_certified":False,
           "history_authenticated":False,"reason_code":reason_code}
    return validate_reference(ref)


def capture_reference(con, read_at, *, pin=None, budget_seconds=2.0):
    if not con.in_transaction:
        raise ResearchError("ANNEX_REFERENCE_TRANSACTION_REQUIRED")
    instant(read_at)
    result = dict.fromkeys(FIELDS)
    result.update(contract=CONTRACT,scope=SCOPE,state="EMPTY",read_at=read_at,
                  execution_authority=False,production_connected=False,
                  production_state_alignment_certified=False,history_authenticated=False)
    deadline = time.monotonic()+budget_seconds
    try:
        # The owner snapshot/authorizer remains active. Only historical payload
        # logging is replaced by an explicit full-replay digest attestation.
        from decision_snapshot import verified_history_reader, record_verified_history
        with verified_history_reader(con) as reader:
            audited = history.audit(reader,pin,deadline=deadline)
        if not audited["checkpoint"]:
            return validate_reference(result)
        c,b = audited["checkpoint"],audited["batch"]
        p = c["payload"]
        if instant(p["decision_at"]) > instant(read_at):
            raise ResearchError("CHECKPOINT_FROM_FUTURE")
        raw = sources.capture_raw(con,read_at)
        current = sources.derive(raw,read_at,b["payload"]["weekly_age_limits"])["snapshot"]
        history.check_deadline(deadline)
        same = digest(raw)==p["source_sha256"] and all(current[k]==b["payload"]["snapshot"][k]
                                                      for k in ("quality","measurements","price_layer"))
        state = "SOURCE_CHANGED" if not same else "BLOCKED_DATA" if p["market_state"]=="BLOCKED_DATA" else "MATCH"
        result.update(state=state,checkpoint_sha256=c["sha256"],rules_sha256=p["rules_sha256"],
                      batch_sha256=b["sha256"],source_sha256=p["source_sha256"],sequence=p["sequence"],
                      checkpoint_at=p["decision_at"],producer_sha256=digest(b["payload"]["producer_identity"]),
                      audit_sha256=audited["receipt"]["sha256"],
                      reason_code={"MATCH":None,"BLOCKED_DATA":"SHADOW_INPUTS_BLOCKED","SOURCE_CHANGED":"CURRENT_SOURCE_DIFFERS"}[state])
        record_verified_history(con,audited["receipt"])
    except (ResearchError,ValueError,TypeError,KeyError,sqlite3.Error) as exc:
        reason = "AUDIT_BUDGET_EXCEEDED" if "BUDGET" in str(exc) else "CHECKPOINT_FROM_FUTURE" if "CHECKPOINT_FROM_FUTURE" in str(exc) else "AUDIT_OR_SOURCE_INVALID"
        result = unavailable_reference(read_at,reason)
    return deepcopy(validate_reference(result))
