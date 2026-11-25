"""Explicit Drive transfer for one protected broker recovery capsule."""

import configparser
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re

import backup_cycle
from broker_recovery import BROKER_VAULT
from broker_review_store import _no_links, _parse
from broker_service_storage import BACKUP_ROOT, verify_path
import drive_backup
import host_config
import recovery_kit
import recovery_vault
from setup_drive_credentials import private_directory
from installation_paths import relocated_path


PROFILE_CONTRACT = "chronos.broker_recovery_drive.v1"
DELIVERY_CONTRACT = BROKER_VAULT.contract + ".delivery"
REMOTE = "chronos-broker-recovery"
TRANSFER_PROFILE = "recovery_large"
_JSON_LIMIT = 16 * 1024
_NATIVE_LIMIT = 64 * 1024
_NATIVE_FIELDS = {"type", "scope", "client_id", "client_secret", "token", "root_folder_id"}


class BrokerRecoveryDeliveryError(drive_backup.DeliveryError):
    """Fixed diagnostics exclude credentials and private locations."""


@dataclass(frozen=True)
class BrokerDriveTarget:
    profile_path: Path = field(repr=False)
    profile_sha256: str
    root_folder_id: str = field(repr=False)


def _single_file(path):
    path = relocated_path(path)
    file = recovery_kit.absolute(path)
    _no_links(Path(path))
    if not file.is_file() or file.stat().st_nlink != 1:
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_FILE")
    return file


def _read(file, limit):
    with file.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not 0 < len(raw) <= limit:
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_FILE_SIZE")
    return raw


def _json(file, pin=None):
    raw = _read(file, _JSON_LIMIT)
    if pin is not None and hashlib.sha256(raw).hexdigest() != pin:
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_CONFIG_PIN")
    value = _parse(raw)
    if not isinstance(value, dict):
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_CONFIG")
    return value


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_CONFIG_PIN")
    return value


