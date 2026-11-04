"""Explicit long audit of a pinned offline copy; normal runtime budgets are unchanged.

Every event is replayed in the original frozen runner. No persisted cursor,
prefix shortcut, live database, writer, collection or activation is accepted.
"""
from datetime import datetime, timezone
import hashlib
import ntpath
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import time

import annex_generation_runtime as frozen
from research_observations import ResearchError, digest, encode, instant, keys, read_json

CONTRACT = "chronos.offline_generation_audit_plan.v1"
RESULT = "chronos.offline_generation_audit_job.v1"
ROOT = Path(__file__).resolve().parent
MAX_DATABASE_BYTES = 2_000_000_000
MAX_JOB_SECONDS = 600
MAX_PLAN_BYTES = 131072
EXPIRES_SECONDS = 3600
_SHA = re.compile(r"[0-9a-f]{64}")
_SAFE_CODE = re.compile(r"[A-Z][A-Z0-9_]{1,99}")


def _require(condition, code):
    if not condition:
        raise ResearchError(code)


def _sha(value):
    _require(isinstance(value, str) and bool(_SHA.fullmatch(value)), "OFFLINE_AUDIT_SHA_REQUIRED")
    return value


def _unlinked(path):
    _require(path.is_absolute() and not path.drive.startswith("\\\\"), "OFFLINE_AUDIT_LOCAL_ABSOLUTE_PATH_REQUIRED")
    # Inspect ancestors first: do not probe a descendant through an unreviewed
    # junction (including one that points to a network share).
    _require(not any(p.is_symlink() or p.is_junction() for p in reversed((path, *path.parents))),
             "OFFLINE_AUDIT_ABSOLUTE_UNLINKED_PATH_REQUIRED")
    return path.resolve()


def _local_output_roots():
    if sys.platform == "win32":
        return (Path(r"D:\chronos-data\record-rehearsals"), Path.home() / "AppData/Local/Temp")
    return (Path(tempfile.gettempdir()),)


def _private_output(path):
    path = Path(path)
    roots = _local_output_roots()
    # Reject cloud/UNC drives before any filesystem probe. A complete snapshot
    # must never be copied to Drive merely because a caller chose that path.
    _require(path.is_absolute() and any(path.drive.casefold() == root.drive.casefold() for root in roots),
             "OFFLINE_AUDIT_PRIVATE_LOCAL_OUTPUT_REQUIRED")
    path = _unlinked(path)
    _require(any(path.is_relative_to(root.resolve()) for root in roots), "OFFLINE_AUDIT_PRIVATE_LOCAL_OUTPUT_REQUIRED")
    _require(path.parent.is_dir() and not path.exists()
             and not any((p / ".git").exists() for p in path.parents), "OFFLINE_AUDIT_NEW_PRIVATE_OUTPUT_REQUIRED")
    return path


def write_new_private(path, value):
    path = _private_output(path)
    with path.open("xb") as stream:
        stream.write(encode(value) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())


def _repository_roots():
    roots = {ROOT, Path(r"D:\chronos-fleet")}
    result = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, timeout=5, check=False,
                            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    if result.returncode == 0:
        common = Path(os.fsdecode(result.stdout).strip())
        if common.name == ".git":
            roots.add(common.parent)
    return roots


def _reject_live_source(path):
    # Retired authority is forbidden even when no installed settings are present.
    forbidden = [r"G:\내 드라이브\chronos-fleet-db\chronos.db", r"D:\chronos-data\db\chronos.db"]
    for root in _repository_roots():
        forbidden.append(str(root / "chronos.db"))
        for name in ("chronos.local.json", "chronos.server.local.json"):
            config = root / name
            if config.is_file():
                with config.open("rb") as stream:
                    value = read_json(stream.read(MAX_PLAN_BYTES + 1))
                if isinstance(value, dict) and isinstance(value.get("db_path"), str):
                    forbidden.append(value["db_path"])
    identity = ntpath.normcase(ntpath.normpath(str(path)))
    _require(all(identity != ntpath.normcase(ntpath.normpath(value)) for value in forbidden),
             "OFFLINE_AUDIT_LIVE_OR_RETIRED_DATABASE_FORBIDDEN")


