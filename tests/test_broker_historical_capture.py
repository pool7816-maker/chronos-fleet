"""Historical rechecks use one new protected capture and synthetic GET callbacks."""

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import pytest

import broker_historical_capture as capture
from broker_collection_plan import HISTORY_DATE_BASIS
from broker_collection_sources import (
    BrokerCollectionSourcesError, HISTORICAL_RECHECK_MODE, PARTITION_CONTRACT,
    fetch_partitioned, fetch_window, verify_partition,
)
from run_broker_collection import account_scope_pin, source_scope_pin


_CREDENTIAL_PIN = "a" * 64
_NOW = datetime(2026, 11, 10, 2, tzinfo=timezone.utc)


def _window(resource="meritz.transactions", *, account=None, start="2026-10-27", end="2026-11-02"):
    provider = resource.split(".", 1)[0]
    return {"scope": {"resource": resource,
                      "account_scope_sha256": account_scope_pin(provider, _CREDENTIAL_PIN, account_seq=account),
                      "source_sha256": source_scope_pin(resource)},
            "mode": HISTORICAL_RECHECK_MODE, "date_basis": HISTORY_DATE_BASIS[resource],
            "from_day": start, "to_day": end, "previous_checkpoint_sha256": None}


def _response(data):
    return {"data": data, "headers": {}, "http_status": 200, "read_at": _NOW.isoformat()}


