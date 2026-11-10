"""Prepare a private, dedicated Drive login from a user-created desktop OAuth JSON.

Default is local inspection only. Explicit stages never create Cloud projects or
OAuth clients, request billing, expose tokens, alter shared credentials or upload DBs.
"""
from __future__ import annotations

import argparse
import configparser
import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import uuid

from server_backup import absolute, sha256, _new_json
from drive_backup import DeliveryError, _run, load as load_delivery
from broker_service_storage import BACKUP_ROOT

REMOTE = "chronos-backup"
BROKER_REMOTE = "chronos-broker-recovery"


def desktop_client(path):
    value = json.loads(absolute(path).read_text(encoding="utf-8-sig"))
    client = value.get("installed") if isinstance(value, dict) else None
    if (not isinstance(client, dict) or "web" in value
            or not isinstance(client.get("client_id"), str)
            or not re.fullmatch(r"[A-Za-z0-9._-]+\.apps\.googleusercontent\.com", client["client_id"])
            or not isinstance(client.get("client_secret"), str) or not client["client_secret"].strip()
            or client.get("auth_uri") != "https://accounts.google.com/o/oauth2/auth"
            or client.get("token_uri") != "https://oauth2.googleapis.com/token"):
        raise ValueError("User-created Google desktop OAuth JSON required")
    return client


