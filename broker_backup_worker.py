"""Opt-in broker recovery backup worker, isolated from DB backup and admission."""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import uuid

import broker_recovery as recovery
import broker_recovery_bundle as bundle
import broker_recovery_delivery as delivery
import broker_recovery_inventory as inventory
from broker_review_store import _no_links
from broker_service_storage import BACKUP_ROOT, read_private, verify_path
from collect_runtime import _file_lock
from drive_backup import md5
from installation_paths import relocated_path
from probe_broker_readonly import _Parser
import recovery_vault as vault
from server_backup import sha256


CONFIG_CONTRACT = "chronos.broker_backup_worker.v1"
STATE_CONTRACT = "chronos.broker_backup_state.v1"
ACK_CONTRACT = "chronos.encrypted_broker_recovery.v1.delivery"
STATE_NAME = "backup-state.json"
RUN_NAME = 'last-run.json'
RUN_CONTRACT = 'chronos.broker_backup_run.v1'
_CONFIG_FIELDS = {"contract", "seed_sha256", "rollforward_config_sha256", "tool_file", "tool_sha256",
                  "recipient_file", "recipient_sha256", "delivery_profile", "delivery_profile_sha256"}
_REF_FIELDS = {"run", "inventory_sha256", "manifest_sha256", "envelope_sha256"}
_PIN = re.compile(r"[0-9a-f]{64}")
_RUN = re.compile(r"run-[0-9a-f]{32}")


class BackupError(ValueError):
    """Fixed errors, without local paths, account fields or provider response text."""


def _pin(value):
    if not isinstance(value, str) or not _PIN.fullmatch(value):
        raise BackupError("BROKER_BACKUP_PIN")
    return value


def _encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")


def _private_json(path, limit=32_768):
    from broker_review_store import _parse

    return _parse(read_private(path, limit=limit))


def _new(path, data):
    with path.open("xb") as stream:
        verify_path(path, directory=False)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    if read_private(path, limit=len(data)) != data:
        raise BackupError("BROKER_BACKUP_READBACK")


@dataclass(frozen=True)
class Config:
    root: Path
    pin: str
    seed_pin: str
    rollforward_pin: str
    tool: dict
    recipient: Path
    recipient_pin: str
    target: object


def _pinned_file(value, pin, maximum):
    path = relocated_path(value)
    if not path.is_absolute() or not path.is_file() or path.stat().st_nlink != 1:
        raise BackupError("BROKER_BACKUP_INPUT")
    _no_links(path)
    if not 1 <= path.stat().st_size <= maximum or sha256(path) != _pin(pin):
        raise BackupError("BROKER_BACKUP_INPUT")
    return path


def load_config(path, expected_config_sha256):
    """Validate the dedicated installed worker profile locally, without contacting Drive."""
    from broker_review_store import _parse

    path = Path(path)
    if path != BACKUP_ROOT / "config.json":
        raise BackupError("BROKER_BACKUP_CONFIG_PATH")
    raw = read_private(path, limit=16_384, expected_sha256=_pin(expected_config_sha256))
    value = _parse(raw)
    if (type(value) is not dict or set(value) != _CONFIG_FIELDS or value["contract"] != CONFIG_CONTRACT
            or any(not isinstance(item, str) for item in value.values())):
        raise BackupError("BROKER_BACKUP_CONFIG")
    tool = vault.load_tool(_pinned_file(value["tool_file"], value["tool_sha256"], 16_384))
    recipient = _pinned_file(value["recipient_file"], value["recipient_sha256"], 256)
    vault._recipient(recipient)
    profile = _pinned_file(value["delivery_profile"], value["delivery_profile_sha256"], 16_384)
    target = delivery.load_target(profile, expected_profile_sha256=value["delivery_profile_sha256"])
    verify_path(path.parent/"runs", directory=True)
    return Config(path.parent, expected_config_sha256, _pin(value["seed_sha256"]),
                  _pin(value["rollforward_config_sha256"]), tool, recipient, value["recipient_sha256"], target)


def _ref(value):
    if (type(value) is not dict or set(value) != _REF_FIELDS or not isinstance(value["run"], str)
            or not _RUN.fullmatch(value["run"])):
        raise BackupError("BROKER_BACKUP_STATE")
    for field in _REF_FIELDS - {"run"}:
        _pin(value[field])
    return value


