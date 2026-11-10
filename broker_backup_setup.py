"""Provision fixed broker backup storage and a separately reviewed worker profile."""

import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import uuid

import broker_backup_worker as worker
import broker_collection_state as collection
from broker_credentials import ADMINISTRATORS_SID, FULL_CONTROL, LOCAL_SERVICE_SID, SYNCHRONIZE, SYSTEM_SID
import broker_recovery_delivery as delivery
from broker_review_store import _acl, _no_links, _secure_new
import broker_rollforward_store as rollforward
import broker_service_storage as storage
import recovery_vault as vault


PLAN_CONTRACT = "chronos.broker_backup_setup.v1"


class SetupError(ValueError):
    """Fixed, public diagnostics."""


def _missing(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    return False


def _require_admin():
    if os.name != "nt" or not ctypes.windll.shell32.IsUserAnAdmin():
        raise SetupError("BROKER_BACKUP_SETUP_ADMIN_REQUIRED")


def _directories():
    root = storage.BACKUP_ROOT
    return root, root / "runs", root / "drive-credentials"


def _verify_directory(path):
    storage.verify_path(path, directory=True)
    if not storage._descriptor(path)["protected"]:
        raise SetupError("BROKER_BACKUP_SETUP_DIRECTORY_ACL")


def _protect_directory(path):
    import win32security as security

    dacl = security.ACL()
    for sid, mask in ((ADMINISTRATORS_SID, FULL_CONTROL), (SYSTEM_SID, FULL_CONTROL),
                      (LOCAL_SERVICE_SID, storage._MODIFY | SYNCHRONIZE)):
        dacl.AddAccessAllowedAceEx(security.ACL_REVISION, 3, mask, security.ConvertStringSidToSid(sid))
    security.SetNamedSecurityInfo(
        str(path), security.SE_FILE_OBJECT,
        security.OWNER_SECURITY_INFORMATION | security.DACL_SECURITY_INFORMATION
        | security.PROTECTED_DACL_SECURITY_INFORMATION,
        security.ConvertStringSidToSid(ADMINISTRATORS_SID), None, dacl, None,
    )


def provision_storage(*, apply=False):
    root, *children = _directories()
    _no_links(root.parent)
    if (not root.is_absolute() or ".." in root.parts or not root.parent.is_dir()
            or os.name != "nt" or ctypes.windll.kernel32.GetDriveTypeW(str(root.anchor)) != 3):
        raise SetupError("BROKER_BACKUP_SETUP_STORAGE_PATH")
    if not _missing(root):
        raise SetupError("BROKER_BACKUP_SETUP_STORAGE_EXISTS")
    if apply:
        _require_admin()
        for directory in (root, *children):
            directory.mkdir()
            _protect_directory(directory)
            _verify_directory(directory)
    return {"stage": "storage", "status": "APPLIED" if apply else "PLAN_ONLY",
            "directory_count": 3, "network_executed": False}


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _write_new(path, raw):
    staged = path.with_name(".setup-" + uuid.uuid4().hex + ".tmp")
    with staged.open("xb") as stream:
        _secure_new(staged, directory=False)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    # On Windows rename is exclusive and retains the protected file ACL.
    staged.rename(path)
    _check_file(path, raw)


def _check_file(path, raw):
    worker._pinned_file(path, _hash(raw), len(raw))
    _acl(path)


def provision_config(*, seed_sha256, rollforward_config_sha256, age_tool, age_tool_sha256,
                     recipient, recipient_sha256, delivery_descriptor_sha256,
                     expected_plan_sha256=None, apply=False):
    if apply != (expected_plan_sha256 is not None):
        raise SetupError("BROKER_BACKUP_SETUP_PLAN_REQUIRED")
    for pin in (seed_sha256, rollforward_config_sha256, age_tool_sha256, recipient_sha256,
                delivery_descriptor_sha256):
        worker._pin(pin)

    root, runs, credentials = _directories()
    for directory in (root, runs, credentials):
        _verify_directory(directory)
    config_path = root / "config.json"
    if not _missing(config_path):
        raise SetupError("BROKER_BACKUP_SETUP_CONFIG_EXISTS")

    storage.read_private(storage.STATE_ROOT / "seed.json", limit=collection._MAX_SEED,
                         expected_sha256=seed_sha256)
    rollforward_raw = storage.read_private(storage.STATE_ROOT / rollforward.CONFIG_NAME,
                                          limit=rollforward._MAX_CONFIG,
                                          expected_sha256=rollforward_config_sha256)
    rollforward._config(rollforward_raw, seed_sha256)

    tool_path = worker._pinned_file(age_tool, age_tool_sha256, 16_384)
    vault.load_tool(tool_path)
    recipient_path = worker._pinned_file(recipient, recipient_sha256, 256)
    vault._recipient(recipient_path)

    descriptor = credentials / "drive-delivery.json"
    _acl(descriptor)
    target = delivery.verify_descriptor(descriptor, expected_sha256=delivery_descriptor_sha256)
    if Path(target["rclone_config"]) != credentials / "rclone.conf":
        raise SetupError("BROKER_BACKUP_SETUP_CREDENTIAL_PATH")

    profile_path = root / "drive-profile.json"
    profile_raw = worker._encoded({"contract": delivery.PROFILE_CONTRACT,
                                  "delivery_config": str(descriptor),
                                  "delivery_config_sha256": delivery_descriptor_sha256})
    config_raw = worker._encoded({"contract": worker.CONFIG_CONTRACT,
                                 "seed_sha256": seed_sha256,
                                 "rollforward_config_sha256": rollforward_config_sha256,
                                 "tool_file": str(tool_path), "tool_sha256": age_tool_sha256,
                                 "recipient_file": str(recipient_path), "recipient_sha256": recipient_sha256,
                                 "delivery_profile": str(profile_path),
                                 "delivery_profile_sha256": _hash(profile_raw)})
    profile_exists = not _missing(profile_path)
    if profile_exists:
        _check_file(profile_path, profile_raw)
    plan = {"contract": PLAN_CONTRACT, "stage": "config", "config_sha256": _hash(config_raw),
            "delivery_profile_sha256": _hash(profile_raw)}
    plan_sha256 = _hash(worker._encoded(plan))
    if apply:
        _require_admin()
        if expected_plan_sha256 != plan_sha256:
            raise SetupError("BROKER_BACKUP_SETUP_PLAN_CHANGED")
        if not profile_exists:
            _write_new(profile_path, profile_raw)
        delivery.load_target(profile_path, expected_profile_sha256=plan["delivery_profile_sha256"])
        _write_new(config_path, config_raw)
        worker.load_config(config_path, plan["config_sha256"])
    return {**plan, "plan_sha256": plan_sha256, "status": "APPLIED" if apply else "PLAN_ONLY",
            "network_executed": False}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise SetupError("BROKER_BACKUP_SETUP_ARGUMENTS")


def main(argv=None):
    parser = _Parser(description=__doc__)
    modes = parser.add_subparsers(dest="stage", required=True)
    modes.add_parser("storage").add_argument("--apply", action="store_true")
    config = modes.add_parser("config")
    config.add_argument("--expected-seed-sha256", dest="seed_sha256", required=True)
    config.add_argument("--expected-rollforward-config-sha256", dest="rollforward_config_sha256", required=True)
    for name in ("age-tool", "age-tool-sha256", "recipient", "recipient-sha256", "delivery-descriptor-sha256"):
        config.add_argument("--" + name, required=True)
    config.add_argument("--expected-plan-sha256")
    config.add_argument("--apply", action="store_true")
    try:
        args = vars(parser.parse_args(argv))
        stage = args.pop("stage")
        result = provision_storage(**args) if stage == "storage" else provision_config(**args)
    except SetupError as exc:
        print(json.dumps({"status": "FAILED", "error": str(exc), "network_executed": False}))
        return 1
    except Exception:
        print(json.dumps({"status": "FAILED", "error": "BROKER_BACKUP_SETUP_UNVERIFIED", "network_executed": False}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
