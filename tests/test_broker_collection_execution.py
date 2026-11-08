from copy import deepcopy
from datetime import datetime, timezone

import pytest

from broker_collection_execution import execute_plan
from broker_collection_plan import CHECKPOINT, BrokerCollectionPlanError
from research_observations import digest


NOW = datetime(2026, 11, 8, 4, tzinfo=timezone.utc)
PRIVATE = "private broker evidence"


def _request(resource="meritz.transactions", last="2026-11-06", *, seed=True, account="a"):
    scope = {"resource": resource, "account_scope_sha256": account * 64, "source_sha256": "c" * 64}
    checkpoint = None
    if seed:
        checkpoint = {
            "contract": CHECKPOINT, "scope": scope.copy(), "coverage_start": "2021-11-08",
            "last_covered_day": last, "evidence_sha256": "f" * 64,
            "previous_checkpoint_sha256": None, "plan_sha256": None, "completion_sha256": None,
        }
    return {"scope": scope, "checkpoint": checkpoint,
            "expected_checkpoint_sha256": None if checkpoint is None else digest(checkpoint)}


def _reply(window, status="COMPLETE"):
    return {"status": status, "window": window, "result": {"raw": PRIVATE}}


def _store(window, reply):
    assert window == reply["window"]
    return digest({"query": window, "evidence": reply})


def _run(requests, fetch=_reply, store=_store, **kwargs):
    return execute_plan(requests, now=NOW, fetch=fetch, store=store, **kwargs)


def test_partial_window_keeps_its_checkpoint_and_other_window_advances():
    requests = [_request(), _request("toss.transactions")]
    original = deepcopy(requests)
    store_calls = []

    def fetch(window):
        return _reply(window, "PARTIAL" if window["scope"]["resource"] == "meritz.transactions"
                      else "COMPLETE")

    def store(window, reply):
        store_calls.append((window["scope"]["resource"], reply["status"], reply["result"]))
        return _store(window, reply)

    run = _run(requests, fetch=fetch, store=store)
    partial, complete = run["outcomes"]
    assert partial["status"] == partial["source_status"] == "PARTIAL"
    assert partial["reason_codes"] == ["SOURCE_PARTIAL"]
    assert partial["evidence_sha256"] and not partial["checkpoint_advanced"]
    assert run["next_requests"][0] == requests[0]
    next_toss = run["next_requests"][1]
    assert complete["status"] == "COMPLETE" and complete["checkpoint_advanced"]
    assert next_toss["checkpoint"]["last_covered_day"] == "2026-11-07"
    assert next_toss["checkpoint"]["plan_sha256"] == run["plan_sha256"] == digest(run["plan"])
    assert next_toss["checkpoint"]["evidence_sha256"] == complete["evidence_sha256"]
    assert next_toss["expected_checkpoint_sha256"] == digest(next_toss["checkpoint"])
    assert requests == original
    assert store_calls == [
        ("meritz.transactions", "PARTIAL", {"raw": PRIVATE}),
        ("toss.transactions", "COMPLETE", {"raw": PRIVATE}),
    ]
    assert PRIVATE not in repr(run)
    assert run["financial_import_allowed"] is run["db_writes"] is False


def test_no_gap_and_snapshot_store_separate_evidence_without_checkpoint_movement():
    requests = [_request("toss.cash", seed=False), _request(last="2026-11-07")]
    run = _run(requests)
    overlap, snapshot = run["outcomes"]
    assert overlap["window"]["mode"] == "OVERLAP" and snapshot["window"]["mode"] == "SNAPSHOT"
    assert overlap["status"] == snapshot["status"] == "COMPLETE"
    assert overlap["evidence_sha256"] != snapshot["evidence_sha256"]
    assert not overlap["checkpoint_advanced"] and not snapshot["checkpoint_advanced"]
    assert run["next_requests"] == requests
    assert run["next_requests"][0]["checkpoint"] is None


def test_stale_reply_window_archives_failure_without_private_or_checkpoint():
    request = _request()
    seen = []

    def fetch(window):
        window["previous_checkpoint_sha256"] = "0" * 64
        return _reply(window)

    def store(window, reply):
        seen.append(reply)
        return _store(window, reply)

    run = _run([request], fetch, store)
    [outcome] = run["outcomes"]
    assert outcome["reason_codes"] == ["FETCH_WINDOW_MISMATCH"]
    assert outcome["status"] == "FAILED" and outcome["source_status"] is None
    assert outcome["evidence_sha256"] and not outcome["checkpoint_advanced"]
    assert seen == [{"status": "FAILED", "window": run["plan"]["windows"][0],
                     "result": {"reason_code": "FETCH_WINDOW_MISMATCH"}}]
    assert run["next_requests"] == [request]