def _load_state(config):
    path = config.root/STATE_NAME
    try:
        path.lstat()
    except FileNotFoundError:
        return {"contract": STATE_CONTRACT, "config_sha256": config.pin, "current": None, "pending": None}
    state = _private_json(path)
    if (type(state) is not dict or set(state) != {"contract", "config_sha256", "current", "pending"}
            or state["contract"] != STATE_CONTRACT or state["config_sha256"] != config.pin):
        raise BackupError("BROKER_BACKUP_STATE")
    for key in ("current", "pending"):
        if state[key] is not None:
            _ref(state[key])
    if state["current"] is not None and state["pending"] is not None and state["current"]["run"] == state["pending"]["run"]:
        raise BackupError("BROKER_BACKUP_STATE")
    return state


def _save_state(config, state):
    path = config.root/STATE_NAME
    staged = config.root/(".state-" + uuid.uuid4().hex + ".tmp")
    raw = _encoded(state)
    _new(staged, raw)
    try:
        path.lstat()
    except FileNotFoundError:
        pass
    else:
        verify_path(path, directory=False)
    os.replace(staged, path)
    if read_private(path, limit=len(raw)) != raw:
        raise BackupError("BROKER_BACKUP_READBACK")


def _sealed(config, ref):
    folder = verify_path(config.root/"runs"/ref["run"], directory=True)
    sealed = verify_path(folder/"encrypted", directory=True)
    envelope_path = verify_path(sealed/"vault.json", directory=False)
    envelope, cipher = vault.inspect_envelope(envelope_path, ref["envelope_sha256"], vault_format=recovery.BROKER_VAULT)
    verify_path(cipher, directory=False)
    if (envelope["kit_manifest_sha256"] != ref["manifest_sha256"]
            or envelope["recipient_sha256"] != config.recipient_pin
            or envelope["age_sha256"] != config.tool["age_sha256"]):
        raise BackupError("BROKER_BACKUP_ENVELOPE_BINDING")
    return folder, envelope_path, envelope


def _ack(ack, ref, envelope_path, envelope, target):
    if (type(ack) is not dict or ack.get("contract") != ACK_CONTRACT
            or ack.get("root_folder_id") != target.root_folder_id
            or ack.get("profile_sha256") != target.profile_sha256
            or ack.get("envelope_sha256") != ref["envelope_sha256"]
            or ack.get("ciphertext_only") is not True or ack.get("retention") != "KEEP_ALL"
            or ack.get("activated") is not False or ack.get("full_restore_certified") is not False
            or ack.get("transfer_profile") != "recovery_large"):
        raise BackupError("BROKER_BACKUP_ACK")
    objects = ack.get("provider_objects")
    cipher_name = envelope["cipher_file"]
    members = {cipher_name: envelope_path.parent/cipher_name, cipher_name + ".json": envelope_path}
    if (not isinstance(objects, list) or len(objects) != 2 or {item["name"] for item in objects} != set(members)
            or len({item["id"] for item in objects}) != 2
            or any(not isinstance(item["id"], str) or not item["id"]
                   or type(item["size"]) is not int or item["size"] != members[item["name"]].stat().st_size
                   or item["md5"] != md5(members[item["name"]]) for item in objects)):
        raise BackupError("BROKER_BACKUP_ACK")


def _stage(config, selected, plan):
    if shutil.disk_usage(config.root).free < 3 * plan["bytes"] + 128 * 1024**2:
        raise BackupError("BROKER_BACKUP_SPACE")
    name = "run-" + uuid.uuid4().hex
    folder = config.root/"runs"/name
    folder.mkdir(exist_ok=False)
    verify_path(folder, directory=True)
    plain = folder/"working-copy"
    packed = bundle.pack(selected, plain, expected_inventory_sha256=plan["inventory_sha256"],
                         acl_check=lambda path: verify_path(path, directory=True), protect_path=verify_path)
    manifest = packed["manifest_sha256"]
    _, _, pin = vault.review(plain, config.recipient, config.tool,
                            expected_manifest_sha256=manifest, vault_format=recovery.BROKER_VAULT)
    encrypted = vault.seal(plain, config.recipient, config.tool, folder/"encrypted",
                           expected_manifest_sha256=manifest, expected_plan_sha256=pin,
                           acl_check=lambda path: verify_path(path, directory=True),
                           vault_format=recovery.BROKER_VAULT)
    ref = {"run": name, "inventory_sha256": plan["inventory_sha256"], "manifest_sha256": manifest,
           "envelope_sha256": encrypted["envelope_sha256"]}
    _sealed(config, ref)
    # Only this launch's exact transient copy is disposable after full readback.
    bundle.verify(plain, expected_manifest_sha256=manifest)
    if plain.resolve(strict=True) != plain or plain.parent != folder or folder.parent != config.root/"runs":
        raise BackupError("BROKER_BACKUP_SCOPE")
    shutil.rmtree(plain)
    return ref