@pytest.fixture
def environment(monkeypatch, tmp_path):
    responses, calls, sessions = [], [], []

    class Writer:
        def __init__(self):
            self.folder = None

        def __call__(self, folder, filename, payload):
            path = Path(folder)
            if self.folder is None:
                path.mkdir()
                self.folder = path
            assert path == self.folder
            with (path / filename).open("x", encoding="ascii", newline="\n") as stream:
                json.dump(payload, stream, sort_keys=True, allow_nan=False)
                stream.write("\n")

    class Session:
        def __init__(self, provider, credential, **kwargs):
            self.closed = False
            sessions.append((self, provider, kwargs))

        def call(self, path, params, *, headers=None):
            calls.append((path, params, headers))
            value = responses.pop(0)
            if isinstance(value, Exception):
                raise value
            return value

        def close(self):
            self.closed = True

    @contextmanager
    def launch(context):
        assert context.credential_envelope_sha256 == _CREDENTIAL_PIN
        active = {}
        try:
            yield _CREDENTIAL_PIN, {"meritz": {}, "toss": {}}, active, {}, set(), {}
        finally:
            for session in active.values():
                session.close()

    monkeypatch.setattr(capture, "OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(capture, "_PrivateWriter", Writer)
    monkeypatch.setattr(capture, "_read_bound", lambda path, **_: path.read_bytes())
    monkeypatch.setattr(capture, "ReadOnlySession", Session)
    monkeypatch.setattr(capture, "_launch", launch)
    monkeypatch.setattr(capture, "_utcnow", lambda: _NOW)
    monkeypatch.setattr(capture.time, "sleep", lambda _: None)
    return responses, calls, sessions


def test_historical_mode_is_opt_in_and_has_no_checkpoint():
    window = _window()
    with pytest.raises(BrokerCollectionSourcesError, match="INVALID_WINDOW"):
        fetch_window(window, call=lambda *_: pytest.fail("unexpected read"))
    with pytest.raises(BrokerCollectionSourcesError, match="INVALID_WINDOW"):
        fetch_partitioned(window, lambda _: pytest.fail("unexpected read"))
    with pytest.raises(BrokerCollectionSourcesError, match="INVALID_WINDOW"):
        verify_partition({"window": window, "result": {}}, allow_historical=False)
    for patch in ({"previous_checkpoint_sha256": "b" * 64}, {"from_day": "2026-10-26"},
                  {"date_basis": "ORDER_DATE"}, {"mode": "OVERLAP"}):
        with pytest.raises(BrokerCollectionSourcesError, match="INVALID_WINDOW"):
            fetch_window({**window, **patch}, allow_historical=True,
                         call=lambda *_: pytest.fail("unexpected read"))


def test_capture_readback_records_complete_empty_and_does_not_return_private_response(environment, tmp_path):
    responses, calls, sessions = environment
    responses.append(_response({"data": [], "rsp_cd": "5766", "tr_cont": "0", "secret": "PRIVATE"}))
    plan = {"window": _window(), "generation_sha256": "b" * 64}
    result = capture.capture(plan, _CREDENTIAL_PIN, "review-1")
    raw = (tmp_path / "review-1" / capture.EVIDENCE_NAME).read_bytes()
    assert result == {"status": "COMPLETE", "row_count": 0, "evidence_sha256": hashlib.sha256(raw).hexdigest(),
                      "network_attempted": True, "financial_import_allowed": False}
    evidence = json.loads(raw)
    assert set(evidence) == {"contract", "plan", "started_at", "finished_at", "source_reply"}
    assert evidence["contract"] == capture.EVIDENCE_CONTRACT and evidence["plan"] == plan
    assert evidence["source_reply"]["status"] == "COMPLETE"
    assert "PRIVATE" in raw.decode() and "PRIVATE" not in json.dumps(result)
    assert calls == [("/accounts/v1/me/transactions", {"from": "20261027", "to": "20261102", "sort": "ASC"}, None)]
    session, provider, budgets = sessions[0]
    assert session.closed and provider == "meritz"
    assert budgets == {"max_seconds": 150, "max_calls": 45, "max_total_bytes": 8_000_000, "retry_connect": True}
    with pytest.raises(capture.HistoricalCaptureError, match="HISTORICAL_CAPTURE_NOT_VERIFIED"):
        capture.capture(plan, _CREDENTIAL_PIN, "review-1")
    assert len(calls) == 1 and (tmp_path / "review-1" / capture.EVIDENCE_NAME).read_bytes() == raw


def test_capture_toss_rejects_different_discovered_account(environment, tmp_path):
    responses, calls, sessions = environment
    responses.append(_response({"result": [
        {"accountSeq": 1234, "accountNo": "PRIVATE", "accountType": "BROKERAGE"}]}))
    plan = {"window": _window("toss.transactions", account=4567)}
    result = capture.capture(plan, _CREDENTIAL_PIN, "review-toss")
    reply = json.loads((tmp_path / "review-toss" / capture.EVIDENCE_NAME).read_bytes())["source_reply"]
    assert result["status"] == reply["status"] == "FAILED"
    assert result["network_attempted"] and reply["reason_codes"] == ["HISTORICAL_SCOPE_OR_READ_FAILED"]
    assert calls == [("/api/v1/accounts", {}, None)]
    assert sessions[0][0].closed and "PRIVATE" not in json.dumps(result)


def test_capture_toss_uses_only_pinned_account_and_requested_date_basis(environment):
    responses, calls, _ = environment
    responses.extend([
        _response({"result": [
            {"accountSeq": 1234, "accountNo": "PRIVATE", "accountType": "BROKERAGE"}]}),
        _response({"result": {"transactions": [], "hasNext": False, "nextCursor": None}}),
    ])
    plan = {"window": _window("toss.transactions", account=1234)}
    result = capture.capture(plan, _CREDENTIAL_PIN, "review-toss-complete")
    assert result["status"] == "COMPLETE" and result["row_count"] == 0
    assert calls == [("/api/v1/accounts", {}, None),
                     ("/api/v1/transactions", {"from": "2026-10-27", "to": "2026-11-02", "limit": 100},
                      {"X-Tossinvest-Account": "1234"})]


def test_recent_window_and_unbound_source_fail_before_storage_or_read(environment, tmp_path):
    _, calls, _ = environment
    recent = _window(start="2026-11-03", end="2026-11-03")
    mismatch = _window()
    mismatch["scope"]["source_sha256"] = "b" * 64
    for name, window in (("recent", recent), ("mismatch", mismatch), ("CON", _window())):
        with pytest.raises(capture.HistoricalCaptureError, match="HISTORICAL_CAPTURE_PLAN"):
            capture.capture({"window": window}, _CREDENTIAL_PIN, name)
    assert not calls and not list(tmp_path.iterdir())


def test_historical_partition_replays_only_disjoint_requested_dates():
    window = _window("toss.transactions", account=1234, start="2026-10-31", end="2026-11-02")
    calls = []

    def read(path, params, *, headers):
        calls.append((path, params, headers))
        more = len(calls) == 1
        return _response({"result": {"transactions": [], "hasNext": more, "nextCursor": "next" if more else None}})

    reply = fetch_partitioned(window, lambda part: fetch_window(
        part, call=read, account_seq=1234, max_pages=1, allow_historical=True), allow_historical=True)
    assert reply["status"] == "COMPLETE" and reply["result"]["contract"] == PARTITION_CONTRACT
    assert [(params["from"], params["to"]) for _, params, _ in calls] == [
        ("2026-10-31", "2026-11-02"), ("2026-10-31", "2026-11-01"), ("2026-11-02", "2026-11-02")]
    verify_partition(reply, allow_historical=True)
    with pytest.raises(BrokerCollectionSourcesError, match="INVALID_WINDOW"):
        verify_partition(reply)
