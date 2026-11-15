"""Offline worker restart, immutable pending state, and receipt binding."""
import json
from types import SimpleNamespace

import pytest

from drive_backup import md5
from server_backup import sha256
import broker_backup_worker as worker


@pytest.fixture
def backup(tmp_path, monkeypatch):
    root = tmp_path / "backup"
    root.mkdir()
    (root/"runs").mkdir()
    target = SimpleNamespace(root_folder_id="isolated-root-id", profile_sha256="e"*64)
    config = worker.Config(root, "a"*64, "b"*64, "c"*64, {}, root/"public.txt", "d"*64, target)
    monkeypatch.setattr(worker, "verify_path", lambda path, **_: path)
    monkeypatch.setattr(worker, "read_private", lambda path, **_: path.read_bytes())
    counters = {"captures": 0, "stages": 0}
    latest = {"inventory_sha256": "1"*64}

    def capture(_):
        counters["captures"] += 1
        return dict(latest)

    def stage(config, selected, plan):
        counters["stages"] += 1
        name = "run-" + format(counters["stages"], "032x")
        folder = config.root/"runs"/name
        folder.mkdir()
        (folder/"capsule.age").write_bytes(b"synthetic encrypted data " + selected["inventory_sha256"].encode())
        envelope = folder/"vault.json"
        envelope.write_text(json.dumps({"cipher_file": "capsule.age", "created_at": "2026-11-09T11:10:00+09:00"}))
        return {"run": name, **selected, "manifest_sha256": "f"*64, "envelope_sha256": sha256(envelope)}

    def sealed(config, reference):
        folder = config.root/"runs"/reference["run"]
        envelope = folder/"vault.json"
        assert sha256(envelope) == reference["envelope_sha256"]
        return folder, envelope, json.loads(envelope.read_bytes())

    monkeypatch.setattr(worker, "_capture", capture)
    monkeypatch.setattr(worker.bundle, "plan", lambda value: value)
    monkeypatch.setattr(worker, "_stage", stage)
    monkeypatch.setattr(worker, "_sealed", sealed)
    return config, counters, latest


def provider(envelope, target, *, expected_envelope_sha256):
    cipher = envelope.parent/"capsule.age"
    assert sha256(envelope) == expected_envelope_sha256
    files = {"capsule.age": cipher, "capsule.age.json": envelope}
    return {"contract": worker.ACK_CONTRACT, "envelope_sha256": expected_envelope_sha256,
            "root_folder_id": target.root_folder_id, "profile_sha256": target.profile_sha256,
            "ciphertext_only": True, "retention": "KEEP_ALL", "activated": False,
            "full_restore_certified": False, "transfer_profile": "recovery_large",
            "provider_objects": [{"id": "fixture-" + name, "name": name, "size": path.stat().st_size,
                                  "md5": md5(path)} for name, path in files.items()]}


def test_response_loss_retries_exact_cipher_and_only_stages_new_snapshot_after_ack(backup):
    config, counts, latest = backup
    attempts = []

    def uncertain(envelope, target, **kwargs):
        attempts.append(envelope)
        raise OSError("synthetic response loss")

    with pytest.raises(OSError):
        worker.run(config, uploader=uncertain)
    assert json.loads((config.root/worker.RUN_NAME).read_bytes())['status']=='FAILED'
    pending = worker._load_state(config)["pending"]
    assert pending and worker._load_state(config)["current"] is None
    latest["inventory_sha256"] = "2"*64

    def recovered(envelope, target, **kwargs):
        attempts.append(envelope)
        return provider(envelope, target, **kwargs)

    assert worker.run(config, uploader=recovered)["status"] == "VERIFIED"
    assert attempts[0] == attempts[1] and counts == {"captures": 1, "stages": 1}
    assert worker._load_state(config)["current"] == pending and worker._load_state(config)["pending"] is None
    assert worker.run(config, uploader=recovered)["status"] == "VERIFIED"
    assert counts == {"captures": 2, "stages": 2} and attempts[1] != attempts[2]
    assert worker.run(config, uploader=lambda *a, **k: pytest.fail("already acknowledged"))["status"] == "ALREADY_VERIFIED"


def test_failed_new_ack_preserves_prior_and_rejects_wrong_checksum(backup):
    config, _, latest = backup
    worker.run(config, uploader=provider)
    previous = worker._load_state(config)["current"]
    latest["inventory_sha256"] = "2"*64

    def wrong(*args, **kwargs):
        ack = provider(*args, **kwargs)
        ack["provider_objects"][1]["md5"] = "0"*32
        return ack

    with pytest.raises(worker.BackupError, match="BROKER_BACKUP_ACK"):
        worker.run(config, uploader=wrong)
    state = worker._load_state(config)
    assert state["current"] == previous
    assert state["pending"] and not (config.root/"runs"/state["pending"]["run"]/"ack.json").exists()


def test_committed_receipt_is_reused_after_interruption_before_state_promotion(backup, monkeypatch):
    config, counts, _ = backup
    save = worker._save_state

    def interrupted(config, value):
        if value["pending"] is None:
            raise OSError("after ACK, before pointer replacement")
        save(config, value)

    with monkeypatch.context() as patch:
        patch.setattr(worker, "_save_state", interrupted)
        with pytest.raises(OSError):
            worker.run(config, uploader=provider)
    pending = worker._load_state(config)["pending"]
    assert (config.root/"runs"/pending["run"]/"ack.json").exists()
    result = worker.run(config, uploader=lambda *a, **k: pytest.fail("ACK already verified"))
    assert result["status"] == "VERIFIED" and not result["network_executed"] and counts["stages"] == 1


def test_run_journal_distinguishes_actual_upload_from_completed_or_failed_attempt(backup):
    config,_,_=backup
    def sending(*args,**kwargs):
        journal=json.loads((config.root/worker.RUN_NAME).read_bytes())
        assert journal['status']=='RUNNING' and journal['finished_at'] is None
        assert worker._load_state(config)['pending'] is not None
        return provider(*args,**kwargs)
    worker.run(config,uploader=sending)
    journal=json.loads((config.root/worker.RUN_NAME).read_bytes())
    assert journal['status']=='VERIFIED' and journal['finished_at'] is not None