def private_directory(directory):
    if os.name != "nt":
        raise ValueError("Windows private credential provisioning required")
    script = """$ErrorActionPreference='Stop';$a=Get-Acl -LiteralPath $env:CHRONOS_CREDENTIAL_DIRECTORY;
    $ids=@($a.Access | ForEach-Object {$_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value});
    if(-not $a.AreAccessRulesProtected -or @($ids | Where-Object {$_ -notin @('S-1-5-18','S-1-5-32-544','S-1-5-19')}).Count){exit 1}
    """
    # PowerShell 7 may pass a module path containing incompatible Security
    # modules to Windows PowerShell 5.1. Resolve this child-only ACL check from
    # the matching Windows built-ins without changing the caller or ACL policy.
    env = {**os.environ, "CHRONOS_CREDENTIAL_DIRECTORY": str(directory),
           "PSModulePath": os.path.join(os.environ["SystemRoot"], "System32/WindowsPowerShell/v1.0/Modules")}
    result = subprocess.run([os.path.join(os.environ["SystemRoot"], "System32/WindowsPowerShell/v1.0/powershell.exe"),
                             "-NoProfile", "-NonInteractive", "-Command", script], env=env,
                            capture_output=True, timeout=15, check=False,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise ValueError("Protected Admins/System/LocalService credential directory required")


def settings(executable, checksum, directory, *, purpose="database"):
    executable, directory = absolute(executable), absolute(directory)
    if (not executable.is_file() or not re.fullmatch(r"[0-9a-f]{64}", checksum)
            or sha256(executable) != checksum or not directory.is_dir()):
        raise ValueError("Pinned official helper and pre-provisioned private directory required")
    if any(name.startswith("RCLONE_") for name in os.environ):
        raise ValueError("Rclone environment overrides are not accepted")
    if purpose not in ("database", "broker-recovery"):
        raise ValueError("Reviewed Drive credential purpose required")
    if purpose == "broker-recovery" and directory != BACKUP_ROOT / "drive-credentials":
        raise ValueError("Dedicated broker credential directory required")
    if purpose == "database" and directory.is_relative_to(BACKUP_ROOT):
        raise ValueError("Broker recovery storage is reserved for its dedicated login")
    return {"schema_version": 1, "rclone_exe": str(executable), "rclone_sha256": checksum,
            "rclone_config": str(directory / "rclone.conf"),
            "remote_name": BROKER_REMOTE if purpose == "broker-recovery" else REMOTE, "root_folder_id": ""}


def _remote(config):
    remote = config.get("remote_name", REMOTE)
    if remote not in (REMOTE, BROKER_REMOTE):
        raise ValueError("Reviewed Drive credential purpose required")
    return remote


def prepare(client_file, config):
    client = desktop_client(client_file)
    directory = Path(config["rclone_config"]).parent
    private_directory(directory)
    if Path(config["rclone_config"]).exists():
        raise ValueError("Existing credential file is never overwritten")
    # Drive's client_secret is Sensitive, not an IsPassword/obscured option.
    # Preserve the native secret in the ACL-protected file, like the downloaded
    # desktop JSON; obscuring this field changes the actual OAuth credential.
    # It never enters a command line, environment variable or tool output.
    ini = configparser.ConfigParser(interpolation=None)
    ini[_remote(config)] = {"type": "drive", "scope": "drive.file", "client_id": client["client_id"],
                            "client_secret": client["client_secret"]}
    buffer = io.StringIO(); ini.write(buffer)
    with Path(config["rclone_config"]).open("x", encoding="utf-8") as stream:
        stream.write(buffer.getvalue()); stream.flush(); os.fsync(stream.fileno())
    _new_json(directory / "bootstrap.json", {"contract": "chronos.drive_credentials.v1",
              "client_json_sha256": sha256(client_file), "rclone_sha256": config["rclone_sha256"],
              "scope": "drive.file", "shared_client": False, "billing_requested": False,
              "client_secret_storage": "RCLONE_NATIVE_PROTECTED_FILE"})
    return {"prepared": True, "login_completed": False, "database_uploaded": False}


def start_login(config):
    directory = Path(config["rclone_config"]).parent
    private_directory(directory)
    ini = configparser.ConfigParser(interpolation=None); ini.read(config["rclone_config"], encoding="utf-8")
    name = _remote(config)
    remote = ini[name]
    if not remote.get("client_id") or remote.get("scope") != "drive.file" or remote.get("token"):
        raise ValueError("Prepared dedicated credential file without previous token required")
    # One explicit login attempt. Browser permission remains a human Google step.
    with (directory / "login.out.log").open("x", encoding="utf-8") as out, (directory / "login.err.log").open("x", encoding="utf-8") as err:
        process = subprocess.Popen([config["rclone_exe"], "--config", config["rclone_config"],
                                    "--auto-confirm", "config", "reconnect", name + ":"],
                                   stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    _new_json(directory / "login-process.json", {"pid": process.pid, "login_completed": False})
    return {"login_started": True, "pid": process.pid, "database_uploaded": False}


def finalize(config, *, runner=_run):
    directory = Path(config["rclone_config"]).parent
    private_directory(directory)
    delivery = directory / "drive-delivery.json"
    if delivery.exists():
        raise ValueError("Delivery configuration already exists; inspect instead of replacing")
    ini = configparser.ConfigParser(interpolation=None); ini.read(config["rclone_config"], encoding="utf-8")
    remote = _remote(config)
    token = json.loads(ini[remote].get("token", "{}"))
    if not token.get("refresh_token") or not ini[remote].get("client_id"):
        raise ValueError("Complete the dedicated Google permission screen first")
    intent = directory / "folder-intent.json"
    if not intent.exists():
        prefix = "chronos-broker-recovery-" if remote == BROKER_REMOTE else "chronos-server-backups-"
        name = prefix + re.sub(r"[^a-z0-9-]", "-", socket.gethostname().lower()) + "-" + uuid.uuid4().hex
        _new_json(intent, {"folder_name": name})
    name = json.loads(intent.read_text(encoding="utf-8"))["folder_name"]
    identity = directory / "folder-provider-id.json"
    if identity.exists():
        saved = json.loads(identity.read_text(encoding="utf-8"))
        if saved['folder_name'] != name:
            raise ValueError("Folder intent changed")
        folder_id = saved['root_folder_id']
        if ini[remote].get('root_folder_id', '') not in ('', folder_id):
            raise ValueError("Private root changed; no automatic replacement")
    else:
        if ini[remote].get('root_folder_id', ''):
            raise ValueError("Unreviewed existing private root")
        def candidates_for_name():
            folders = json.loads(runner(config, ["lsjson", remote + ":", "--dirs-only", "--max-depth", "1"]))
            matches = [row for row in folders if row.get("Name") == name]
            return matches if remote == BROKER_REMOTE else [
                row for row in matches if row.get("IsDir") is True and row.get("ID")]

        candidates = candidates_for_name() if remote == BROKER_REMOTE else []
        if not candidates:
            runner(config, ["mkdir", remote + ":" + name])
            candidates = candidates_for_name()
        if len(candidates) != 1 or candidates[0].get("IsDir") is not True or not candidates[0].get("ID"):
            raise ValueError("Unique app-created Drive folder ID required")
        folder_id = candidates[0]["ID"]
        _new_json(identity, {"folder_name": name, "root_folder_id": folder_id})
    # Avoid another browser login when merely pinning the folder.
    runner(config, ["config", "update", remote, "root_folder_id", folder_id,
                    "config_refresh_token", "false", "--no-output"])
    result = {**config, "root_folder_id": folder_id}
    _new_json(delivery, result)
    if remote == BROKER_REMOTE:
        from broker_review_store import _secure_new
        _secure_new(delivery, directory=False)
    load_delivery(delivery)
    return {"delivery_config": str(delivery), "dedicated_client": True,
            "scope": "drive.file", "database_uploaded": False, "root_folder_id": folder_id}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client-json", type=Path)
    parser.add_argument("--rclone", type=Path, required=True)
    parser.add_argument("--rclone-sha256", required=True)
    parser.add_argument("--credential-dir", type=Path, required=True)
    parser.add_argument("--purpose", choices=("database", "broker-recovery"), default="database")
    parser.add_argument("--stage", choices=("prepare", "login", "finalize"), default="prepare")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    try:
        config = settings(args.rclone, args.rclone_sha256, args.credential_dir, purpose=args.purpose)
        if args.stage == "prepare" and not args.client_json:
            raise ValueError("Explicit user-created desktop client JSON required")
        if args.stage == "prepare": desktop_client(args.client_json)
        if not args.apply:
            result = {"plan": args.stage, "scope": "drive.file", "network_executed": False,
                      "credentials_written": False, "database_uploaded": False}
        elif args.stage == "prepare": result = prepare(args.client_json, config)
        elif args.stage == "login": result = start_login(config)
        else: result = finalize(config)
        print(json.dumps(result, ensure_ascii=False)); return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, configparser.Error, subprocess.SubprocessError):
        print(json.dumps({"ok": False, "error": "Dedicated credential setup failed; keep private files and inspect stage"})); return 1


if __name__ == "__main__":
    raise SystemExit(main())
