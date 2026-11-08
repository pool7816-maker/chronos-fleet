"""Execute a bounded broker plan through caller-supplied fetch and evidence callbacks.

The caller verifies provider scope and coverage, reads back a fresh immutable
evidence artifact for each window, and persists any new checkpoints with CAS.
This module keeps raw results within the fetch/store boundary.
"""
from collections import Counter
from copy import deepcopy
import re

from broker_collection_plan import (
    COMPLETION,
    MAX_WINDOW_DAYS,
    MAX_WINDOWS_PER_RUN,
    BrokerCollectionPlanError,
    advance_checkpoint,
    build_plan,
)
from research_observations import digest


def _matches_window(value, expected):
    return (type(value) is dict and type(value.get("scope")) is dict
            and value == expected)


def _read_window(window, fetch, store):
    outcome = {"window": window, "status": "FAILED", "source_status": None,
               "reason_codes": [], "evidence_sha256": None, "checkpoint_advanced": False}
    reasons = outcome["reason_codes"]
    try:
        reply = fetch(deepcopy(window))
    except Exception:
        reasons.append("FETCH_FAILED")
    else:
        if (type(reply) is not dict or set(reply) != {"status", "window", "result"}
                or type(reply["status"]) is not str
                or reply["status"] not in ("COMPLETE", "PARTIAL", "FAILED")):
            reasons.append("FETCH_CONTRACT")
        elif not _matches_window(reply["window"], window):
            reasons.append("FETCH_WINDOW_MISMATCH")
        else:
            outcome["source_status"] = reply["status"]

    status = outcome["source_status"] or "FAILED"
    result = reply["result"] if outcome["source_status"] is not None else {
        "reason_code": reasons[0],
    }
    if status != "COMPLETE" and outcome["source_status"] is not None:
        reasons.append("SOURCE_PARTIAL" if status == "PARTIAL" else "SOURCE_FAILED")

    store_window = deepcopy(window)
    store_reply = {"status": status, "window": deepcopy(window), "result": result}
    try:
        evidence_sha = store(store_window, store_reply)
    except Exception:
        reasons.append("STORE_FAILED")
        return outcome
    if (type(evidence_sha) is not str or not re.fullmatch(r"[0-9a-f]{64}", evidence_sha)
            or not _matches_window(store_window, window)
            or not _matches_window(store_reply.get("window"), window)
            or store_reply.get("status") != status):
        reasons.append("STORE_EVIDENCE_INVALID")
        return outcome

    outcome["status"] = status
    outcome["evidence_sha256"] = evidence_sha
    return outcome


def execute_plan(requests, *, now, fetch, store, max_windows=MAX_WINDOWS_PER_RUN,
                 max_window_days=MAX_WINDOW_DAYS, catchup_scopes=None):
    """Execute one query per planned scope, in plan order.

    `fetch(window)` returns the exact window, COMPLETE/PARTIAL/FAILED status, and
    private result. COMPLETE must reflect verified coverage of the resource
    window, not just a successful request. `store(window, reply)` verifies and
    returns a fresh SHA-256 of the immutable, window-bound evidence. It receives
    a safe FAILED reply if fetch raised or returned an invalid response.
    Returned next_requests are proposals based on the supplied checkpoint pins.
    The receipt clock is the caller's run clock, with source event times kept
    in the private evidence. This function performs no persistence on its own.
    """
    if not callable(fetch) or not callable(store):
        raise BrokerCollectionPlanError("EXECUTION_CALLBACK")
    plan = build_plan(requests, now=now, max_windows=max_windows,
                      max_window_days=max_window_days, catchup_scopes=catchup_scopes)
    plan_sha = digest(plan)
    next_requests = deepcopy(list(requests))
    indexed = {digest(request["scope"]): request for request in next_requests}
    previous_evidence = {request["checkpoint"]["evidence_sha256"] for request in next_requests
                         if request["checkpoint"] is not None}
    outcomes = [_read_window(window, fetch, store) for window in plan["windows"]]
    evidence_counts = Counter(outcome["evidence_sha256"] for outcome in outcomes)

    for outcome in outcomes:
        evidence_sha = outcome["evidence_sha256"]
        if evidence_sha is not None and (evidence_counts[evidence_sha] != 1
                                         or evidence_sha in previous_evidence):
            outcome.update(status="FAILED", evidence_sha256=None)
            outcome["reason_codes"].append("STORE_EVIDENCE_REUSED")
        window = outcome["window"]
        if outcome["status"] != "COMPLETE" or window["mode"] == "SNAPSHOT":
            continue

        request = indexed[digest(window["scope"])]
        completion = {field: window[field] for field in (
            "scope", "date_basis", "from_day", "to_day", "previous_checkpoint_sha256",
        )}
        completion.update(contract=COMPLETION, status="COMPLETE",
                          completed_at=plan["planned_at"], evidence_sha256=evidence_sha,
                          plan_sha256=plan_sha)
        try:
            checkpoint = advance_checkpoint(
                request["checkpoint"], expected_checkpoint_sha256=request["expected_checkpoint_sha256"],
                plan=plan, expected_plan_sha256=plan_sha, completion=completion,
                expected_completion_sha256=digest(completion),
            )
        except BrokerCollectionPlanError:
            outcome["status"] = "FAILED"
            outcome["reason_codes"].append("CHECKPOINT_REJECTED")
            continue
        if checkpoint != request["checkpoint"]:
            request.update(checkpoint=checkpoint, expected_checkpoint_sha256=digest(checkpoint))
            outcome["checkpoint_advanced"] = True

    return {"plan": plan, "plan_sha256": plan_sha, "outcomes": outcomes,
            "next_requests": next_requests, "financial_import_allowed": False, "db_writes": False}