def _metadata(path):
    value = path.stat()
    return {"bytes": value.st_size, "mtime_ns": value.st_mtime_ns,
            "device": value.st_dev, "inode": value.st_ino, "hard_links": value.st_nlink}


def _sidecars(path):
    _require(not any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")),
             "OFFLINE_AUDIT_SIDECAR_PRESENT")


def _file_hash(path, deadline=None):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        while data := stream.read(1_048_576):
            _require(deadline is None or time.monotonic() < deadline, "OFFLINE_AUDIT_TIME_BUDGET")
            result.update(data)
    return result.hexdigest()


def _snapshot(path, expected_sha, deadline=None):
    source = _unlinked(Path(path))
    _reject_live_source(source)
    _sidecars(source)
    _require(source.is_file(), "OFFLINE_AUDIT_SOURCE_FILE_REQUIRED")
    before = _metadata(source)
    _require(before["hard_links"] == 1, "OFFLINE_AUDIT_HARDLINKED_SOURCE")
    _require(16 <= before["bytes"] <= MAX_DATABASE_BYTES, "OFFLINE_AUDIT_SOURCE_SIZE")
    with source.open("rb") as stream:
        _require(stream.read(16) == b"SQLite format 3\x00", "OFFLINE_AUDIT_SQLITE_HEADER")
    _require(_file_hash(source, deadline) == _sha(expected_sha) and _metadata(source) == before,
             "OFFLINE_AUDIT_SOURCE_CHANGED")
    _sidecars(source)
    return source, before


def _pin(pin):
    keys(pin, ("sequence", "sha256"))
    _require(type(pin["sequence"]) is int and 1 <= pin["sequence"] <= 100000, "OFFLINE_AUDIT_EXTERNAL_PIN")
    _sha(pin["sha256"])


def _tool_identity():
    return digest({name: hashlib.sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                   for name in ("generation_snapshot_audit.py", "inspect_generation_snapshot.py", "requirements.txt")})


def make_plan(snapshot, snapshot_sha256, bundle, manifest_sha256, pin, *, seconds=60, created_at=None):
    _require(type(seconds) in (int, float) and 1 <= seconds <= MAX_JOB_SECONDS, "OFFLINE_AUDIT_JOB_BUDGET")
    _pin(pin)
    source, metadata = _snapshot(snapshot, snapshot_sha256)
    capsule = _unlinked(Path(bundle))
    verified = frozen.verify_bundle(capsule, _sha(manifest_sha256))
    at = created_at or datetime.now(timezone.utc).isoformat(timespec="microseconds")
    instant(at)
    payload = {"contract": CONTRACT, "created_at": at, "expires_seconds": EXPIRES_SECONDS,
               "tool_sha256": _tool_identity(),
               "source": str(source), "source_sha256": snapshot_sha256, "source_metadata": metadata,
               "bundle": str(capsule), "manifest_sha256": manifest_sha256,
               "generation_sha256": verified["payload"]["generation"]["sha256"],
               "external_history_pin": dict(pin), "job_seconds": seconds,
               "profile": "OFFLINE_PINNED_COPY_FULL_REPLAY", "production_budgets_changed": False,
               "production_connected": False, "execution_authority": False}
    return {"payload": payload, "sha256": digest(payload)}


