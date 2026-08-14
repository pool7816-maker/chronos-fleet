"""Phase 31-B — 지정 기록자와 단일 수집 lease."""

import json
import os
import subprocess
import sys
import threading
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import collect_all as ca
from collect_lease import (
    CollectionAlreadyRunning,
    LeaseOwnershipError,
    WriterHostMismatch,
    acquire_collect_lease,
    collection_lease,
    get_active_lease,
    heartbeat_collect_lease,
    release_collect_lease,
)


def _now() -> datetime:
    return datetime(2026, 7, 26, 0, 0, tzinfo=timezone.utc)


def test_non_primary_writer_is_rejected_before_lease_write(temp_db, monkeypatch):
    monkeypatch.setenv("CHRONOS_WRITER_HOST", "PRIMARY-PC")
    with pytest.raises(WriterHostMismatch, match="read-only"):
        acquire_collect_lease(
            source="cli_manual", run_id="run-a", hostname="SECONDARY-PC")
    assert get_active_lease() is None


def test_acquire_heartbeat_release_owner_cycle(temp_db):
    token = acquire_collect_lease(
        source="test", run_id="run-a", hostname="CI", now=_now(), ttl_sec=30)
    assert token.acquisition == "acquired"
    assert get_active_lease()["owner_id"] == token.owner_id

    expiry = heartbeat_collect_lease(
        token, now=_now() + timedelta(seconds=10))
    assert expiry == "2026-07-26T00:00:40+00:00"

    release_collect_lease(token)
    assert get_active_lease() is None


def test_active_lease_cannot_be_stolen(temp_db):
    token = acquire_collect_lease(
        source="test", run_id="run-a", hostname="CI", now=_now(), ttl_sec=30)
    with pytest.raises(CollectionAlreadyRunning) as exc:
        acquire_collect_lease(
            source="test", run_id="run-b", hostname="CI",
            now=_now() + timedelta(seconds=5), ttl_sec=30)
    assert exc.value.active["run_id"] == "run-a"
    release_collect_lease(token)


def test_expired_lease_is_recovered(temp_db):
    acquire_collect_lease(
        source="test", run_id="old", hostname="CI", now=_now(), ttl_sec=5)
    recovered = acquire_collect_lease(
        source="test", run_id="new", hostname="CI",
        now=_now() + timedelta(seconds=6), ttl_sec=30)
    assert recovered.acquisition == "stale_recovered"
    assert get_active_lease()["run_id"] == "new"
    release_collect_lease(recovered)


def test_non_owner_cannot_heartbeat_or_release(temp_db):
    token = acquire_collect_lease(
        source="test", run_id="run-a", hostname="CI", now=_now(), ttl_sec=30)
    impostor = replace(token, owner_id="not-owner")
    with pytest.raises(LeaseOwnershipError):
        heartbeat_collect_lease(impostor, now=_now())
    with pytest.raises(LeaseOwnershipError):
        release_collect_lease(impostor)
    assert get_active_lease()["owner_id"] == token.owner_id
    release_collect_lease(token)


def test_context_releases_after_body_exception(temp_db):
    with pytest.raises(RuntimeError, match="body failed"):
        with collection_lease(source="test", run_id="run-a", ttl_sec=30):
            raise RuntimeError("body failed")
    assert get_active_lease() is None


def test_two_concurrent_acquires_allow_one_body(temp_db):
    barrier = threading.Barrier(2)
    release = threading.Event()
    results = []

    def _worker(run_id):
        barrier.wait()
        try:
            token = acquire_collect_lease(
                source="test", run_id=run_id, hostname="CI",
                now=_now(), ttl_sec=30)
            results.append(("acquired", run_id))
            release.wait(timeout=3)
            release_collect_lease(token)
        except CollectionAlreadyRunning:
            results.append(("rejected", run_id))
            release.set()

    threads = [
        threading.Thread(target=_worker, args=("run-a",)),
        threading.Thread(target=_worker, args=("run-b",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)
    assert sorted(state for state, _ in results) == ["acquired", "rejected"]
    assert get_active_lease() is None


def test_run_log_contains_identity_and_lease_status(tmp_path, monkeypatch):
    fake_module = tmp_path / "collect_all.py"
    fake_module.touch()
    monkeypatch.setattr(ca, "__file__", str(fake_module))
    identity = ca.CollectRunIdentity(
        run_id="abcdef123456",
        source="scheduler",
        hostname="PRIMARY",
        pid=123,
        db_path="X:/chronos.db",
        lease_status="acquired",
    )
    ca._write_run_log(
        "2026-07-26", ca.CollectResult(), started_at="2026-07-26 00:00:00",
        identity=identity)
    logs = list((tmp_path / "logs" / "collect_runs").glob("*.json"))
    assert len(logs) == 1
    payload = json.loads(logs[0].read_text(encoding="utf-8"))
    assert payload["run_id"] == identity.run_id
    assert payload["source"] == "scheduler"
    assert payload["lease_status"] == "acquired"


def test_source_wiring_is_explicit():
    root = Path(__file__).resolve().parents[1]
    batch = (root / "run_collect.bat").read_text(encoding="utf-8")
    dashboard = (root / "pages" / "01_dashboard.py").read_text(encoding="utf-8")
    assert "collect_runtime.py --source scheduler" in batch
    assert "venv\\Scripts\\python.exe" in batch
    assert 'collect_all(source="dashboard_manual")' in dashboard
    assert "except CollectionAlreadyRunning" in dashboard


def test_duplicate_collect_is_not_wrapped_as_fatal(
        temp_db, monkeypatch):
    active = {"hostname": "CI", "pid": 1, "source": "test",
              "run_id": "active", "expires_at": "future"}

    class _Reject:
        def __enter__(self):
            raise CollectionAlreadyRunning(active)

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(ca, "_write_run_log", lambda *a, **k: None)
    monkeypatch.setattr(ca, "collection_lease", lambda **_kwargs: _Reject())
    monkeypatch.setattr(ca, "_collect_all_body", lambda *a, **k: {})
    with pytest.raises(CollectionAlreadyRunning):
        ca.collect_all(save_to_db=True, source="test")


def test_cli_duplicate_exit_code_is_three(temp_db):
    token = acquire_collect_lease(
        source="test", run_id="parent", hostname="CI", ttl_sec=30)
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["CHRONOS_DB_PATH"] = temp_db.path
    env["CHRONOS_ALLOW_LOCAL_DB"] = "1"
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "collect_all.py",
             "--source", "test"],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
        )
    finally:
        release_collect_lease(token)
    assert result.returncode == 3
    assert "중복 실행 거부" in result.stderr
