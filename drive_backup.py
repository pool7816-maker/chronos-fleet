"""Explicit Drive delivery using private rclone credentials. No automatic network.

Default CLI verifies local metadata only. --apply uploads immutable DB+manifest,
then reads provider metadata in a fresh CLI process. No sync/delete/mount/funnel.
"""
from __future__ import annotations

import argparse
import configparser
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

from server_backup import absolute, verify, sha256, _new_json
from installation_paths import relocated_path

FIELDS = {"schema_version", "rclone_exe", "rclone_sha256", "rclone_config", "remote_name", "root_folder_id"}


class DeliveryError(RuntimeError):
    """Only allowlisted diagnostics; never retain helper output or locators."""

    def __init__(self, message, *, diagnostic=None):
        super().__init__(message)
        self.diagnostic = diagnostic


def load(path):
    value = json.loads(absolute(path).read_text(encoding="utf-8"))
    if (not isinstance(value, dict) or set(value) != FIELDS or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
            or any(not isinstance(value[name], str) for name in FIELDS - {"schema_version"})
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value["remote_name"])
            or not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", value["root_folder_id"])
            or not re.fullmatch(r"[0-9a-f]{64}", value["rclone_sha256"])):
        raise DeliveryError("Invalid private Drive delivery configuration")
    for name in ("rclone_exe", "rclone_config"):
        value[name] = str(relocated_path(value[name]))
        if not absolute(value[name]).is_file():
            raise DeliveryError("Existing verified helper/private credential file required")
    if sha256(value["rclone_exe"]) != value["rclone_sha256"]:
        raise DeliveryError("Rclone binary changed; review the replacement")
    credentials = configparser.ConfigParser(interpolation=None)
    credentials.read(value["rclone_config"], encoding="utf-8")
    remote = credentials[value["remote_name"]]
    if (remote.get("type") != "drive" or remote.get("scope") != "drive.file"
            or remote.get("root_folder_id") != value["root_folder_id"]
            or remote.get("team_drive", "") or remote.get("service_account_file", "")):
        raise DeliveryError("Dedicated app-file scope and exact private root folder required")
    # Rclone's shared Drive client retires during 2026. Never certify it as an
    # unattended production credential, even if a temporary login still works.
    if (not re.fullmatch(r"[A-Za-z0-9._-]+\.apps\.googleusercontent\.com", remote.get("client_id", ""))
            or not remote.get("client_secret", "").strip()):
        raise DeliveryError("Dedicated Google desktop OAuth client required for unattended backup")
    token = json.loads(remote.get("token", "{}"))
    if not isinstance(token, dict) or not token.get("refresh_token"):
        raise DeliveryError("Complete the private Google login before delivery")
    if any(name.startswith("RCLONE_") for name in os.environ):
        raise DeliveryError("Remove rclone environment overrides; values are not printed")
    return value


def md5(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "md5").hexdigest()


TRANSFER_PROFILES = ("periodic", "recovery_large")


def runner_for(profile="periodic"):
    """Finite profiles, no caller-supplied flags or unbounded timeouts."""
    if profile not in TRANSFER_PROFILES:
        raise DeliveryError("Unknown Drive transfer profile")

    def run(config, arguments):
        return _run(config, arguments, profile=profile)
    return run