def _capture(config):
    return inventory.capture_inventory(expected_seed_sha256=config.seed_pin,
                                       expected_config_sha256=config.rollforward_pin)


def _run_locked(config, uploader):
    state = _load_state(config)
    current, pending = state["current"], state["pending"]
    if current is not None:
        folder, envelope_path, envelope = _sealed(config, current)
        _ack(_private_json(folder/"ack.json"), current, envelope_path, envelope, config.target)
    if pending is None:
        selected = _capture(config)
        plan = bundle.plan(selected)
        if current is not None and current["inventory_sha256"] == plan["inventory_sha256"]:
            return {"status": "ALREADY_VERIFIED", "network_executed": False}
        pending = _stage(config, selected, plan)
        state["pending"] = pending
        _save_state(config, state)  # Before the first provider request.
    folder, envelope_path, envelope = _sealed(config, pending)
    ack_path = folder/"ack.json"
    if ack_path.exists():
        ack = _private_json(ack_path)
        network = False
    else:
        ack = uploader(envelope_path, config.target, expected_envelope_sha256=pending["envelope_sha256"])
        network = True
        _ack(ack, pending, envelope_path, envelope, config.target)
        staged_ack = folder/(".ack-" + uuid.uuid4().hex + ".tmp")
        raw_ack = _encoded(ack)
        _new(staged_ack, raw_ack)
        os.rename(staged_ack, ack_path)
        if read_private(ack_path, limit=len(raw_ack)) != raw_ack:
            raise BackupError("BROKER_BACKUP_READBACK")
    _ack(ack, pending, envelope_path, envelope, config.target)
    state.update(current=pending, pending=None)
    _save_state(config, state)
    return {"status": "VERIFIED", "network_executed": network, "encrypted_at": envelope["created_at"]}


def _record_run(config,started,status):
    target=config.root/RUN_NAME
    if target.exists():verify_path(target,directory=False)
    state_path=config.root/STATE_NAME
    state_pin=hashlib.sha256(read_private(state_path,limit=32768)).hexdigest() if state_path.exists() else None
    value={'contract':RUN_CONTRACT,'config_sha256':config.pin,'started_at':started,
        'finished_at':None if status=='RUNNING' else datetime.now(timezone.utc).isoformat(),
        'status':status,'state_sha256':state_pin}
    staged=config.root/('.run-'+uuid.uuid4().hex+'.tmp')
    _new(staged,_encoded(value))
    os.replace(staged,target)


def run(config, *, uploader=None):
    """Run one bounded snapshot or retry the exact previously staged ciphertext."""
    lock = config.root/"backup.lock"
    try:
        lock.lstat()
    except FileNotFoundError:
        pass
    else:
        verify_path(lock, directory=False)
    with _file_lock(lock, wait=False):
        verify_path(lock, directory=False)
        started=datetime.now(timezone.utc).isoformat()
        try:
            _record_run(config,started,'RUNNING')
            result=_run_locked(config, uploader or delivery.deliver)
        except Exception:
            _record_run(config,started,'FAILED')
            raise
        _record_run(config,started,result['status'])
        return result


def main(argv=None):
    parser = _Parser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--expected-config-sha256", required=True)
    parser.add_argument("--apply", action="store_true")
    try:
        args = parser.parse_args(argv)
        config = load_config(args.config, args.expected_config_sha256)
        if args.apply:
            from run_broker_collection import _require_service_principal
            _require_service_principal()
            result = run(config)
        else:
            result = {"status": "PLAN_ONLY", "network_executed": False, **bundle.plan(_capture(config))}
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, OverflowError):
        print(json.dumps({"status": "FAILED", "reason_code": "BROKER_BACKUP_NOT_VERIFIED"}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