def _root(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", value):
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_ROOT")
    return value


def _db_backup_target():
    """Read the installed backup descriptors, without reading its OAuth file."""
    settings = host_config.load()
    if (not settings or settings.get("host_role") != "PRIMARY"
            or settings.get("database_role") != "PRODUCTION"):
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_DB_BACKUP_UNKNOWN")
    database = recovery_kit.absolute(settings["db_path"])
    cycle = backup_cycle.load(_single_file(database.parent / "backup-cycle.json"))
    if recovery_kit.absolute(cycle["db_path"]) != database:
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_DB_BACKUP_UNKNOWN")
    descriptor = _single_file(cycle["delivery_config"])
    value = _json(descriptor)
    if set(value) != drive_backup.FIELDS or type(value["schema_version"]) is not int or value["schema_version"] != 1:
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_DB_BACKUP_UNKNOWN")
    return descriptor, recovery_kit.absolute(relocated_path(value["rclone_config"])), _root(value["root_folder_id"])


def _verify_native_scope(native, root):
    """Accept a single native Drive profile with a small fixed option allowlist."""
    if Path(native).is_relative_to(BACKUP_ROOT):
        # Rclone can atomically refresh its token, inheriting the dedicated
        # credentials directory's ACL on the replacement file.
        verify_path(native, directory=False)
    else:
        private_directory(native)
    credentials = configparser.ConfigParser(interpolation=None)
    try:
        credentials.read_string(_read(_single_file(native), _NATIVE_LIMIT).decode("utf-8"))
    except (OSError, ValueError, TypeError, configparser.Error):
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_NATIVE_SCOPE") from None
    if credentials.defaults() or credentials.sections() != [REMOTE]:
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_NATIVE_SCOPE")
    remote = credentials[REMOTE]
    optional = set(remote) - _NATIVE_FIELDS
    if (not _NATIVE_FIELDS <= set(remote) or not optional <= {"team_drive", "config_refresh_token"}
            or remote.get("team_drive", "") or remote.get("config_refresh_token", "false") != "false"
            or remote["type"] != "drive" or remote["scope"] != "drive.file"
            or remote["root_folder_id"] != root):
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_NATIVE_SCOPE")


def _load(path, expected_profile_sha256):
    profile_path = _single_file(path)
    private_directory(profile_path.parent)
    private_directory(profile_path)
    profile = _json(profile_path, _sha(expected_profile_sha256))
    if (set(profile) != {"contract", "delivery_config", "delivery_config_sha256"}
            or profile["contract"] != PROFILE_CONTRACT or not isinstance(profile["delivery_config"], str)):
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_CONFIG")
    value = verify_descriptor(profile["delivery_config"], expected_sha256=profile["delivery_config_sha256"])
    return BrokerDriveTarget(profile_path, expected_profile_sha256, value["root_folder_id"]), value


def verify_descriptor(path, *, expected_sha256):
    """Validate an installed broker Drive descriptor without a profile or network calls."""
    descriptor_path = _single_file(path)
    db_path, db_credentials, db_root = _db_backup_target()
    if descriptor_path == db_path:
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_DB_BACKUP_OVERLAP")
    private_directory(descriptor_path.parent)
    private_directory(descriptor_path)
    descriptor_pin = _sha(expected_sha256)
    value = _json(descriptor_path, descriptor_pin)
    if (set(value) != drive_backup.FIELDS or type(value["schema_version"]) is not int or value["schema_version"] != 1
            or value["remote_name"] != REMOTE or not isinstance(value["rclone_config"], str)):
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_CONFIG")
    root, native = _root(value["root_folder_id"]), _single_file(value["rclone_config"])
    if (root == db_root or native.parent.is_relative_to(db_credentials.parent)
            or db_credentials.parent.is_relative_to(native.parent)):
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_DB_BACKUP_OVERLAP")
    private_directory(native.parent)
    _verify_native_scope(native, root)
    selected = {**value, "rclone_exe": str(relocated_path(value["rclone_exe"])),
                "rclone_config": str(relocated_path(value["rclone_config"]))}
    if drive_backup.load(descriptor_path) != selected or _json(descriptor_path, descriptor_pin) != value:
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_CONFIG_PIN")
    return selected


def _checked(path, expected_profile_sha256):
    try:
        return _load(path, expected_profile_sha256)
    except BrokerRecoveryDeliveryError:
        raise
    except (OSError, TypeError, ValueError, KeyError, RuntimeError, configparser.Error):
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_UNVERIFIED") from None


def load_target(path, *, expected_profile_sha256):
    """Verify a pinned broker-only Drive profile locally."""
    return _checked(path, expected_profile_sha256)[0]


def _configuration(target):
    if not isinstance(target, BrokerDriveTarget):
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_TARGET_REQUIRED")
    current, value = _checked(target.profile_path, target.profile_sha256)
    if current != target:
        raise BrokerRecoveryDeliveryError("BROKER_DRIVE_ROOT")
    return value


def inspect_delivery(envelope_path, target, *, expected_envelope_sha256):
    """Confirm the typed source and independently pinned destination locally."""
    _configuration(target)
    envelope, _ = recovery_vault.inspect_envelope(envelope_path, _sha(expected_envelope_sha256),
                                                   vault_format=BROKER_VAULT)
    return {"contract": DELIVERY_CONTRACT, "envelope_sha256": expected_envelope_sha256,
            "cipher_bytes": envelope["cipher_bytes"], "profile_sha256": target.profile_sha256,
            "transfer_profile": TRANSFER_PROFILE, "network_executed": False}


def _scoped_runner(config, runner):
    short = runner or drive_backup.runner_for("periodic")
    large = runner or drive_backup.runner_for(TRANSFER_PROFILE)
    root, native = config["root_folder_id"], config["rclone_config"]

    def run(config, arguments):
        _verify_native_scope(native, root)
        is_cipher_copy = arguments[0] == "copyto" and any(name.endswith(".zip.age") for name in arguments[1:3])
        selected = large if is_cipher_copy else short
        return selected(config, [*arguments, "--drive-root-folder-id", root])

    return run


def deliver(envelope_path, target, *, expected_envelope_sha256, runner=None):
    config = _configuration(target)
    proof = recovery_vault.deliver(envelope_path, config, expected_envelope_sha256=_sha(expected_envelope_sha256),
                                   runner=_scoped_runner(config, runner), profile=TRANSFER_PROFILE,
                                   vault_format=BROKER_VAULT)
    return {**proof, "profile_sha256": target.profile_sha256}


def retrieve(remote_name, target, local_target, *, expected_envelope_sha256, runner=None,
             acl_check=recovery_kit._default_acl):
    config = _configuration(target)
    proof = recovery_vault.retrieve(remote_name, config, local_target,
                                    expected_envelope_sha256=_sha(expected_envelope_sha256),
                                    runner=_scoped_runner(config, runner),
                                    profile=TRANSFER_PROFILE, vault_format=BROKER_VAULT, acl_check=acl_check)
    return {**proof, "contract": BROKER_VAULT.contract + ".retrieval", "root_folder_id": target.root_folder_id,
            "profile_sha256": target.profile_sha256}