def _run(config, arguments, *, profile="periodic"):
    if profile not in TRANSFER_PROFILES:
        raise DeliveryError("Unknown Drive transfer profile")
    # Metadata/envelope commands keep the short budget, even in a large transfer.
    large_copy = profile == "recovery_large" and arguments[0] == "copyto"
    idle, wall = (120, 600) if large_copy else (30, 90)
    if any(name.startswith("RCLONE_") for name in os.environ):
        raise DeliveryError("Remove rclone environment overrides; values are not printed")
    if sha256(config["rclone_exe"]) != config["rclone_sha256"]:
        raise DeliveryError("Rclone binary changed; review the replacement")
    command = [config["rclone_exe"], "--config", config["rclone_config"],
               "--retries", "1", "--low-level-retries", "1", "--contimeout", "10s", "--timeout", f"{idle}s"]
    if large_copy:
        command += ["--drive-chunk-size", "1Mi"]
    command += arguments
    started = time.monotonic()
    size = None
    if arguments[0] == "copyto":
        # Local upload size only. A download's expected size is checked by its caller.
        candidate = Path(arguments[1])
        if candidate.is_file():
            size = candidate.stat().st_size

    def failed(code, returncode=None, timeout_kind=None):
        return DeliveryError("Drive helper failed; preserve local assets and reconcile remote objects",
                             diagnostic={"code": code, "stage": "copy" if arguments[0] == "copyto" else "metadata",
                                         "profile": profile, "timeout_kind": timeout_kind,
                                         "returncode": returncode, "bytes": size,
                                         "elapsed_seconds": round(time.monotonic() - started, 3)})
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=wall, check=False,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise failed("PROCESS_TIMEOUT", timeout_kind="PROCESS") from None
    except OSError:
        raise failed("HELPER_UNAVAILABLE") from None
    if result.returncode:
        # A text diagnostic cannot reliably distinguish connect/idle timeouts.
        # Inspect only for classification; never attach stderr or the command.
        network_timeout = any(word in result.stderr.lower() for word in ("i/o timeout", "timed out", "timeout exceeded"))
        raise failed("NETWORK_TIMEOUT" if network_timeout else "HELPER_FAILED", result.returncode,
                     "CONNECT_OR_IDLE" if network_timeout else None) from None
    return result.stdout


def exact_object(config, name, *, runner=_run):
    """List an exact root child, detecting duplicate Drive names. No stat fallback.

    Empty success means absent; a failed list means UNKNOWN and must stop writes.
    """
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name in (".", ".."):
        raise DeliveryError("Plain immutable object filename required")
    try:
        items = json.loads(runner(config, ["lsjson", config["remote_name"] + ":", "--max-depth", "1",
                                           "--hash", "--include", "/" + name]))
    except (ValueError, TypeError):
        raise DeliveryError("Invalid provider listing; remote state UNKNOWN") from None
    if (not isinstance(items, list) or any(not isinstance(item, dict) or item.get("Name") != name
                                         or item.get("Path") != name for item in items)):
        raise DeliveryError("Unexpected provider listing; remote state UNKNOWN")
    if len(items) > 1:
        raise DeliveryError("Ambiguous duplicate provider objects; preserve all evidence")
    return items[0] if items else None


def verify_object(metadata, *, size, checksum, expected_id=None):
    if (not isinstance(metadata, dict) or metadata.get("IsDir") is not False
            or type(metadata.get("Size")) is not int or metadata["Size"] != size
            or not isinstance(metadata.get("Hashes"), dict) or metadata["Hashes"].get("md5") != checksum
            or not isinstance(metadata.get("ID"), str) or not metadata["ID"]
            or (expected_id is not None and metadata["ID"] != expected_id)):
        raise DeliveryError("Provider ID/size/MD5 read-back mismatch; preserve existing objects")
    return {"id": metadata["ID"], "size": size, "md5": checksum}


def upload(manifest_path, config, *, runner=_run):
    manifest_path = absolute(manifest_path)
    manifest_hash = sha256(manifest_path)
    value, database = verify(manifest_path)
    uploaded = []
    for local in (database, manifest_path):
        remote = config["remote_name"] + ":" + local.name
        checksum = md5(local)
        size = local.stat().st_size
        runner(config, ["copyto", str(local), remote, "--immutable", "--checksum"])
        metadata = json.loads(runner(config, ["lsjson", remote, "--stat", "--hash"]))
        if (not isinstance(metadata, dict) or metadata.get("IsDir") is not False
                or metadata.get("Size") != size or metadata.get("Hashes", {}).get("md5") != checksum
                or not isinstance(metadata.get("ID"), str) or not metadata["ID"]):
            raise DeliveryError("Provider ID/size/MD5 read-back mismatch; no new ACK")
        if md5(local) != checksum:
            raise DeliveryError("Local bundle changed during upload")
        uploaded.append({"name": local.name, "id": metadata["ID"], "size": size, "md5": checksum})
    # Full recheck after both uploads prevents a mixed local bundle being acknowledged.
    current, current_database = verify(manifest_path)
    if sha256(manifest_path) != manifest_hash or current != value or current_database != database:
        raise DeliveryError("Bundle changed during delivery; no new ACK")
    return {"contract": "chronos.drive_backup.ack.v1", "root_folder_id": config["root_folder_id"],
            "manifest_file": manifest_path.name, "manifest_sha256": manifest_hash,
            "database_sha256": value["database_sha256"], "captured_at": value["captured_at"],
            "source_path": value.get("source_path"), "source_host": value.get("source_host"),
            "acknowledged_at": datetime.now(timezone.utc).isoformat(), "provider_objects": uploaded,
            "cloud_verified": True, "full_restore_certified": False}