def _validate_plan(plan, expected_sha, now):
    keys(plan, ("payload", "sha256"))
    _require(plan["sha256"] == _sha(expected_sha) == digest(plan["payload"]), "OFFLINE_AUDIT_PLAN_CHANGED")
    payload = plan["payload"]
    keys(payload, ("contract", "created_at", "expires_seconds", "tool_sha256", "source", "source_sha256", "source_metadata",
                   "bundle", "manifest_sha256", "generation_sha256", "external_history_pin", "job_seconds",
                   "profile", "production_budgets_changed", "production_connected", "execution_authority"))
    age = (instant(now) - instant(payload["created_at"])).total_seconds()
    _require(0 <= age <= EXPIRES_SECONDS and payload["expires_seconds"] == EXPIRES_SECONDS,
             "OFFLINE_AUDIT_PLAN_EXPIRED_OR_FUTURE")
    _require(payload["contract"] == CONTRACT and payload["profile"] == "OFFLINE_PINNED_COPY_FULL_REPLAY"
             and all(payload[key] is False for key in ("production_budgets_changed", "production_connected", "execution_authority")),
             "OFFLINE_AUDIT_SCOPE_CHANGED")
    _require(payload["tool_sha256"] == _tool_identity(), "OFFLINE_AUDIT_TOOL_CHANGED")
    _require(type(payload["job_seconds"]) in (int, float) and 1 <= payload["job_seconds"] <= MAX_JOB_SECONDS,
             "OFFLINE_AUDIT_JOB_BUDGET")
    _sha(payload["source_sha256"]); _sha(payload["manifest_sha256"]); _sha(payload["generation_sha256"])
    _pin(payload["external_history_pin"])
    return payload


