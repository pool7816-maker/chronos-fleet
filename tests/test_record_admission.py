"""Admission, atomicity and opt-in runner checks on isolated SQLite/files only."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import socket
import tempfile

import pytest

import database
import host_config
import platform_api_core as core
import record_admission as admission
import server_backup
import server_runtime
from drive_backup import upload
from platform_api import AccessPolicy, create_app
from tests.test_platform_api import OWNER, ORIGIN, asgi, envelope, write_headers


@pytest.fixture
def installed(temp_db, tmp_path, monkeypatch):
    root = tmp_path / "installation"
    root.mkdir()
    value = {"schema_version": 3, "database_role": "PRODUCTION", "host_role": "PRIMARY",
             "writer_host": socket.gethostname(), "write_policy": "API_ONLY", "db_path": temp_db.path,
             "advisor_root": str(tmp_path / "advisor"), "research_root": str(tmp_path / "research")}
    (root / "chronos.local.json").write_text(json.dumps(value), encoding="utf-8")
    monkeypatch.setattr(host_config, "ROOT", root)  # Isolated installation, never the operating checkout.
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, "synchronize_portfolio_dependents", lambda *a, **k: {"status": "partial"})
    return value


@pytest.fixture
def bundle(installed, tmp_path):
    return make_bundle(installed["db_path"], tmp_path / "backups")


def make_bundle(source, directory):
    path = server_backup.create_backup(source, directory)
    def provider(_config, args):
        if args[0] == "copyto":
            return ""
        local = directory / args[1].split(":", 1)[1]
        return json.dumps({"IsDir": False, "ID": "provider-" + local.name,
                           "Size": local.stat().st_size,
                           "Hashes": {"md5": hashlib.md5(local.read_bytes()).hexdigest()}})
    ack = upload(path, {"remote_name": "fixture", "root_folder_id": "folder"}, runner=provider)
    ack_path = directory / ("ack_" + path.stem + ".json")
    ack_path.write_text(json.dumps(ack), encoding="utf-8")
    gate = admission.BackupGate(directory, Path(source), "folder", socket.gethostname())
    return gate, path, ack_path


def test_capture_age_boundary_not_fresh_upload_time(bundle):
    gate, path, ack_path = bundle
    value = json.loads(path.read_text())
    captured = datetime.fromisoformat(value["captured_at"])
    assert gate.status(now=captured + timedelta(seconds=300))["allowed"]
    assert gate.status(now=captured + timedelta(seconds=300.001))["code"] == "STALE"
    ack = json.loads(ack_path.read_text())
    ack["acknowledged_at"] = (captured + timedelta(seconds=599)).isoformat()
    ack_path.write_text(json.dumps(ack))
    result = gate.status(now=captured + timedelta(seconds=600))
    assert result["code"] == "STALE" and result["snapshot_age_seconds"] == 600
    assert result["rpo_certified"] is False
    assert gate.status(now=captured - timedelta(seconds=1))["code"] == "INVALID"


@pytest.mark.parametrize("field,value", [
    ("root_folder_id", "other"), ("source_path", "other.db"), ("source_host", "other-host"),
    ("database_sha256", "0" * 64), ("manifest_sha256", "0" * 64), ("cloud_verified", 1),
    ("captured_at", "2000-01-01T00:00:00+00:00"), ("acknowledged_at", "2000-01-01"),
    ("manifest_file", "../outside.json"), ("provider_objects", []),
])
def test_mismatched_ack_fails_closed_without_private_details(bundle, field, value):
    gate, _, path = bundle
    ack = json.loads(path.read_text()); ack[field] = value
    path.write_text(json.dumps(ack))
    result = gate.status()
    assert result["code"] == "INVALID" and not result["allowed"]
    assert str(gate.directory) not in json.dumps(result) and "provider-" not in json.dumps(result)


def test_missing_corrupt_newer_and_changed_manifest_fail_closed(bundle, tmp_path):
    gate, manifest, ack = bundle
    assert admission.BackupGate(tmp_path / "absent", gate.source_path, "folder", gate.source_host).status()["code"] == "MISSING"
    newer = gate.directory / "ack_chronos_99999999T999999Z_new.json"
    newer.write_text('{"incomplete":')
    assert gate.status()["code"] == "INVALID"
    newer.unlink()  # Isolated test artifact, never production evidence.
    manifest.write_bytes(manifest.read_bytes() + b" ")
    assert gate.status()["code"] == "INVALID"
    ack.write_text('{"cloud_verified":true,"cloud_verified":true}')
    assert gate.status()["code"] == "INVALID"


def test_snapshot_from_before_schema_change_cannot_admit_new_record(temp_db, bundle):
    gate, _, _ = bundle
    from write_authority import service_scope
    with service_scope("MIGRATION"), database.db_session(write=True) as con:
        con.execute("CREATE TABLE changed_schema(value)")
    with pytest.raises(core.APIError) as error:
        core.record(OWNER, envelope(), writes_enabled=True, new_record_guard=gate.require_ready)
    assert error.value.code == "BACKUP_NOT_READY" and temp_db.count("trades") == 0


@pytest.mark.parametrize("operation", ["TRADE", "CASH", "DECISION"])
def test_new_record_denied_but_exact_committed_replay_survives_backup_outage(temp_db, bundle, operation):
    gate, _, ack = bundle
    request = envelope(operation)
    result = core.record(OWNER, request, writes_enabled=True, new_record_guard=gate.require_ready)
    before = Path(temp_db.path).read_bytes()
    ack.write_text("{}")
    replay = core.record(OWNER, request, writes_enabled=True, new_record_guard=gate.require_ready)
    assert replay["replayed"] and replay["receipt"] == result["receipt"]
    assert replay["refresh"]["status"] == "NOT_RETRIED"
    with pytest.raises(core.APIError) as error:
        core.record(OWNER, envelope(operation), writes_enabled=True, new_record_guard=gate.require_ready)
    assert error.value.code == "BACKUP_NOT_READY"
    changed = {**request, "body": {**request["body"], "memo": "different request"}}
    with pytest.raises(core.APIError) as conflict:
        core.record(OWNER, changed, writes_enabled=True, new_record_guard=gate.require_ready)
    assert conflict.value.code == "REQUEST_ID_REUSED" and Path(temp_db.path).read_bytes() == before


def test_gate_expiring_after_mutation_rolls_back_ledger_receipt_and_revision(temp_db, installed):
    request = envelope(); calls = []
    before = request["expected_state_token"]
    def guard(con):
        calls.append(con.execute("SELECT COUNT(*) FROM trades").fetchone()[0])
        if len(calls) == 2:
            raise core.APIError("BACKUP_NOT_READY", "backup expired", 503)
    with pytest.raises(core.APIError, match="expired"):
        core.record(OWNER, request, writes_enabled=True, new_record_guard=guard)
    assert calls == [0, 3]
    assert temp_db.count("trades") == temp_db.count("platform_record_receipt") == 0
    with core.readonly_snapshot() as scope:
        assert core.record_state(scope.connection)["state_token"] == before


def test_installed_api_only_cannot_omit_guard(temp_db, installed):
    with pytest.raises(core.APIError) as error:
        core.record(OWNER, envelope(), writes_enabled=True)
    assert error.value.code == "BACKUP_NOT_READY" and temp_db.count("trades") == 0


def test_http_denial_health_recovery_and_replay_without_backup(temp_db, bundle):
    gate, _, ack = bundle
    app = create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=True, backup_gate=gate)
    assert json.loads(asgi(app)[2])["write_admission"]["allowed"]
    request = envelope()
    args = (app, "/api/v1/records", "POST", write_headers(), core.canonical(request).encode())
    assert asgi(*args)[0] == 200
    ack.write_text("{}")
    assert not json.loads(asgi(app)[2])["write_admission"]["allowed"]
    assert asgi(*args)[0] == 200
    assert asgi(app, "/api/v1/receipts/" + request["request_id"])[0] == 200
    status, _, body = asgi(app, "/api/v1/records", "POST", write_headers(), core.canonical(envelope()).encode())
    assert status == 503 and json.loads(body)["code"] == "BACKUP_NOT_READY"
    unguarded = create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=True)
    assert json.loads(asgi(unguarded)[2])["write_admission"]["code"] == "NOT_CONFIGURED"
    status, _, body = asgi(unguarded, "/api/v1/records", "POST", write_headers(), core.canonical(envelope()).encode())
    assert status == 503 and json.loads(body)["code"] == "BACKUP_NOT_READY"


def test_opt_in_and_real_writer_preflight_without_migration_or_network(installed, tmp_path, monkeypatch):
    # The actual startup gate rejects storage inside its checkout. Use a real
    # sibling test directory instead of weakening ROOT/path/host checks.
    with tempfile.TemporaryDirectory(prefix="chronos-writer-fixture-", dir=server_runtime.ROOT.parent) as directory:
        path = Path(directory) / "chronos.db"
        server_backup._copy_new(installed["db_path"], path)
        installed["db_path"] = str(path)
        (host_config.ROOT / "chronos.local.json").write_text(json.dumps(installed), encoding="utf-8")
        gate, _, _ = make_bundle(path, Path(directory) / "backups")
        writer_preflight_checks(installed, gate, tmp_path, monkeypatch)


def writer_preflight_checks(installed, gate, tmp_path, monkeypatch):
    import backup_cycle
    import drive_backup
    cycle = {"db_path": installed["db_path"], "backup_directory": str(gate.directory),
             "delivery_config": str(tmp_path / "delivery.json")}
    monkeypatch.setattr(backup_cycle, "load", lambda _: cycle)
    monkeypatch.setattr(drive_backup, "load", lambda _: {"root_folder_id": "folder"})
    config = {"schema_version": 2, "db_path": installed["db_path"], "writes_enabled": True,
              "owner_login": OWNER, "origin": ORIGIN, "port": 8765}
    before = Path(installed["db_path"]).read_bytes()
    with pytest.raises(ValueError, match="explicit"):
        server_runtime.preflight(config)
    result = server_runtime.preflight(config, enable_writes=True)
    assert result["ready_for_writer_runtime"] and result["write_admission"]["allowed"]
    assert Path(installed["db_path"]).read_bytes() == before
    monkeypatch.setenv("CHRONOS_FORCE_READ_ONLY", "1")
    with pytest.raises(ValueError, match="authority"):
        server_runtime.preflight(config, enable_writes=True)


@pytest.mark.parametrize("change", [{"host_role": "READ_ONLY"}, {"write_policy": "FROZEN"},
                                   {"database_role": "DEVELOPMENT"}, {"writer_host": "other-host"}])
def test_writer_startup_rejects_wrong_installed_authority(installed, monkeypatch, change):
    monkeypatch.setattr(host_config, "load", lambda: {**installed, **change})
    with pytest.raises(ValueError, match="authority"):
        server_runtime.writer_gate({"db_path": installed["db_path"]})


def test_legacy_cli_enable_writes_cannot_skip_reviewed_runner():
    from platform_api import main
    with pytest.raises(SystemExit) as error:
        main(["--owner-login", OWNER, "--origin", ORIGIN, "--enable-writes"])
    assert error.value.code == 2
