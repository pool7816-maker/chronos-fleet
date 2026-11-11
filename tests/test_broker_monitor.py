"""Operational checks use synthetic, pinned receipts without reading broker rows."""
from datetime import datetime, timedelta
import json

import pytest

import broker_collection_state as collection
from broker_collection_execution import execute_plan
from broker_collection_plan import CHECKPOINT, KST
import broker_monitor
import broker_review_store
from research_observations import digest


YESTERDAY = datetime(2026, 10, 24, 10, 20, tzinfo=KST)
BEFORE_DUE = datetime(2026, 10, 25, 10, 34, 59, tzinfo=KST)
DUE = BEFORE_DUE + timedelta(seconds=1)
TASK = {"present": True, "bound": True, "state": "Ready", "last_result": 0, "last_run_at": None}


def _write(path, value):
    raw = (json.dumps(value, sort_keys=True) + "\n").encode()
    path.write_bytes(raw)
    return collection._hash(raw)


@pytest.fixture
def private(tmp_path, monkeypatch):
    root, evidence = tmp_path / "state", tmp_path / "evidence"
    root.mkdir()
    evidence.mkdir()
    monkeypatch.setattr(collection, "_acl", lambda *a, **k: None)
    monkeypatch.setattr(broker_review_store, "_acl", lambda *a, **k: None)
    requests = []
    for resource in ("meritz.transactions", "toss.fx", "meritz.cash", "toss.cash"):
        scope = {"resource": resource, "account_scope_sha256": "a" * 64, "source_sha256": "b" * 64}
        checkpoint = None
        if not resource.endswith(".cash"):
            checkpoint = {"contract": CHECKPOINT, "scope": scope, "coverage_start": "2026-10-01",
                          "last_covered_day": "2026-10-20", "evidence_sha256": "c" * 64,
                          "previous_checkpoint_sha256": None, "plan_sha256": None, "completion_sha256": None}
        requests.append({"scope": scope, "checkpoint": checkpoint,
                         "expected_checkpoint_sha256": None if checkpoint is None else digest(checkpoint)})
    seed_pin = _write(root / "seed.json", {"contract": collection.SEED_CONTRACT, "requests": requests,
                                          "credential_envelope_sha256": "d" * 64})
    return root, evidence, seed_pin


def _run(private, *, name="run1", planned=YESTERDAY, outcomes=None, days=7, selected=None):
    root, evidence, seed_pin = private
    prior = collection.load_state(root / "seed.json", seed_pin, state_root=root, evidence_root=evidence)
    folder = evidence / name
    folder.mkdir()
    index = 0

    def fetch(window):
        resource = window["scope"]["resource"]
        return {"window": window, "status": (outcomes or {}).get(resource, "COMPLETE"), "result": {}}

    def save(window, reply):
        nonlocal index
        index += 1
        return _write(folder / f"window_{index:02d}.json", {"scope_window": window, "source_reply": reply,
            "run_id": name, "private_test_marker": "PRIVATE_VALUE_NEVER_IN_DIAGNOSTICS"})

    result = execute_plan(prior.requests, now=planned, fetch=fetch, store=save,
                          max_window_days=days, catchup_scopes=selected)
    result.update(seed_sha256=seed_pin, prior_pointer_sha256=prior.pointer_sha256,
                  finished_at=(planned + timedelta(seconds=15)).isoformat())
    _write(folder / collection.RESULT_NAME, result)
    if prior.pointer_raw is not None:
        (folder / collection.PREVIOUS_NAME).write_bytes(prior.pointer_raw)
    files = {path.name: {"bytes": path.stat().st_size, "sha256": collection._hash(path.read_bytes())}
             for path in folder.iterdir()}
    pin = _write(folder / collection.MANIFEST_NAME, {"contract": collection.MANIFEST_CONTRACT,
                  "seed_sha256": seed_pin, "financial_import_allowed": False, "files": files})
    _write(root / collection.POINTER_NAME, {"seed_sha256": seed_pin, "run_folder": name, "manifest_sha256": pin})
    return folder, pin


def _check(private, now, task=TASK):
    return broker_monitor.observe_broker(state_root=private[0], evidence_root=private[1], now=now, task=task)


def test_previous_success_is_healthy_until_kst_grace_expires(private):
    _run(private)
    assert _check(private, BEFORE_DUE) == {}
    assert _check(private, DUE) == {
        "BROKER_COLLECTION_STALE": "warning", "BROKER_MERITZ_HISTORY_GAP": "warning",
        "BROKER_TOSS_HISTORY_GAP": "warning",
    }


def test_never_run_or_uninstalled_is_not_today_stale_before_due(private):
    task = {**TASK, "last_result": 267011}
    assert _check(private, BEFORE_DUE, task) == {}
    assert _check(private, DUE, task)["BROKER_COLLECTION_STALE"] == "warning"
    assert broker_monitor.observe_broker(state_root=private[0] / "uninstalled", now=DUE,
                                         task={"present": False}) == {}