def _bundle_filename(name, suffix):
    if (not isinstance(name, str) or not re.fullmatch(r"chronos_[A-Za-z0-9_]+" + re.escape(suffix), name)):
        raise DeliveryError("A plain immutable bundle filename is required")
    return name


def recover(manifest_name, config, directory, *, runner=_run):
    """Read back a cloud bundle into a NEW directory and verify every table.

    This retrieves backup assets only. It never selects/overwrites an operating
    DB, changes host settings or claims that the whole server has been restored.
    """
    manifest_name = _bundle_filename(manifest_name, ".json")
    directory = absolute(directory)
    if directory.exists() or not directory.parent.is_dir():
        raise DeliveryError("Absent recovery directory in an existing parent required")
    directory.mkdir()
    provider_objects = []

    def retrieve(name):
        local = directory / name
        remote = config["remote_name"] + ":" + name
        runner(config, ["copyto", remote, str(local), "--immutable", "--checksum"])
        metadata = json.loads(runner(config, ["lsjson", remote, "--stat", "--hash"]))
        if (not isinstance(metadata, dict) or metadata.get("IsDir") is not False
                or not isinstance(metadata.get("ID"), str) or not metadata["ID"]
                or metadata.get("Size") != local.stat().st_size
                or metadata.get("Hashes", {}).get("md5") != md5(local)):
            raise DeliveryError("Downloaded object differs from provider read-back")
        provider_objects.append({"name": name, "id": metadata["ID"],
                                 "size": metadata["Size"], "md5": md5(local)})
        return local

    manifest = retrieve(manifest_name)
    value = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("contract") != "chronos.backup.v1":
        raise DeliveryError("Invalid downloaded manifest")
    retrieve(_bundle_filename(value.get("database_file"), ".db"))
    verified, database = verify(manifest)
    result = {"contract": "chronos.drive_backup.recovered.v1", "manifest": str(manifest),
              "database": str(database), "database_sha256": verified["database_sha256"],
              "manifest_sha256": sha256(manifest), "captured_at": verified["captured_at"],
              "root_folder_id": config["root_folder_id"], "provider_objects": provider_objects,
              "cloud_download_verified": True, "activated": False, "full_restore_certified": False}
    _new_json(directory / "recovery-proof.json", result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--manifest", type=Path)
    operation.add_argument("--recover", help="Immutable cloud manifest filename")
    parser.add_argument("--download-dir", type=Path)
    parser.add_argument("--ack", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    try:
        config = load(args.config)
        if args.recover:
            _bundle_filename(args.recover, ".json")
            if not args.download_dir:
                raise DeliveryError("Explicit NEW download directory required")
            result = (recover(args.recover, config, args.download_dir) if args.apply else
                      {"plan": "download bundle into NEW directory and verify SHA/schema/all rows",
                       "network_executed": False, "activated": False})
        elif args.apply:
            if not args.ack:
                raise DeliveryError("Explicit NEW acknowledgement path required")
            if absolute(args.ack).exists():
                raise DeliveryError("ACK already exists; never overwrite evidence")
            result = upload(args.manifest, config)
            _new_json(absolute(args.ack), result)
        else:
            value, _ = verify(args.manifest)
            result = {"plan": "immutable DB + manifest upload and provider read-back",
                      "root_folder_id": config["root_folder_id"], "database_sha256": value["database_sha256"],
                      "network_executed": False, "cloud_verified": False}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (DeliveryError, OSError, ValueError, KeyError, TypeError, RuntimeError, configparser.Error) as exc:
        # Malformed INI diagnostics may contain the offending token line.
        print(json.dumps({"ok": False, "error": "Drive operation failed; preserve local assets and previous ACK",
                          "diagnostic": exc.diagnostic if isinstance(exc, DeliveryError) else None}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