def test_callback_exception_fails_one_window_and_follows_plan_order():
    requests = [_request("toss.fx"), _request(), _request("meritz.fx")]
    fetched, stored = [], []

    def fetch(window):
        resource = window["scope"]["resource"]
        fetched.append(resource)
        if resource == "meritz.fx":
            raise RuntimeError(PRIVATE)
        return _reply(window)

    def store(window, reply):
        resource = window["scope"]["resource"]
        stored.append(resource)
        if resource == "meritz.transactions":
            raise RuntimeError(PRIVATE)
        return _store(window, reply)

    run = _run(requests, fetch, store)
    assert fetched == stored == ["meritz.fx", "meritz.transactions", "toss.fx"]
    assert [outcome["reason_codes"] for outcome in run["outcomes"]] == [
        ["FETCH_FAILED"], ["STORE_FAILED"], [],
    ]
    assert run["next_requests"][0]["checkpoint"]["last_covered_day"] == "2026-11-07"
    assert run["next_requests"][1:] == requests[1:]
    assert PRIVATE not in repr(run)


def test_duplicate_requests_reject_before_callbacks():
    request = _request()
    calls = []

    def callback(*args):
        calls.append(args)

    with pytest.raises(BrokerCollectionPlanError, match="DUPLICATE_SCOPE"):
        _run([request, request], callback, callback)
    assert calls == []


def test_duplicate_artifact_pins_hold_both_windows_and_other_scope_continues():
    requests = [_request(), _request("meritz.fx"), _request("toss.transactions")]

    def store(window, reply):
        return "e" * 64 if window["scope"]["resource"].startswith("meritz.") else _store(window, reply)

    run = _run(requests, store=store)
    for outcome in run["outcomes"][:2]:
        assert outcome["reason_codes"] == ["STORE_EVIDENCE_REUSED"]
        assert outcome["status"] == "FAILED" and outcome["evidence_sha256"] is None
        assert not outcome["checkpoint_advanced"]
    assert run["next_requests"][:2] == requests[:2]
    assert run["outcomes"][2]["checkpoint_advanced"]


def test_stale_artifact_pin_cannot_advance_coverage():
    request = _request()
    run = _run([request], store=lambda *args: request["checkpoint"]["evidence_sha256"])
    assert run["next_requests"] == [request]
    assert run["outcomes"][0]["reason_codes"] == ["STORE_EVIDENCE_REUSED"]


@pytest.mark.parametrize("status", ["FAILED", "PARTIAL"])
def test_store_failure_preserves_noncomplete_status_as_source_diagnostic(status):
    request = _request()
    run = _run([request], fetch=lambda window: _reply(window, status), store=lambda *args: None)
    [outcome] = run["outcomes"]
    assert outcome["status"] == "FAILED" and outcome["source_status"] == status
    assert outcome["reason_codes"] == [f"SOURCE_{status}", "STORE_EVIDENCE_INVALID"]
    assert run["next_requests"] == [request]


def test_store_window_mutation_is_rejected_and_does_not_change_plan():
    request = _request()

    def store(window, reply):
        pin = _store(window, reply)
        reply["window"]["scope"]["source_sha256"] = "d" * 64
        return pin

    run = _run([request], store=store)
    assert run["outcomes"][0]["reason_codes"] == ["STORE_EVIDENCE_INVALID"]
    assert run["next_requests"] == [request]
    assert run["plan"]["windows"][0]["scope"] == request["scope"]
    assert run["plan_sha256"] == digest(run["plan"])


def test_blocked_scopes_are_not_fetched_or_stored():
    requests = [_request(seed=False), _request("toss.holdings", seed=False),
                _request("toss.cash", seed=False)]
    run = _run(requests, max_windows=1)
    assert len(run["outcomes"]) == 1
    assert [item["reason"] for item in run["plan"]["blocked"]] == [
        "SEED_REQUIRED", "RUN_WINDOW_LIMIT",
    ]
    assert run["next_requests"] == requests
