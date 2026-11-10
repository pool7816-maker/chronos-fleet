"""Check that broker setup stays local and gates new files on explicit review."""

import ctypes
import json
import os

import pytest

import broker_backup_setup as setup


def _write(path, value):
    raw = value if isinstance(value, bytes) else setup.worker._encoded(value)
    path.write_bytes(raw)
    return setup._hash(raw)


def test_invalid_arguments_do_not_echo_user_values(capsys):
    value = "fixture-secret-never-echoed"
    assert setup.main(["storage", "--invalid", value]) == 1
    output = capsys.readouterr().out
    assert value not in output
    assert json.loads(output) == {"status": "FAILED", "error": "BROKER_BACKUP_SETUP_ARGUMENTS",
                                  "network_executed": False}


@pytest.mark.skipif(os.name != "nt" or not ctypes.windll.shell32.IsUserAnAdmin(),
                    reason="Exercises real protected Windows ACLs in isolated temporary storage")
def test_review_and_apply_local_storage_and_worker_profile(tmp_path, monkeypatch):
    root = tmp_path / "backup"
    state = tmp_path / "state"
    monkeypatch.setattr(setup.storage, "BACKUP_ROOT", root)
    monkeypatch.setattr(setup.storage, "STATE_ROOT", state)
    monkeypatch.setattr(setup.worker, "BACKUP_ROOT", root)
    monkeypatch.setattr(setup.delivery, "BACKUP_ROOT", root)
    monkeypatch.setattr(setup.delivery, "_db_backup_target", lambda: (
        tmp_path / "db" / "drive-delivery.json", tmp_path / "db" / "rclone.conf", "db_root_fixture"))
    monkeypatch.setattr(setup.delivery.drive_backup, "_run",
                        lambda *args: pytest.fail("Unexpected network command"))

    assert setup.provision_storage()["status"] == "PLAN_ONLY"
    assert not root.exists()
    assert setup.provision_storage(apply=True)["status"] == "APPLIED"
    for path in setup._directories():
        setup.storage.verify_path(path, directory=True)
        assert setup.storage._descriptor(path)["protected"]
    with pytest.raises(setup.SetupError, match="STORAGE_EXISTS"):
        setup.provision_storage(apply=True)

    state.mkdir()
    setup._protect_directory(state)
    seed = state / "seed.json"
    seed_pin = _write(seed, b"synthetic collection seed")
    setup._secure_new(seed, directory=False)
    rollforward = state / "rollforward-config.json"
    rollforward_pin = _write(rollforward, {
        "contract": setup.rollforward.CONFIG_CONTRACT, "seed_sha256": seed_pin, "from_day": "2026-11-01",
        "baseline_through": "2026-11-02", "archives": {},
    })
    setup._secure_new(rollforward, directory=False)

    helper = tmp_path / "fixture.exe"
    helper_pin = _write(helper, b"fixture helper, must never execute")
    tool = tmp_path / "age.json"
    tool_pin = _write(tool, {"schema_version": 1, "version": "v1.3.2",
                            "age_exe": str(helper), "age_sha256": helper_pin,
                            "keygen_exe": str(helper), "keygen_sha256": helper_pin})
    recipient = tmp_path / "recipient.txt"
    recipient_pin = _write(recipient, b"age1" + b"q" * 58 + b"\n")

    credentials = root / "drive-credentials"
    native = credentials / "rclone.conf"
    native.write_text(
        "[chronos-broker-recovery]\ntype = drive\nscope = drive.file\n"
        "client_id = fixture.apps.googleusercontent.com\nclient_secret = fixture-secret\n"
        'token = {"refresh_token":"fixture-only"}\nroot_folder_id = broker_root_fixture\n'
        "config_refresh_token = false\n", encoding="utf-8")
    assert not setup.storage._descriptor(native)["protected"]
    descriptor = credentials / "drive-delivery.json"
    descriptor_pin = _write(descriptor, {"schema_version": 1, "rclone_exe": str(helper),
                                        "rclone_sha256": helper_pin, "rclone_config": str(native),
                                        "remote_name": setup.delivery.REMOTE,
                                        "root_folder_id": "broker_root_fixture"})
    setup._secure_new(descriptor, directory=False)

    options = {"seed_sha256": seed_pin, "rollforward_config_sha256": rollforward_pin,
               "age_tool": tool, "age_tool_sha256": tool_pin, "recipient": recipient,
               "recipient_sha256": recipient_pin, "delivery_descriptor_sha256": descriptor_pin}
    config = root / "config.json"
    profile = root / "drive-profile.json"
    plan = setup.provision_config(**options)
    assert plan["status"] == "PLAN_ONLY" and plan["network_executed"] is False
    with pytest.raises(setup.SetupError, match="PLAN_CHANGED"):
        setup.provision_config(**options, apply=True, expected_plan_sha256="0" * 64)
    assert not config.exists() and not profile.exists()
    applied = setup.provision_config(**options, apply=True, expected_plan_sha256=plan["plan_sha256"])
    assert applied == {**plan, "status": "APPLIED"}
    setup._acl(profile)
    setup.storage.verify_path(config, directory=False)
    assert set(json.loads(config.read_bytes())) == setup.worker._CONFIG_FIELDS
    assert setup.worker.load_config(config, plan["config_sha256"]).target.root_folder_id == "broker_root_fixture"
    with pytest.raises(setup.SetupError, match="CONFIG_EXISTS"):
        setup.provision_config(**options, apply=True, expected_plan_sha256=plan["plan_sha256"])