def test_provider_partial_reports_only_its_failure_and_gap(private):
    _run(private, planned=DUE - timedelta(minutes=10), outcomes={"toss.fx": "PARTIAL"})
    assert _check(private, BEFORE_DUE) == {"BROKER_TOSS_COLLECTION_INCOMPLETE": "warning",
                                          "BROKER_TOSS_HISTORY_GAP": "warning"}
    assert _check(private, DUE) == {"BROKER_TOSS_COLLECTION_INCOMPLETE": "warning",
                                   "BROKER_TOSS_HISTORY_GAP": "warning"}


def test_inflight_publication_grace_has_a_finite_bound(private, monkeypatch):
    _run(private, planned=DUE - timedelta(minutes=3))
    monkeypatch.setattr(broker_monitor, "load_published", lambda **kw: (
        {"seed_sha256": private[2]}, {"published_at": YESTERDAY.isoformat()}, False))
    task = {**TASK, "state": "Running", "last_result": 267009,
            "last_run_at": "2026-10-25T10:32:00.0000000+09:00"}
    assert _check(private, DUE, task) == {}
    assert _check(private, DUE + timedelta(minutes=9), task) == {"BROKER_REVIEW_STALE": "warning"}
    assert _check(private, DUE, {**TASK, "last_result": 1}) == {
        "BROKER_TASK_FAILED": "critical", "BROKER_REVIEW_STALE": "warning",
    }


def test_forged_or_unreadable_receipts_and_publication_are_not_healthy(private, monkeypatch):
    folder, _ = _run(private)
    monkeypatch.setattr(broker_monitor, "load_published", lambda **kw: (
        {"seed_sha256": "e" * 64}, {"published_at": YESTERDAY.isoformat()}, True))
    assert _check(private, BEFORE_DUE) == {"BROKER_REVIEW_UNVERIFIED": "critical"}
    (folder / collection.RESULT_NAME).write_text("PRIVATE_VALUE_NEVER_IN_DIAGNOSTICS", encoding="utf-8")
    assert _check(private, BEFORE_DUE) == {"BROKER_COLLECTION_UNVERIFIED": "critical"}
    (private[0] / collection.POINTER_NAME).write_bytes(b'{"run_folder":"../../PRIVATE"}')
    assert _check(private, DUE) == {"BROKER_COLLECTION_UNVERIFIED": "critical"}


def test_monitor_checks_bound_metadata_without_reading_financial_members(private, monkeypatch):
    folder, pin = _run(private)
    original = collection._read_bound

    def metadata(path, **kwargs):
        assert not path.name.startswith("window_")
        return original(path, **kwargs)

    monkeypatch.setattr(collection, "_read_bound", metadata)
    assert _check(private, BEFORE_DUE) == {}
    monkeypatch.setattr(collection, "_read_bound", original)
    (folder / "window_01.json").write_text("{}", encoding="ascii")
    with pytest.raises(collection.CollectionStateError, match="COLLECTION_FILE_PIN"):
        collection._bundle(folder, private[1], pin, private[2])


def test_selected_followup_does_not_hide_other_provider_result(private):
    planned = DUE - timedelta(minutes=9)
    _run(private, planned=planned, days=1, outcomes={"meritz.cash": "FAILED"})
    scopes = collection.load_state(private[0] / "seed.json", private[2], state_root=private[0],
                                   evidence_root=private[1]).requests
    scope = next(row["scope"] for row in scopes if row["scope"]["resource"] == "toss.fx")
    _run(private, name="run2", planned=planned + timedelta(minutes=1), days=1,
         selected=frozenset({digest(scope)}))
    assert _check(private, DUE) == {"BROKER_MERITZ_COLLECTION_INCOMPLETE": "warning",
                                   "BROKER_MERITZ_HISTORY_GAP": "warning", "BROKER_TOSS_HISTORY_GAP": "warning"}


@pytest.mark.parametrize('ledger,failed,unknown,code',[
    ('ADMISSION_PENDING',0,0,'BROKER_LEDGER_PENDING'),
    ('REVIEW_REQUIRED',0,0,'BROKER_LEDGER_REVIEW_REQUIRED'),
    ('COMPLETE',1,0,'BROKER_INTRADAY_INCOMPLETE'),
    ('COMPLETE',0,1,'BROKER_UNCLASSIFIED_ACTIVITY')])
def test_successful_source_collection_does_not_hide_financial_or_new_type_exceptions(private,ledger,failed,unknown,code):
    from broker_pipeline_status import CONTRACT,NAME
    _run(private)
    root=private[0]
    value={'contract':CONTRACT,'collection_pointer_sha256':collection._hash(collection._read_pointer(root)),
           'finished_at':YESTERDAY.isoformat(),'collection':'COMPLETE','publication':'PUBLISHED','ledger':ledger,
           'intraday_attempted':6,'intraday_failed':failed,'needs_review':0,'unknown_rows':unknown}
    _write(root/NAME,value)
    assert _check(private,BEFORE_DUE)=={code:'warning'}
