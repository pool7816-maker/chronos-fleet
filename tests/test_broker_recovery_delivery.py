"""Synthetic checks for opt-in broker Drive delivery; no network."""

import json

import pytest

import broker_recovery_delivery as delivery
from broker_recovery import BROKER_VAULT
import recovery_vault as vault
from server_backup import sha256
from tests.test_recovery_vault import provider


BROKER_ROOT = "broker_fixture_01"
DB_ROOT = "db_fixture_root_01"


def _write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return sha256(path)


@pytest.fixture
def configuration(tmp_path, monkeypatch):
    broker, db = tmp_path/"broker", tmp_path/"db"
    broker.mkdir()
    db.mkdir()
    helper = tmp_path/"helper.exe"
    helper.write_bytes(b"fixture helper only")

    def descriptor(native, name, root):
        return {"schema_version": 1, "rclone_exe": str(helper), "rclone_sha256": sha256(helper),
                "rclone_config": str(native), "remote_name": name, "root_folder_id": root}

    # Leave the DB OAuth file absent. Exclusion uses only the registered DB descriptor.
    db_config = db/"db-delivery.json"
    _write(db_config, descriptor(db/"missing_db_oauth.conf", "chronos-backup", DB_ROOT))
    database = db/"chronos.db"
    _write(db/"backup-cycle.json", {"schema_version": 1, "db_path": str(database),
                                   "backup_directory": str(db/"backups"), "delivery_config": str(db_config)})
    monkeypatch.setattr(delivery.host_config, "load", lambda: {
        "host_role": "PRIMARY", "database_role": "PRODUCTION", "db_path": str(database)})
    monkeypatch.setattr(delivery, "private_directory", lambda path: None)

    native = broker/"rclone.conf"
    native.write_text(
        "[chronos-broker-recovery]\ntype = drive\nscope = drive.file\n"
        "client_id = broker-fixture.apps.googleusercontent.com\nclient_secret = fixture\n"
        "token = {\"refresh_token\":\"fixture-only\"}\nroot_folder_id = "+BROKER_ROOT+"\n", encoding="utf-8")
    broker_config = broker/"broker-delivery.json"
    profile = broker/"profile.json"

    def apply(*, root=BROKER_ROOT, native_file=native, config_file=broker_config):
        if config_file == broker_config:
            _write(config_file, descriptor(native_file, delivery.REMOTE, root))
        pin = _write(profile, {"contract": delivery.PROFILE_CONTRACT, "delivery_config": str(config_file),
                               "delivery_config_sha256": sha256(config_file)})
        return delivery.load_target(profile, expected_profile_sha256=pin)

    return apply, native, broker_config, db_config


def _capsule(tmp_path, *, kind=BROKER_VAULT):
    folder = tmp_path/"capsule"
    folder.mkdir()
    cipher = folder/("chronos_private_"+"a"*32+".zip.age")
    cipher.write_bytes(b"synthetic ciphertext")
    envelope = folder/"vault.json"
    proof = _write(envelope, {"contract": kind.contract, "kit_manifest_sha256": "a"*64,
        "kit_inventory_sha256": "b"*64, "recipient_sha256": "c"*64, "age_sha256": "d"*64, "bytes": 120,
        "retention": "KEEP_ALL", "created_at": "2026-11-09T00:00:00+00:00", "plan_sha256": "e"*64,
        "cipher_file": cipher.name, "cipher_sha256": sha256(cipher), "cipher_bytes": cipher.stat().st_size,
        "activated": False, "full_restore_certified": False})
    return envelope, proof, cipher.name


def test_dedicated_roundtrip_and_retry_keep_only_immutable_cipher_and_envelope(configuration, tmp_path):
    configure, _, _, _ = configuration
    target = configure()
    envelope, pin, name = _capsule(tmp_path)
    runner, remote, calls = provider()
    plan = delivery.inspect_delivery(envelope, target, expected_envelope_sha256=pin)
    assert plan["network_executed"] is False and not calls
    assert target.root_folder_id == BROKER_ROOT and plan["profile_sha256"] == target.profile_sha256

    proof = delivery.deliver(envelope, target, expected_envelope_sha256=pin, runner=runner)
    assert proof["contract"] == delivery.DELIVERY_CONTRACT and proof["ciphertext_only"]
    assert proof["root_folder_id"] == BROKER_ROOT and proof["profile_sha256"] == target.profile_sha256
    assert set(remote) == {name, name+".json"}
    assert all(args[-2:] == ["--drive-root-folder-id", BROKER_ROOT] for args in calls)

    retried = delivery.deliver(envelope, target, expected_envelope_sha256=pin, runner=runner)
    assert all(item["reused"] for item in retried["provider_objects"])
    assert sum(args[0] == "copyto" for args in calls) == 2
    new = tmp_path/"downloaded"
    checked = delivery.retrieve(name+".json", target, new, expected_envelope_sha256=pin,
                                runner=runner, acl_check=lambda path: None)
    assert checked["download_verified"] and checked["profile_sha256"] == target.profile_sha256
    assert (new/"vault.json").read_bytes() == envelope.read_bytes()
    assert (new/name).read_bytes() == remote[name]


