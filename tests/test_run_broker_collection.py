"""Exercise the bounded runner with synthetic plans and checkpoint transitions."""
from datetime import datetime, timedelta
from contextlib import nullcontext
from pathlib import Path
import pytest

from broker_collection_execution import execute_plan
from broker_collection_plan import CHECKPOINT, KST
from broker_collection_state import CollectionState
from research_observations import digest
import run_broker_collection as runner


NOW = datetime(2026, 11, 8, 10, 20, tzinfo=KST)


def _request(resource, lag=None):
    scope = {"resource": resource, "account_scope_sha256": "a" * 64, "source_sha256": "b" * 64}
    checkpoint = None if lag is None else {
        "contract": CHECKPOINT, "scope": scope, "coverage_start": "2021-01-01",
        "last_covered_day": (NOW.date() - timedelta(days=lag + 1)).isoformat(),
        "evidence_sha256": "c" * 64, "previous_checkpoint_sha256": None,
        "plan_sha256": None, "completion_sha256": None,
    }
    return {"scope": scope, "checkpoint": checkpoint,
            "expected_checkpoint_sha256": None if checkpoint is None else digest(checkpoint)}


def _rounds(monkeypatch, requests, *, failed=(), clock=None):
    state = CollectionState(Path("test-seed.json"), "a" * 64, "b" * 64, requests, None)
    calls = []

    def run_once(previous, lock, *, now, max_window_days, evidence_root, catchup_scopes, deadline, launch):
        nonlocal state
        assert previous == state and now == NOW
        def fetch(window):
            status = "FAILED" if window["scope"]["resource"] in failed else "COMPLETE"
            return {"window": window, "status": status, "result": {}}
        execution = execute_plan(state.requests, now=now, fetch=fetch,
            store=lambda w, r: digest({"window": w, "round": len(calls)}),
            max_window_days=max_window_days, catchup_scopes=catchup_scopes)
        outcomes = execution["outcomes"]
        calls.append([row["window"]["scope"]["resource"] for row in outcomes])
        state = CollectionState(state.seed_path, state.seed_sha256, state.credential_envelope_sha256,
                                execution["next_requests"], None)
        return {"window_count": len(outcomes), "complete_windows": sum(
            row["status"] == "COMPLETE" for row in outcomes), "advanced_checkpoints": sum(
            row["checkpoint_advanced"] for row in outcomes), "financial_import_allowed": False}

    monkeypatch.setattr(runner, "run_once", run_once)
    monkeypatch.setattr(runner, "load_state", lambda *args, **kwargs: state)
    monkeypatch.setattr(runner, "_launch", lambda state: nullcontext(object()))
    if clock is not None:
        monkeypatch.setattr(runner.time, "monotonic", lambda: next(clock))
    return runner.run_bounded(state, object(), now=NOW), calls


def test_long_gap_continues_only_successfully_advancing_history(monkeypatch):
    result, calls = _rounds(monkeypatch, [_request("meritz.fx", 30), _request("toss.fx", 14),
        _request("toss.transactions", 20), _request("toss.cash")], failed=("toss.transactions",))
    assert calls == [["meritz.fx", "toss.transactions", "toss.fx", "toss.cash"],
                     ["meritz.fx", "toss.fx"], ["meritz.fx"]]
    assert result["status"] == "PARTIAL" and result["committed_rounds"] == 3
    assert result["window_count"] == 7 and result["complete_windows"] == 6
    assert result["advanced_checkpoints"] == 5 and result["remaining_history_days"] == 20


def test_bounded_run_can_leave_backlog_after_all_attempted_windows_succeed(monkeypatch):
    result, calls = _rounds(monkeypatch, [_request("meritz.fx", 30)])
    assert calls == [["meritz.fx"]] * 3
    assert result["status"] == "COMPLETE" and result["remaining_history_days"] == 9


def test_followup_is_deferred_when_time_budget_is_low(monkeypatch):
    result, calls = _rounds(monkeypatch, [_request("meritz.fx", 14)], clock=iter([0, 455]))
    assert calls == [["meritz.fx"]] and result["remaining_history_days"] == 7


@pytest.mark.parametrize('ledger,failed,expected',[('ADMISSION_PENDING',0,1),('COMPLETE',1,1),('REVIEW_REQUIRED',0,0),('COMPLETE',0,0)])
def test_service_exit_status_drives_retry_without_erasing_successful_raw_collection(monkeypatch,ledger,failed,expected):
    import broker_ledger_worker
    import broker_pipeline_status
    import broker_rollforward_store
    monkeypatch.setattr(runner,'_require_service_principal',lambda:None)
    monkeypatch.setattr(runner,'collection_lock',lambda **k:nullcontext(object()))
    monkeypatch.setattr(runner,'load_state',lambda *a,**k:object())
    monkeypatch.setattr(runner,'run_bounded',lambda *a,**k:{'status':'COMPLETE','window_count':9,'intraday_failed':failed})
    monkeypatch.setattr(broker_rollforward_store,'publish_rollforward',lambda *a,**k:{'status':'PUBLISHED'})
    monkeypatch.setattr(broker_ledger_worker,'post_all_verified_initials',lambda:{'status':ledger})
    saved=[]
    monkeypatch.setattr(broker_pipeline_status,'write',lambda lock,result:saved.append(result.copy()))
    assert runner.main(['--seed','seed.json','--expected-seed-sha256','a'*64,'--service','--run'])==expected
    assert saved[0]['status']=='COMPLETE' and saved[0]['ledger']['status']==ledger
