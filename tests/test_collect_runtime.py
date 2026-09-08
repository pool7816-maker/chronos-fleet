from datetime import datetime, timedelta, timezone
import json

import pytest

from analyzers.system_health import _runtime_collection_findings
from collect_runtime import (
    SCHEMA_VERSION,
    read_runtime_status,
    run_collection,
    run_in_process_collection,
    write_runtime_status,
)


class _FakeProcess:
    def __init__(self, lines, return_code):
        self.stdout = iter(lines)
        self._return_code = return_code

    def wait(self):
        return self._return_code


def test_runtime_launcher_records_import_or_child_failure(tmp_path):
    status_path = tmp_path / "runtime.json"
    captured = {}

    def fake_popen(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return _FakeProcess(["Traceback\n", "ModuleNotFoundError: pytz\n"], 1)

    rc = run_collection(
        ["--source", "scheduler"],
        status_path=status_path,
        popen_factory=fake_popen,
    )

    assert rc == 1
    status = read_runtime_status(status_path)
    assert status["schema_version"] == SCHEMA_VERSION
    assert status["source"] == "scheduler"
    assert status["status"] == "failed"
    assert status["exit_code"] == 1
    assert "ModuleNotFoundError: pytz" in status["error_summary"]
    assert captured["command"][0] == status["interpreter"]
    assert captured["kwargs"]["encoding"] == "utf-8"


def test_runtime_status_file_is_valid_json_after_success(tmp_path):
    status_path = tmp_path / "runtime.json"

    rc = run_collection(
        ["--source", "scheduler"],
        status_path=status_path,
        popen_factory=lambda *args, **kwargs: _FakeProcess(["done\n"], 0),
    )

    assert rc == 0
    raw = json.loads(status_path.read_text(encoding="utf-8"))
    assert raw["status"] == "ok"
    assert raw["error_summary"] is None
    assert not list(tmp_path.glob("*.tmp"))


def test_in_process_success_replaces_stale_runtime_failure(tmp_path):
    status_path = tmp_path / "runtime.json"
    status_path.write_text('{"status":"failed"}', encoding="utf-8")

    result = run_in_process_collection(
        source="dashboard_manual",
        runner=lambda: {"collect_ok": True, "value": 1},
        status_path=status_path,
    )

    assert result["value"] == 1
    status = read_runtime_status(status_path)
    assert status["status"] == "ok"
    assert status["source"] == "dashboard_manual"
    assert status["exit_code"] == 0
    assert status["command"][:2] == ["in-process", "collect_all"]


def test_in_process_collect_ok_false_is_recorded_as_failed(tmp_path):
    status_path = tmp_path / "runtime.json"

    result = run_in_process_collection(
        source="dashboard_manual",
        runner=lambda: {"collect_ok": False},
        status_path=status_path,
    )

    assert result == {"collect_ok": False}
    status = read_runtime_status(status_path)
    assert status["status"] == "failed"
    assert status["exit_code"] == 1


def test_in_process_exception_redacts_runtime_secret(tmp_path):
    status_path = tmp_path / "runtime.json"

    def _raise():
        raise RuntimeError("request failed api_key=top-secret&series=GDP")

    with pytest.raises(RuntimeError, match="top-secret"):
        run_in_process_collection(
            source="dashboard_manual", runner=_raise, status_path=status_path)

    status = read_runtime_status(status_path)
    assert status["status"] == "failed"
    assert "top-secret" not in status["error_summary"]
    assert "api_key=***" in status["error_summary"]


def test_in_process_lease_race_preserves_existing_runtime_status(tmp_path):
    status_path = tmp_path / "runtime.json"
    original = {"schema_version": SCHEMA_VERSION, "status": "running"}
    status_path.write_text(json.dumps(original), encoding="utf-8")

    class CollectionAlreadyRunning(Exception):
        pass

    with pytest.raises(CollectionAlreadyRunning):
        run_in_process_collection(
            source="dashboard_manual",
            runner=lambda: (_ for _ in ()).throw(CollectionAlreadyRunning()),
            status_path=status_path,
        )

    assert read_runtime_status(status_path) == original


def test_failed_runtime_is_blocking_even_if_previous_db_run_was_ok():
    now = datetime(2026, 8, 11, 20, 0, tzinfo=timezone.utc)
    runtime = {
        "schema_version": SCHEMA_VERSION,
        "status": "failed",
        "started_at": (now - timedelta(minutes=2)).isoformat(),
        "finished_at": (now - timedelta(minutes=1)).isoformat(),
        "error_summary": "ModuleNotFoundError: pytz",
    }

    findings = _runtime_collection_findings(runtime, now=now)

    assert findings[0]["finding_id"] == "collection_runtime_failed"
    assert findings[0]["severity"] == "BLOCKED"
    assert "pytz" in findings[0]["summary"]


def test_running_or_old_ok_attempt_never_reports_healthy():
    now = datetime(2026, 8, 11, 20, 0, tzinfo=timezone.utc)
    stuck = {
        "schema_version": SCHEMA_VERSION,
        "status": "running",
        "started_at": (now - timedelta(minutes=31)).isoformat(),
    }
    stale = {
        "schema_version": SCHEMA_VERSION,
        "status": "ok",
        "started_at": (now - timedelta(hours=32)).isoformat(),
        "finished_at": (now - timedelta(hours=31)).isoformat(),
    }

    assert _runtime_collection_findings(stuck, now=now)[0]["severity"] == "BLOCKED"
    assert _runtime_collection_findings(stale, now=now)[0]["severity"] == "BLOCKED"


def test_duplicate_launcher_does_not_replace_running_owner(tmp_path):
    path = tmp_path / "runtime.json"
    def first_child(*args, **kwargs):
        original = read_runtime_status(path)
        assert original["status"] == "running"
        assert run_collection([], status_path=path, popen_factory=lambda *a, **k:
            pytest.fail("duplicate child must not start")) == 3
        assert read_runtime_status(path) == original
        return _FakeProcess(["done\n"], 0)
    assert run_collection([], status_path=path, popen_factory=first_child) == 0
    assert read_runtime_status(path)["status"] == "ok"


@pytest.mark.parametrize("previous", [None, {"attempt_id": "active", "status": "running"}])
def test_child_lease_rejection_restores_prior_status(tmp_path, previous):
    path = tmp_path / "runtime.json"
    if previous is not None:
        write_runtime_status(previous, path)
    assert run_collection([], status_path=path, popen_factory=lambda *a, **k:
        _FakeProcess(["already running\n"], 3)) == 3
    assert read_runtime_status(path) == previous
    # The OS lock is released, including after a rejected lease.
    assert run_collection([], status_path=path, popen_factory=lambda *a, **k:
        _FakeProcess([], 0)) == 0


@pytest.mark.parametrize("child_exit", [0, 1, 3])
def test_late_child_does_not_overwrite_newer_ui_result(tmp_path, child_exit):
    path = tmp_path / "runtime.json"
    newer = {"attempt_id": "ui_completed", "status": "ok"}
    def child(*args, **kwargs):
        write_runtime_status(newer, path)
        return _FakeProcess([], child_exit)
    assert run_collection([], status_path=path, popen_factory=child) == child_exit
    assert read_runtime_status(path) == newer


def test_launcher_redacts_failure_log_and_console(tmp_path, capsys):
    path = tmp_path / "runtime.json"
    assert run_collection([], status_path=path, popen_factory=lambda *a, **k:
        _FakeProcess(["request failed ?key=private-value&x=1\n"], 1)) == 1
    assert "private-value" not in path.read_text(encoding="utf-8")
    assert "private-value" not in capsys.readouterr().out


def test_launcher_redacts_spawn_exception(tmp_path, capsys):
    path = tmp_path / "runtime.json"
    def spawn(*args, **kwargs):
        raise RuntimeError("Authorization: Bearer private-value")
    assert run_collection([], status_path=path, popen_factory=spawn) == 1
    assert "private-value" not in path.read_text(encoding="utf-8")
    assert "private-value" not in capsys.readouterr().err
