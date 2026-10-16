"""Explicit consistent backup/verification/restore. Import and default CLI are read-only.

New immutable bundles only; no rotation, old backup deletion, operating DB replacement,
schema changes, cloud upload or financial writes. A Drive mirror is not a cloud ACK.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import time
import uuid

CONTRACT = "chronos.backup.v1"


class BackupError(RuntimeError):
    pass


def utc_now():
    return datetime.now(timezone.utc)


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def absolute(path):
    path = Path(path)
    if not path.is_absolute():
        raise BackupError("Absolute path required")
    return path.resolve()


@contextmanager
def readonly(path):
    path = absolute(path)
    if not path.is_file():
        raise BackupError("Existing database required; no fallback or creation")
    con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        # Pin the snapshot BEFORE timestamps/backup/inventory; WAL writes stay separate.
        con.execute("SELECT count(*) FROM sqlite_master").fetchone()
        yield con
    finally:
        con.close()


def _quoted(name):
    return '"' + name.replace('"', '""') + '"'


def _cell(value):
    if value is None:
        return ["null"]
    if isinstance(value, bytes):
        return ["blob", value.hex()]
    if isinstance(value, float):
        return ["real", value.hex()]
    if isinstance(value, int):
        return ["integer", str(value)]
    return ["text", value]


def inventory(con):
    """All table contents including duplicates, sequence and migration checksum rows.

    Typed row hashes are sorted as bytes, independent of SQL collation/row order.
    No financial values are emitted. Schema SQL is included separately.
    """
    result = con.execute("PRAGMA integrity_check").fetchall()
    if result != [("ok",)]:
        raise BackupError("Database integrity check failed")
    if con.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise BackupError("Database foreign key check failed")
    schema = con.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
    schema_hash = hashlib.sha256(json.dumps(schema, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    tables = {}
    for kind, name, _, _ in schema:
        if kind != "table":
            continue
        row_hashes = []
        for row in con.execute("SELECT * FROM " + _quoted(name)):
            encoded = json.dumps([_cell(value) for value in row], ensure_ascii=False,
                                 separators=(",", ":")).encode()
            row_hashes.append(hashlib.sha256(encoded).digest())
        tables[name] = {"rows": len(row_hashes),
                        "sha256": hashlib.sha256(b"".join(sorted(row_hashes))).hexdigest()}
    return {"schema_sha256": schema_hash, "tables": tables,
            "user_version": con.execute("PRAGMA user_version").fetchone()[0],
            "application_id": con.execute("PRAGMA application_id").fetchone()[0]}


def _new_json(path, value):
    # Exclusive creation, flush before another process is allowed to accept a bundle.
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())


def create_backup(source, directory, *, deadline_seconds=120, reuse_manifest=None):
    source, directory = absolute(source), absolute(directory)
    if directory == source.parent or directory in source.parents:
        raise BackupError("Use a separate backup directory")
    if not source.is_file():
        raise BackupError("Existing source required")
    directory.mkdir(parents=True, exist_ok=True)
    name = "chronos_" + utc_now().strftime("%Y%m%dT%H%M%S%fZ_") + uuid.uuid4().hex
    dest = directory / (name + ".db")
    manifest_path = directory / (name + ".json")
    start = time.monotonic()
    prior = prior_database = None
    if reuse_manifest is not None:
        if absolute(reuse_manifest).parent != directory:
            raise BackupError("Reused bundle must belong to the same backup directory")
        prior, prior_database = verify(reuse_manifest)
    with readonly(source) as con:
        captured_at = utc_now().isoformat()
        before = inventory(con)
        reused = False
        if prior is not None:
            if prior["inventory"] == before:
                dest, reused = prior_database, True
        if not reused:
            with dest.open("xb"):
                pass  # reserve once; sqlite cannot silently recreate a removed destination
            dst = sqlite3.connect(dest.as_uri() + "?mode=rw", uri=True)
            try:
                def progress(_status, _remaining, _total):
                    if time.monotonic() - start > deadline_seconds:
                        raise BackupError("Backup deadline exceeded; incomplete bundle is not accepted")
                con.backup(dst, pages=256, progress=progress, sleep=0.05)
            finally:
                dst.close()
    with readonly(dest) as con:
        after = inventory(con)
    if before != after:
        raise BackupError("Backup content differs from pinned source snapshot")
    if reused:
        if sha256(dest) != prior["database_sha256"]:
            raise BackupError("Reused immutable database changed")
    else:
        with dest.open("r+b") as stream:
            os.fsync(stream.fileno())
    manifest = {"contract": CONTRACT, "database_file": dest.name,
                "source_path": str(source), "source_host": socket.gethostname(),
                "database_sha256": sha256(dest), "captured_at": captured_at,
                "verified_at": utc_now().isoformat(), "inventory": after,
                "elapsed_seconds": round(time.monotonic() - start, 3),
                "reused_database": reused,
                "cloud_verified": False}
    _new_json(manifest_path, manifest)
    return manifest_path


def verify(manifest_path):
    manifest_path = absolute(manifest_path)
    try:
        value = json.loads(manifest_path.read_text(encoding="utf-8"))
        filename = value["database_file"]
        if (value.get("contract") != CONTRACT or not isinstance(filename, str)
                or Path(filename).name != filename or not filename.endswith(".db")
                or "/" in filename or "\\" in filename or ":" in filename):
            raise BackupError("Invalid manifest")
        captured = datetime.fromisoformat(value["captured_at"])
        if captured.tzinfo is None or captured > utc_now():
            raise BackupError("Invalid capture timestamp")
        database = (manifest_path.parent / filename).resolve()
        if database.parent != manifest_path.parent or sha256(database) != value["database_sha256"]:
            raise BackupError("Backup SHA mismatch")
        with readonly(database) as con:
            if inventory(con) != value["inventory"]:
                raise BackupError("Backup inventory mismatch")
        # A verified immutable copy must not change while it is inspected.
        if sha256(database) != value["database_sha256"]:
            raise BackupError("Backup changed during verification")
        return value, database
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        raise BackupError("Invalid or unreadable backup bundle") from exc


def _copy_new(source, destination):
    with Path(source).open("rb") as src, Path(destination).open("xb") as dst:
        shutil.copyfileobj(src, dst)
        dst.flush()
        os.fsync(dst.fileno())


def deliver(manifest_path, mirror_directory):
    """Immutable delivery; verify locally mounted target. Does NOT certify cloud sync."""
    manifest_path, directory = absolute(manifest_path), absolute(mirror_directory)
    if directory == manifest_path.parent or not directory.is_dir():
        raise BackupError("Existing distinct mirror directory required")
    value, source = verify(manifest_path)
    target = directory / source.name
    mirror_manifest = directory / manifest_path.name
    # If interrupted, preserve incomplete files and require a new bundle, never overwrite.
    _copy_new(source, target)
    if sha256(target) != value["database_sha256"]:
        raise BackupError("Mirror copy mismatch")
    _new_json(mirror_manifest, value)
    verify(mirror_manifest)
    return {"manifest": str(mirror_manifest), "mounted_copy_verified": True, "cloud_verified": False}


def restore(manifest_path, destination):
    """Restore only to a NEW filename; no operating DB replacement, activation or migration."""
    value, source = verify(manifest_path)
    destination = absolute(destination)
    if not destination.parent.is_dir():
        raise BackupError("Existing restore directory required")
    if any(Path(str(destination) + suffix).exists() for suffix in ("", "-wal", "-shm", "-journal")):
        raise BackupError("Restore destination or SQLite sidecar already exists")
    started = time.monotonic()
    _copy_new(source, destination)
    with readonly(destination) as con:
        if inventory(con) != value["inventory"]:
            raise BackupError("Restored content mismatch")
    if sha256(destination) != value["database_sha256"]:
        raise BackupError("Restored SHA mismatch")
    return {"restored_to": str(destination), "database_sha256": value["database_sha256"],
            "verified": True, "elapsed_seconds": round(time.monotonic() - started, 3),
            "activated": False}


def status(directory, *, max_age_seconds=300):
    directory = absolute(directory)
    candidates = sorted(directory.glob("chronos_*.json"), reverse=True)
    invalid = []
    for path in candidates:
        try:
            value, _ = verify(path)
        except BackupError:
            invalid.append(path.name)
            continue
        age = (utc_now() - datetime.fromisoformat(value["captured_at"])).total_seconds()
        return {"available": True, "manifest": str(path), "snapshot_age_seconds": round(age, 3),
                "within_local_age_target": age <= max_age_seconds, "cloud_verified": False,
                "invalid_newer_bundles": invalid, "rpo_certified": False}
    return {"available": False, "invalid_newer_bundles": invalid, "rpo_certified": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup-dir", type=Path, required=True)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--backup", action="store_true")
    action.add_argument("--verify", type=Path)
    action.add_argument("--restore", type=Path, help="Backup manifest")
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--mirror-dir", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.destination and not args.restore:
            raise BackupError("Destination is only valid for restore")
        if args.mirror_dir and not args.backup:
            raise BackupError("Mirror directory is only valid for explicit backup")
        if args.apply and not (args.backup or args.restore):
            raise BackupError("Apply requires an explicit backup or restore action")
        if args.backup:
            # Use current resolved engine path, never an arbitrary environmental fallback.
            from database import require_database_path
            source = require_database_path()
            if not args.apply:
                result = {"plan": "consistent backup", "source": source,
                          "backup_dir": str(absolute(args.backup_dir)), "writes": False,
                          "mirror_dir": str(args.mirror_dir) if args.mirror_dir else None}
            else:
                manifest = create_backup(source, args.backup_dir)
                result = {"manifest": str(manifest), "source_modified": False}
                if args.mirror_dir:
                    result["delivery"] = deliver(manifest, args.mirror_dir)
        elif args.restore:
            if not args.destination:
                raise BackupError("Explicit NEW restore destination required")
            value, _ = verify(args.restore)
            result = (restore(args.restore, args.destination) if args.apply else
                      {"plan": "restore new file", "destination": str(absolute(args.destination)),
                       "database_sha256": value["database_sha256"], "writes": False})
        elif args.verify:
            value, _ = verify(args.verify)
            result = {"verified": True, "database_sha256": value["database_sha256"],
                      "cloud_verified": False}
        else:
            if args.apply or args.destination or args.mirror_dir:
                raise BackupError("Mutation requires an explicit backup or restore action")
            result = status(args.backup_dir)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (BackupError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