def run_plan(plan, expected_plan_sha256, job_directory, *, now=None):
    """New local copy and diagnostic files only; the selected source remains intact."""
    at = now or datetime.now(timezone.utc).isoformat(timespec="microseconds")
    payload = _validate_plan(plan, expected_plan_sha256, at)
    started = time.monotonic()
    deadline = started + payload["job_seconds"]
    source, metadata = _snapshot(payload["source"], payload["source_sha256"], deadline)
    _require(metadata == payload["source_metadata"], "OFFLINE_AUDIT_SOURCE_CHANGED")
    capsule = _unlinked(Path(payload["bundle"]))
    manifest = frozen.verify_bundle(capsule, payload["manifest_sha256"])
    _require(manifest["payload"]["generation"]["sha256"] == payload["generation_sha256"], "OFFLINE_AUDIT_GENERATION_CHANGED")
    output = _private_output(job_directory)
    _require(shutil.disk_usage(output.parent).free >= metadata["bytes"] + 16_000_000, "OFFLINE_AUDIT_FREE_SPACE")
    output.mkdir(mode=0o700)
    write_new_private(output / "plan.json", plan)
    result = {"contract": RESULT, "started_at": at, "plan_sha256": expected_plan_sha256,
              "source_sha256": payload["source_sha256"], "manifest_sha256": payload["manifest_sha256"],
              "generation_sha256": payload["generation_sha256"], "external_history_pin": payload["external_history_pin"],
              "profile": payload["profile"], "job_seconds": payload["job_seconds"],
              "source_sql_writes": False, "child_db_writes": False, "local_snapshot_copy_created": False,
              "production_connected": False, "production_capacity_certified": False,
              "production_budgets_changed": False, "execution_authority": False,
              "actual_observations_or_oos_certified": False, "source_authenticity_certified": False}
    result["timings"] = {"preflight_seconds": time.monotonic() - started}
    try:
        copy_started = time.monotonic()
        copy = output / "snapshot.sqlite"
        copied = hashlib.sha256()
        with source.open("rb") as reader, copy.open("xb") as writer:
            while block := reader.read(1_048_576):
                _require(time.monotonic() < deadline, "OFFLINE_AUDIT_TIME_BUDGET")
                writer.write(block); copied.update(block)
            writer.flush(); os.fsync(writer.fileno())
        result["local_snapshot_copy_created"] = True
        result["timings"]["copy_seconds"] = time.monotonic() - copy_started
        _require(copied.hexdigest() == payload["source_sha256"] and _metadata(source) == metadata,
                 "OFFLINE_AUDIT_SOURCE_CHANGED")
        _sidecars(source)
        site_paths = sorted(set(sysconfig.get_paths()[key] for key in ("purelib", "platlib")))
        request = {"bundle": str(capsule), "manifest": manifest, "database": str(copy),
                   "pin": payload["external_history_pin"], "site_paths": site_paths,
                   "timeout_seconds": deadline - time.monotonic()}
        _require(request["timeout_seconds"] > 0, "OFFLINE_AUDIT_TIME_BUDGET")
        env = {key: value for key, value in os.environ.items() if key.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH")}
        env.update(PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
        child_started = time.monotonic()
        try:
            with (output / "child-stdout.bin").open("xb") as stdout, (output / "child-stderr.bin").open("xb") as stderr:
                try:
                    completed = subprocess.run([sys.executable, "-I", "-S", "-B", str(capsule / "annex_generation_runner.py")],
                        input=encode(request), stdout=stdout, stderr=stderr, env=env, cwd=output,
                        timeout=request["timeout_seconds"], check=False)
                except subprocess.TimeoutExpired:
                    raise ResearchError("OFFLINE_AUDIT_TIME_BUDGET") from None
        finally:
            result["timings"]["child_seconds"] = time.monotonic() - child_started
        post_started = time.monotonic()
        with (output / "child-stdout.bin").open("rb") as stream:
            raw = stream.read(frozen.MAX_OUTPUT_BYTES + 1)
        _require(len(raw) <= frozen.MAX_OUTPUT_BYTES, "OFFLINE_AUDIT_CHILD_OUTPUT_SIZE")
        child = read_json(raw)
        if completed.returncode or child.get("status") != "VERIFIED_ARCHIVED_GENERATION":
            code = child.get("error_code")
            raise ResearchError(code if isinstance(code, str) and _SAFE_CODE.fullmatch(code)
                                and code.startswith(("ANNEX_", "AGOP_", "RESEARCH_")) else "OFFLINE_AUDIT_CHILD_UNAVAILABLE")
        body = child.get("payload")
        _require(isinstance(body, dict) and child.get("sha256") == digest(body)
            and body.get("contract") == frozen.REPORT and body.get("scope") == "ARCHIVED_HISTORY_REPLAY_ONLY"
            and body.get("manifest_sha256") == payload["manifest_sha256"]
            and body.get("generation_sha256") == payload["generation_sha256"]
            and body.get("trusted_history_pin") == payload["external_history_pin"]
            and type(body.get("sequence")) is int and payload["external_history_pin"]["sequence"] <= body["sequence"] <= 100000
            and all(body.get(key) is False for key in ("db_writes", "production_connected", "execution_authority", "package_binary_integrity_certified")),
            "OFFLINE_AUDIT_CHILD_REPORT_MISMATCH")
        _sha(body.get("audit_sha256")); _sha(body.get("checkpoint_sha256"))
        _require(type(body.get("loaded_source_count")) is int and body["loaded_source_count"] > 0
                 and (body["sequence"] != payload["external_history_pin"]["sequence"]
                      or body["audit_sha256"] == payload["external_history_pin"]["sha256"]),
                 "OFFLINE_AUDIT_CHILD_PIN_PROOF_MISMATCH")
        frozen.verify_bundle(capsule, payload["manifest_sha256"])
        _require(_file_hash(copy, deadline) == payload["source_sha256"] and _metadata(source) == metadata
                 and _file_hash(source, deadline) == payload["source_sha256"], "OFFLINE_AUDIT_SOURCE_CHANGED")
        _sidecars(source); _sidecars(copy)
        _require(_tool_identity() == payload["tool_sha256"], "OFFLINE_AUDIT_TOOL_CHANGED")
        _require(time.monotonic() < deadline, "OFFLINE_AUDIT_TIME_BUDGET")
        result["timings"]["post_verification_seconds"] = time.monotonic() - post_started
        result.update(state="VERIFIED_OFFLINE_FULL_REPLAY", report=child, error_code=None)
    except Exception as error:
        code = str(error) if isinstance(error, ResearchError) else "OFFLINE_AUDIT_LOCAL_JOB_UNAVAILABLE"
        result.update(state="UNAVAILABLE", report=None, error_code=code if _SAFE_CODE.fullmatch(code) else "OFFLINE_AUDIT_LOCAL_JOB_UNAVAILABLE")
    result["elapsed_seconds"] = time.monotonic() - started
    wrapped = {"payload": result, "sha256": digest(result)}
    write_new_private(output / "result.json", wrapped)
    return wrapped
