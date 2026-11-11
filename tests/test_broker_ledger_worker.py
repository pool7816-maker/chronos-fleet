from types import SimpleNamespace

import pytest

import broker_ledger_worker as worker
import broker_meritz_api_source as api_source
import platform_broker_trades as broker
import platform_api_core as core
import server_runtime
from tests.test_platform_broker_trades import reviewed, verify, ACCOUNT, REVIEW, OWNER, bundle


@pytest.fixture
def enabled(reviewed, tmp_path, monkeypatch):
    config = {"automatic_initial_records": True, "account_uuid": ACCOUNT}
    path = tmp_path / "enrollment.json"
    path.touch()
    monkeypatch.setattr(broker, "CONFIG", path)
    monkeypatch.setattr(broker, "read_enrollment", lambda: config.copy())
    monkeypatch.setattr(api_source, "load_api_reviews", lambda _: ({REVIEW: (verify(reviewed["bundle"]), "a"*64)}, 0))
    monkeypatch.setattr(server_runtime, "load", lambda: {"writes_enabled": True, "owner_login": OWNER})
    monkeypatch.setattr(server_runtime, "writer_gate", lambda _: SimpleNamespace(require_ready=lambda _: {"fixture": True}))
    return config


def test_disabled_worker_never_loads_or_writes_financial_facts(temp_db, enabled, monkeypatch):
    enabled["automatic_initial_records"] = False
    monkeypatch.setattr(api_source, "load_api_reviews", lambda _: (_ for _ in ()).throw(AssertionError()))
    assert worker.post_verified_initials() is None
    assert temp_db.count("trades") == 0


def test_verified_initial_is_recorded_once_across_repeated_collection_runs(temp_db, enabled):
    first = worker.post_verified_initials()
    assert first["stored"] == 1 and first["status"] == "COMPLETE"
    second = worker.post_verified_initials()
    assert second["stored"] == 0 and second["already_recorded"] == 1
    assert temp_db.count("trades") == 2 and temp_db.count("platform_command_receipt") == 1


def test_changed_existing_source_is_held_without_automatic_revision(temp_db, enabled, reviewed):
    assert worker.post_verified_initials()["stored"] == 1
    reviewed["bundle"] = bundle(quantity=3)
    changed = worker.post_verified_initials()
    assert changed["stored"] == 0 and changed["needs_review"] == 1
    with temp_db.conn() as con:
        assert con.execute("SELECT quantity FROM trades WHERE ticker='QQQ'").fetchone() == (2,)


def test_backup_gate_failure_never_becomes_a_write(temp_db, enabled, monkeypatch):
    def denied(_):
        raise core.APIError("BACKUP_NOT_READY", "fixture expired", 503)
    monkeypatch.setattr(server_runtime, "writer_gate", lambda _: SimpleNamespace(require_ready=denied))
    assert worker.post_verified_initials()["status"] == "ADMISSION_PENDING"
    assert temp_db.count("trades") == temp_db.count("platform_command_receipt") == 0
