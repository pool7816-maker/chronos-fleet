"""Reviewable SSD transfer preparation. Default is plan; never activates a writer.

Quiesce processes/tasks first. Prepare requires installed FROZEN authority, then
creates a consistent backup and NEW target. Original DB/data/config stay intact.
Activation/config/MCP/retirement/migration are separate explicit operator steps.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import socket
import sqlite3
from datetime import datetime, timezone
import tomllib

import host_config
from server_backup import absolute, create_backup, readonly, restore, sha256, verify, _copy_new, _new_json

ROOT = Path(__file__).resolve().parent


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode()).hexdigest()


def file_hash(path):
    return sha256(path) if Path(path).is_file() else None


def research_manifest(directory):
    directory = absolute(directory)
    if not directory.is_dir():
        raise ValueError("Existing research directory required")
    result = {}
    for path in sorted(directory.rglob("*")):
        if path.is_symlink() or path.is_junction() or not path.resolve().is_relative_to(directory):
            raise ValueError("Linked research asset is not transferred automatically")
        if path.is_file():
            result[path.relative_to(directory).as_posix()] = {"kind": "file", "size": path.stat().st_size,
                                                             "sha256": sha256(path)}
        elif path.is_dir():
            result[path.relative_to(directory).as_posix()] = {"kind": "directory"}
    return result


def make_plan(source, target, *, root=ROOT, research_source, research_target, advisor_root,
              research_mode="COPY_TO_TARGET"):
    if research_mode not in {"COPY_TO_TARGET", "KEEP_SOURCE"}:
        raise ValueError("Unknown research transfer mode")
    root, source, target = absolute(root), absolute(source), absolute(target)
    if not source.is_file() or target.exists() or source == target:
        raise ValueError("Existing source and absent NEW operating target required")
    if source.name != "chronos.db" or target.name != "chronos.db":
        raise ValueError("Operating DB filename must be chronos.db")
    for suffix in ("-wal", "-shm", "-journal", ".retired.json"):
        if Path(str(target) + suffix).exists():
            raise ValueError("Target SQLite sidecar/retirement marker exists")
    if target.is_relative_to(root) or target.parent in source.parents:
        raise ValueError("Operating storage must be separate from checkout and source")
    settings = host_config.load(root)
    if settings and Path(settings["db_path"]).resolve() != source:
        raise ValueError("Source differs from installed authority")
    advisor = absolute(advisor_root)
    mcp = advisor / ".codex/config.toml"
    content = tomllib.loads(mcp.read_text(encoding="utf-8"))
    service = content["mcp_servers"]["chronos"]
    if Path(service["cwd"]).resolve() != root:
        raise ValueError("Advisor belongs to a different engine checkout")
    old_env = service.get("env", {})
    if old_env.get("CHRONOS_DB_PATH") and Path(old_env["CHRONOS_DB_PATH"]).resolve() != source:
        raise ValueError("Advisor has a different explicit DB")
    source_research, dest_research = absolute(research_source), absolute(research_target)
    if old_env.get("CHRONOS_RESEARCH_ROOT") and Path(old_env["CHRONOS_RESEARCH_ROOT"]).resolve() != source_research:
        raise ValueError("Advisor research path differs")
    if dest_research.exists() or dest_research.is_relative_to(source_research) or source_research.is_relative_to(dest_research):
        raise ValueError("Absent distinct research target required")
    with readonly(source) as con:
        from schema_migrations import inspect_schema
        schema = inspect_schema(con)
        if not schema.compatible or schema.current_version not in (11, 12):
            raise ValueError("Compatible version 11/12 source required")
        migrations = con.execute("SELECT version,name,checksum FROM schema_migrations ORDER BY version").fetchall()
    secret = source.parent / "secrets.json"
    if not secret.is_file():
        raise ValueError("Original secret bundle is missing; values are never printed")
    config_path = root / "chronos.local.json"
    server_path = root / "chronos.server.local.json"
    if server_path.is_file():
        server = json.loads(server_path.read_text(encoding="utf-8"))
        if Path(server["db_path"]).resolve() != source or server["writes_enabled"] is not False:
            raise ValueError("Reviewed pilot must be read-only on original DB")
    files = research_manifest(source_research)
    frozen = host_config.validate({"schema_version": 3, "database_role": "PRODUCTION",
        "host_role": "PRIMARY", "writer_host": socket.gethostname(), "write_policy": "FROZEN",
        "db_path": str(source), "research_root": str(source_research), "advisor_root": str(advisor)})
    destination = {**frozen, "db_path": str(target),
                   "research_root": str(source_research if research_mode == "KEEP_SOURCE" else dest_research)}
    payload = {"contract": "chronos.ssd_transfer.plan.v1", "root": str(root), "writer_host": socket.gethostname(),
        "source_db": str(source), "target_db": str(target), "advisor_root": str(advisor),
        "research_source": str(source_research), "research_target": str(dest_research),
        "research_files": files, "research_bytes": sum(item.get("size", 0) for item in files.values()),
        "secret_bundle_sha256": sha256(secret), "host_config_before_sha256": file_hash(config_path),
        "server_config_before_sha256": file_hash(server_path), "advisor_config_before_sha256": sha256(mcp),
        "source_version": schema.current_version, "source_migrations": migrations,
        "frozen_source_settings": frozen, "frozen_target_settings": destination,
        "automatic_migration": False, "financial_writes_enabled": False, "activated": False}
    if research_mode == "KEEP_SOURCE":
        # Version 1 plans keep their original meaning and hash. The new mode
        # archives a reviewed copy while continuing to read the live source.
        payload.update(contract="chronos.ssd_transfer.plan.v2", research_mode=research_mode)
    return {**payload, "plan_sha256": digest(payload)}


def validate_plan(plan, expected_hash):
    payload = {key: value for key, value in plan.items() if key != "plan_sha256"}
    if plan.get("contract") not in {"chronos.ssd_transfer.plan.v1", "chronos.ssd_transfer.plan.v2"} or digest(payload) != expected_hash or plan.get("plan_sha256") != expected_hash:
        raise ValueError("Approved plan hash differs")
    if plan["contract"] == "chronos.ssd_transfer.plan.v2":
        if (plan.get("research_mode") != "KEEP_SOURCE"
                or plan["frozen_target_settings"]["research_root"] != plan["research_source"]):
            raise ValueError("Live research source must remain unchanged")
    elif "research_mode" in plan:
        raise ValueError("Version 1 research meaning cannot be changed")
    if plan["writer_host"].casefold() != socket.gethostname().casefold():
        raise ValueError("Transfer host differs; make a new host-specific plan")
    if plan["automatic_migration"] is not False or plan["financial_writes_enabled"] is not False or plan["activated"] is not False:
        raise ValueError("Preparation cannot activate or migrate")


def prepare(plan, expected_hash, *, backup_directory):
    validate_plan(plan, expected_hash)
    root = absolute(plan["root"])
    source, target = absolute(plan["source_db"]), absolute(plan["target_db"])
    settings = host_config.load(root)
    if settings != plan["frozen_source_settings"]:
        raise ValueError("Quiesced source PRIMARY/FROZEN authority required")
    if file_hash(root / "chronos.server.local.json") != plan["server_config_before_sha256"]:
        raise ValueError("Pilot settings changed after review")
    mcp = absolute(plan["advisor_root"]) / ".codex/config.toml"
    if sha256(mcp) != plan["advisor_config_before_sha256"]:
        raise ValueError("Advisor settings changed after review")
    if source == target or target.exists() or target.is_relative_to(root):
        raise ValueError("New distinct target required")
    secret = source.parent / "secrets.json"
    if sha256(secret) != plan["secret_bundle_sha256"]:
        raise ValueError("Secret bundle changed; repeat the review without printing values")
    from schema_migrations import inspect_schema
    with readonly(source) as con:
        schema = inspect_schema(con)
        actual = con.execute("SELECT version,name,checksum FROM schema_migrations ORDER BY version").fetchall()
        if not schema.compatible or [list(row) for row in actual] != [list(row) for row in plan["source_migrations"]]:
            raise ValueError("Migration registry changed after review")
        lease = con.execute("SELECT expires_at FROM collect_lease WHERE lease_name='collect_all'").fetchone()
        if lease:
            expiry = datetime.fromisoformat(lease[0])
            if expiry.tzinfo is None or expiry.astimezone(timezone.utc) > datetime.now(timezone.utc):
                raise ValueError("Active/ambiguous collection lease; wait for owner completion, never delete it")
    research = absolute(plan["research_source"])
    dest_research = absolute(plan["research_target"])
    if research_manifest(research) != plan["research_files"] or dest_research.exists():
        raise ValueError("Research inventory changed or target exists")
    if not target.parent.is_dir() or (target.parent / "secrets.json").exists():
        raise ValueError("Pre-provisioned private NEW DB directory required")
    # Permissions/quiescence are provisioned and verified by the Windows operator.
    # Preparation itself does not stop processes or change configs/DB authority.
    manifest = create_backup(source, backup_directory)
    restored = restore(manifest, target)
    _copy_new(secret, target.parent / "secrets.json")
    dest_research.mkdir(parents=True, exist_ok=False)
    research_hashes = {}
    for relative in plan["research_files"]:
        origin = research / relative
        destination = dest_research / relative
        if plan["research_files"][relative]["kind"] == "directory":
            destination.mkdir(parents=True, exist_ok=True)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        before = sha256(origin)
        if before != plan["research_files"][relative]["sha256"]:
            raise ValueError("Research asset changed after review; keep FROZEN")
        _copy_new(origin, destination)
        if sha256(destination) != before or sha256(origin) != before:
            raise ValueError("Research asset changed during transfer; keep FROZEN and investigate")
        research_hashes[relative] = before
    if (research_manifest(research) != plan["research_files"]
            or research_manifest(dest_research) != plan["research_files"]
            or any(sha256(research / name) != checksum or sha256(dest_research / name) != checksum
                   for name, checksum in research_hashes.items())):
        raise ValueError("Research inventory changed during transfer")
    if sha256(target.parent / "secrets.json") != plan["secret_bundle_sha256"] or sha256(secret) != plan["secret_bundle_sha256"]:
        raise ValueError("Secret copy changed; keep FROZEN")
    result = {"contract": "chronos.ssd_transfer.prepared.v1", "plan_sha256": expected_hash,
              "backup_manifest": str(manifest), "restore": restored, "research_sha256": research_hashes,
              "source_modified": False, "activated": False, "migration_applied": False,
              "next": "review host/pilot/Advisor config and explicit retirement/migration before activation"}
    if plan["contract"] == "chronos.ssd_transfer.plan.v2":
        result.update(contract="chronos.ssd_transfer.prepared.v2", research_mode="KEEP_SOURCE",
                      live_research_root=plan["research_source"], research_copy_role="RECOVERY_ARCHIVE")
    _new_json(target.parent / "transfer-prepared.json", result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-db", type=Path)
    parser.add_argument("--research-source", type=Path)
    parser.add_argument("--research-target", type=Path)
    parser.add_argument("--research-mode", choices=("COPY_TO_TARGET", "KEEP_SOURCE"),
                        default="COPY_TO_TARGET", help="KEEP_SOURCE retains the live research folder; target is archive only")
    parser.add_argument("--advisor-root", type=Path)
    parser.add_argument("--plan-file", type=Path)
    parser.add_argument("--approved-plan-sha256")
    parser.add_argument("--backup-dir", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.apply:
            if not args.plan_file or not args.approved_plan_sha256 or not args.backup_dir:
                raise ValueError("Apply requires saved plan, explicit approved hash and backup directory")
            result = prepare(json.loads(args.plan_file.read_text(encoding="utf-8")), args.approved_plan_sha256,
                             backup_directory=args.backup_dir)
        else:
            if not all((args.target_db, args.research_source, args.research_target, args.advisor_root)):
                raise ValueError("Explicit target DB/research/Advisor paths required")
            from database import require_database_path
            result = make_plan(require_database_path(), args.target_db,
                research_source=args.research_source, research_target=args.research_target,
                advisor_root=args.advisor_root, research_mode=args.research_mode)
            if args.plan_file:
                _new_json(absolute(args.plan_file), result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, RuntimeError, ValueError, KeyError, sqlite3.Error) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