@pytest.mark.parametrize("kind", ["root", "descriptor", "credentials"])
def test_db_backup_overlap_is_rejected_before_access_to_its_credentials(configuration, kind):
    configure, native, _, db_config = configuration
    kwargs = {"root": DB_ROOT} if kind == "root" else {"config_file": db_config} if kind == "descriptor" else {}
    if kind == "credentials":
        copied = db_config.parent/native.name
        copied.write_bytes(native.read_bytes())
        kwargs["native_file"] = copied
    with pytest.raises(delivery.BrokerRecoveryDeliveryError, match="BROKER_DRIVE_DB_BACKUP_OVERLAP"):
        configure(**kwargs)


def test_changed_descriptor_or_unreviewed_native_option_blocks_remote(configuration, tmp_path):
    configure, native, descriptor, _ = configuration
    target = configure()
    envelope, pin, _ = _capsule(tmp_path)
    runner, _, calls = provider()
    descriptor.write_bytes(descriptor.read_bytes()+b" ")
    with pytest.raises(delivery.BrokerRecoveryDeliveryError, match="BROKER_DRIVE_CONFIG_PIN"):
        delivery.deliver(envelope, target, expected_envelope_sha256=pin, runner=runner)
    assert not calls
    target = configure()
    native.write_bytes(native.read_bytes()+b"endpoint = https://fixture.invalid\n")
    with pytest.raises(delivery.BrokerRecoveryDeliveryError, match="BROKER_DRIVE_NATIVE_SCOPE"):
        delivery.deliver(envelope, target, expected_envelope_sha256=pin, runner=runner)
    assert not calls


def test_ordinary_db_capsule_fails_before_transfer_or_before_cipher_download(configuration, tmp_path):
    configure, _, _, _ = configuration
    target = configure()
    envelope, pin, name = _capsule(tmp_path, kind=vault.PRIVATE_KIT)
    runner, remote, calls = provider()
    with pytest.raises(ValueError, match="Invalid encrypted envelope"):
        delivery.deliver(envelope, target, expected_envelope_sha256=pin, runner=runner)
    assert not calls
    remote[name+".json"], remote[name] = envelope.read_bytes(), (envelope.parent/name).read_bytes()
    new = tmp_path/"downloaded"
    with pytest.raises(ValueError, match="Invalid encrypted envelope"):
        delivery.retrieve(name+".json", target, new, expected_envelope_sha256=pin,
                          runner=runner, acl_check=lambda path: None)
    assert list(new.iterdir()) == [new/"vault.json"]
    assert sum(args[0] == "copyto" for args in calls) == 1


def test_mid_transfer_native_root_drift_preserves_remote(configuration, tmp_path):
    configure, native, _, _ = configuration
    target = configure()
    envelope, pin, _ = _capsule(tmp_path)
    runner, remote, calls = provider()

    def drift(config, args):
        result = runner(config, args)
        native.write_text(native.read_text(encoding="utf-8").replace(BROKER_ROOT, DB_ROOT), encoding="utf-8")
        return result

    with pytest.raises(delivery.BrokerRecoveryDeliveryError, match="BROKER_DRIVE_NATIVE_SCOPE"):
        delivery.deliver(envelope, target, expected_envelope_sha256=pin, runner=drift)
    assert not remote and len(calls) == 1


def test_only_cipher_copy_uses_large_transfer_budget(configuration, tmp_path, monkeypatch):
    configure, _, _, _ = configuration
    target = configure()
    envelope, pin, _ = _capsule(tmp_path)
    runner, _, _ = provider()
    selected = []

    def factory(profile):
        def run(config, args):
            selected.append((profile, args))
            return runner(config, args)
        return run

    monkeypatch.setattr(delivery.drive_backup, "runner_for", factory)
    delivery.deliver(envelope, target, expected_envelope_sha256=pin)
    copies = [(profile, args[2]) for profile, args in selected if args[0] == "copyto"]
    assert [profile for profile, _ in copies] == ["recovery_large", "periodic"]
    assert all(profile == "periodic" for profile, args in selected if args[0] == "lsjson")
