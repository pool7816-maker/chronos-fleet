"""Pack and verify one closed, protected broker evidence snapshot."""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat

import broker_collection_state as collection
import broker_recovery_inventory as capture
from broker_review_store import _no_links, _secure_new
import broker_rollforward_store as rollforward
import recovery_kit as kit


CONTRACT = "chronos.broker_recovery_bundle.v1"
MANIFEST_NAME = "broker-recovery.json"
_MAX_MANIFEST = 8_000_000
_CHUNK = 1024 * 1024
_PIN = re.compile(r"[0-9a-f]{64}")
_HEAD_PINS = {
    "seed_sha256": "state/seed.json",
    "config_sha256": "state/rollforward-config.json",
    "collection_pointer_sha256": "state/current.json",
    "review_pointer_sha256": "state/rollforward-current.json",
}


class BrokerRecoveryBundleError(ValueError):
    """Fixed diagnostics exclude private locations and content."""


def _fail(code):
    raise BrokerRecoveryBundleError(code)


def _pin(value):
    if not isinstance(value, str) or not _PIN.fullmatch(value):
        _fail("BROKER_RECOVERY_PIN")
    return value


def _encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _absolute(value, *, exists=True):
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts or str(path).startswith("\\\\"):
        _fail("BROKER_RECOVERY_PATH")
    if exists:
        _no_links(path)
        return path.resolve(strict=True)
    _no_links(path.parent)
    try:
        path.lstat()
    except FileNotFoundError:
        return path.parent.resolve(strict=True) / path.name
    _fail("BROKER_RECOVERY_TARGET_EXISTS")


def _identity(info):
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400):
        _fail("BROKER_RECOVERY_LINK")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _stream(path, limit, *, destination=None, collect=False, expected=None):
    _no_links(path)
    initial = _identity(path.lstat())
    if not 1 <= initial[2] <= limit or (expected is not None and initial[2] != expected["size"]):
        _fail("BROKER_RECOVERY_SIZE")
    checksum, copied, chunks = hashlib.sha256(), 0, []
    with path.open("rb") as stream:
        if _identity(os.fstat(stream.fileno())) != initial:
            _fail("BROKER_RECOVERY_CHANGED")
        while block := stream.read(min(_CHUNK, initial[2] + 1 - copied)):
            copied += len(block)
            if copied > initial[2]:
                _fail("BROKER_RECOVERY_CHANGED")
            checksum.update(block)
            if destination is not None:
                destination.write(block)
            if collect:
                chunks.append(block)
        if _identity(os.fstat(stream.fileno())) != initial:
            _fail("BROKER_RECOVERY_CHANGED")
    _no_links(path)
    if copied != initial[2] or _identity(path.lstat()) != initial:
        _fail("BROKER_RECOVERY_CHANGED")
    info = {"size": copied, "sha256": checksum.hexdigest()}
    if expected is not None and info != expected:
        _fail("BROKER_RECOVERY_FILE_PIN")
    return b"".join(chunks) if collect else info


def _members(files):
    if type(files) is not dict or not 1 <= len(files) <= capture.MAX_FILES:
        _fail("BROKER_RECOVERY_MEMBERS")
    folded, total = set(), 0
    for name, info in files.items():
        capture.validate_logical_path(name)
        if (name.casefold() in folded or type(info) is not dict or set(info) != {"size", "sha256"}
                or type(info["size"]) is not int or not 1 <= info["size"] <= capture.MAX_FILE_BYTES):
            _fail("BROKER_RECOVERY_MEMBERS")
        folded.add(name.casefold())
        _pin(info["sha256"])
        total += info["size"]
        if total > capture.MAX_TOTAL_BYTES:
            _fail("BROKER_RECOVERY_SIZE")
    return total


def _snapshot(value):
    if type(value) is not dict or set(value) != {"contract", *_HEAD_PINS, "files", "run_count"}:
        _fail("BROKER_RECOVERY_INVENTORY")
    if (value["contract"] != capture.CONTRACT or type(value["run_count"]) is not int
            or not 1 <= value["run_count"] <= capture.MAX_RUNS):
        _fail("BROKER_RECOVERY_INVENTORY")
    for name in _HEAD_PINS:
        _pin(value[name])
    _members(value["files"])
    if any(value["files"].get(path, {}).get("sha256") != value[key] for key, path in _HEAD_PINS.items()):
        _fail("BROKER_RECOVERY_HEADS")
    return value


def _prepare(inventory):
    if type(inventory) is not dict or type(inventory.get("files")) is not list:
        _fail("BROKER_RECOVERY_INVENTORY")
    if not 1 <= len(inventory["files"]) <= capture.MAX_FILES:
        _fail("BROKER_RECOVERY_INVENTORY")
    sources, files, source_keys = {}, {}, set()
    for row in inventory["files"]:
        if type(row) is not dict or set(row) != {"logical_path", "source_path", "size", "sha256"}:
            _fail("BROKER_RECOVERY_INVENTORY")
        name = capture.validate_logical_path(row["logical_path"])
        source = _absolute(row["source_path"])
        if name in sources or source.name != PurePosixPath(name).name or str(source).casefold() in source_keys:
            _fail("BROKER_RECOVERY_SOURCE")
        sources[name] = source
        source_keys.add(str(source).casefold())
        files[name] = {"size": row["size"], "sha256": row["sha256"]}
    return _snapshot({**inventory, "files": files}), sources


def plan(inventory):
    """Return a path-free fingerprint and sizes for a checked inventory."""
    try:
        snapshot, _ = _prepare(inventory)
        return _summary(snapshot)
    except BrokerRecoveryBundleError:
        raise
    except (OSError, TypeError, ValueError, KeyError, RecursionError):
        _fail("BROKER_RECOVERY_PLAN")


def _summary(snapshot):
    return {"inventory_sha256": _sha(_encoded(snapshot)), "file_count": len(snapshot["files"]),
            "bytes": sum(item["size"] for item in snapshot["files"].values()),
            "run_count": snapshot["run_count"]}


def _tree(root, names):
    """Match expected children without descending into unexpected members."""
    children = {}
    for name in names:
        path = PurePosixPath(name)
        for parent, child in zip(reversed(path.parents), path.parts):
            children.setdefault(parent, set()).add(child)
    for parent, expected in children.items():
        directory = root / parent
        _no_links(directory)
        if not directory.is_dir():
            _fail("BROKER_RECOVERY_TREE")
        with os.scandir(directory) as entries:
            actual = set()
            for entry in entries:
                if entry.name not in expected:
                    _fail("BROKER_RECOVERY_TREE")
                actual.add(entry.name)
        if actual != expected:
            _fail("BROKER_RECOVERY_TREE")


def _file(root, files, name):
    info = files[name]
    return _stream(root / name, info["size"], collect=True, expected=info)


def _json_file(root, files, name):
    return collection._parse(_file(root, files, name))


def _manifest_members(files, prefix, manifest_name, manifest):
    members = manifest["files"]
    if type(members) is not dict or not members or manifest_name in members:
        _fail("BROKER_RECOVERY_CLOSURE")
    expected = {prefix + manifest_name}
    for basename, info in members.items():
        if (not isinstance(basename, str) or "/" in basename or type(info) is not dict
                or set(info) != {"bytes", "sha256"}):
            _fail("BROKER_RECOVERY_CLOSURE")
        name = prefix + basename
        if files.get(name) != {"size": info["bytes"], "sha256": info["sha256"]}:
            _fail("BROKER_RECOVERY_CLOSURE")
        expected.add(name)
    return expected


def _import_members(root, files):
    """Close optional enrollments over the single original review they need."""
    expected = set()
    for broker in ("meritz", "toss", "toss-trades", "fx"):
        name = f"imports/{broker}/enrollment.json"
        if name in files:
            if type(_json_file(root, files, name)) is not dict:
                _fail("BROKER_RECOVERY_IMPORTS")
            expected.add(name)
    if "imports/meritz/enrollment.json" not in expected:
        return expected
    from broker_review_store import INDEX_CONTRACT, MANIFEST_CONTRACT
    finishes = [name for name in files if name.startswith("imports/review-index/") and name.endswith("_finished.json")]
    if len(finishes) != 1:
        _fail("BROKER_RECOVERY_IMPORTS")
    finish_name = finishes[0]
    attempt = PurePosixPath(finish_name).name.removesuffix("_finished.json")
    start_name = f"imports/review-index/{attempt}_started.json"
    start, finish = (_json_file(root, files, name) for name in (start_name, finish_name))
    common = {"contract", "attempt_id", "started_at", "state", "source_folder", "manifest_sha256"}
    if (type(start) is not dict or set(start) != common or type(finish) is not dict
            or set(finish) != common | {"finished_at"} or start["contract"] != INDEX_CONTRACT
            or finish["contract"] != INDEX_CONTRACT or start["attempt_id"] != attempt
            or start["state"] != "RUNNING" or start["manifest_sha256"] is not None
            or finish["state"] not in {"FINISHED", "PARTIAL"}
            or any(start[key] != finish[key] for key in ("attempt_id", "started_at", "source_folder"))):
        _fail("BROKER_RECOVERY_IMPORTS")
    prefix = f"imports/review-source/{finish['source_folder']}/"
    manifest_name = prefix + "review_manifest.json"
    if files.get(manifest_name, {}).get("sha256") != _pin(finish["manifest_sha256"]):
        _fail("BROKER_RECOVERY_IMPORTS")
    manifest = _json_file(root, files, manifest_name)
    if (type(manifest) is not dict or manifest.get("contract") != MANIFEST_CONTRACT
            or manifest.get("attempt_id") != attempt):
        _fail("BROKER_RECOVERY_IMPORTS")
    expected.update((start_name, finish_name))
    expected.update(_manifest_members(files, prefix, "review_manifest.json", manifest))
    return expected


def _verify_closure(root, snapshot):
    """Bind the portable snapshot without resolving its original archive paths."""
    files = snapshot["files"]
    expected = set(_HEAD_PINS.values())
    seed_pin, config_pin = snapshot["seed_sha256"], snapshot["config_sha256"]
    seed = _json_file(root, files, "state/seed.json")
    if (type(seed) is not dict or set(seed) != {"contract", "credential_envelope_sha256", "requests"}
            or seed["contract"] != collection.SEED_CONTRACT or not isinstance(seed["requests"], list)):
        _fail("BROKER_RECOVERY_HEADS")
    _pin(seed["credential_envelope_sha256"])
    config = rollforward._config(_file(root, files, "state/rollforward-config.json"), seed_pin)
    current_raw = _file(root, files, "state/current.json")
    review = _json_file(root, files, "state/rollforward-current.json")
    if (type(review) is not dict or set(review) != {"generation", "sha256", "config_sha256"}
            or review["config_sha256"] != config_pin
            or not isinstance(review["generation"], str)
            or not rollforward._GENERATION_NAME.fullmatch(review["generation"])):
        _fail("BROKER_RECOVERY_HEADS")
    generation_name = "state/" + review["generation"]
    expected.add(generation_name)
    if files[generation_name]["sha256"] != _pin(review["sha256"]):
        _fail("BROKER_RECOVERY_HEADS")
    generation = rollforward._decode_generation(_file(root, files, generation_name), config_pin)
    if generation["collection_pointer_sha256"] != snapshot["collection_pointer_sha256"]:
        _fail("BROKER_RECOVERY_HEADS")

    seen = set()
    while current_raw is not None:
        pointer = collection._parse_pointer(current_raw, seed_pin)
        run = pointer["run_folder"]
        if run in seen or len(seen) >= snapshot["run_count"]:
            _fail("BROKER_RECOVERY_CLOSURE")
        seen.add(run)
        prefix = "evidence/" + run + "/"
        manifest_name = prefix + collection.MANIFEST_NAME
        if files[manifest_name]["sha256"] != pointer["manifest_sha256"]:
            _fail("BROKER_RECOVERY_CLOSURE")
        manifest = _json_file(root, files, manifest_name)
        if (manifest["contract"] != collection.MANIFEST_CONTRACT
                or manifest["seed_sha256"] != seed_pin or manifest["financial_import_allowed"] is not False):
            _fail("BROKER_RECOVERY_CLOSURE")
        members = _manifest_members(files, prefix, collection.MANIFEST_NAME, manifest)
        expected.update(members)
        result_name, previous_name = prefix + collection.RESULT_NAME, prefix + collection.PREVIOUS_NAME
        if result_name not in members:
            _fail("BROKER_RECOVERY_CLOSURE")
        result = _json_file(root, files, result_name)
        if (result["seed_sha256"] != seed_pin or result["db_writes"] is not False
                or result["financial_import_allowed"] is not False):
            _fail("BROKER_RECOVERY_CLOSURE")
        prior = result["prior_pointer_sha256"]
        if prior is None:
            if previous_name in members:
                _fail("BROKER_RECOVERY_CLOSURE")
            current_raw = None
        else:
            if previous_name not in members or files[previous_name]["sha256"] != _pin(prior):
                _fail("BROKER_RECOVERY_CLOSURE")
            current_raw = _file(root, files, previous_name)
    if len(seen) != snapshot["run_count"]:
        _fail("BROKER_RECOVERY_CLOSURE")

    if set(config["archives"]) != {*capture.ARCHIVE_MANIFESTS, "meritz_stock_master"}:
        _fail("BROKER_RECOVERY_CLOSURE")
    for role, basename in capture.ARCHIVE_MANIFESTS.items():
        prefix = "archives/" + role + "/"
        name = prefix + basename
        if files[name]["sha256"] != _pin(config["archives"][role]["sha256"]):
            _fail("BROKER_RECOVERY_CLOSURE")
        manifest = _json_file(root, files, name)
        if manifest["financial_import_allowed"] is not False:
            _fail("BROKER_RECOVERY_CLOSURE")
        expected.update(_manifest_members(files, prefix, basename, manifest))
    name = "archives/meritz_stock_master/" + capture.STOCK_MASTER_NAME
    if files[name]["sha256"] != _pin(config["archives"]["meritz_stock_master"]["sha256"]):
        _fail("BROKER_RECOVERY_CLOSURE")
    expected.add(name)
    expected.update(_import_members(root, files))
    if set(files) != expected:
        _fail("BROKER_RECOVERY_CLOSURE")


def _target(path, source_roots, acl_check, protect_path):
    target = _absolute(path, exists=False)
    target = kit._new_target(target, source_roots, acl_check)
    protect_path(target, directory=True)
    return target


def _copy_files(target, files, sources, protect_path):
    directories = {target}
    for name, info in sorted(files.items()):
        destination = target / name
        for directory in reversed(destination.parents):
            if directory.is_relative_to(target) and directory not in directories:
                _no_links(directory.parent)
                directory.mkdir(exist_ok=False)
                protect_path(directory, directory=True)
                directories.add(directory)
        _no_links(destination.parent)
        with destination.open("xb") as output:
            protect_path(destination, directory=False)
            _stream(sources[name], info["size"], destination=output, expected=info)
            output.flush()
            os.fsync(output.fileno())
        _stream(destination, info["size"], expected=info)


def _proof(snapshot, manifest_pin):
    return {**_summary(snapshot), "manifest_sha256": manifest_pin,
            "local_assets_verified": True, "activated": False, "financial_import_allowed": False}


def _read_manifest(root, manifest_pin):
    raw = _stream(root / MANIFEST_NAME, _MAX_MANIFEST, collect=True)
    if _sha(raw) != _pin(manifest_pin):
        _fail("BROKER_RECOVERY_MANIFEST_PIN")
    value = collection._parse(raw)
    if (type(value) is not dict or set(value) != {"contract", "captured_at", "snapshot",
                                                "inventory_sha256", "activated", "financial_import_allowed"}
            or value["contract"] != CONTRACT or value["activated"] is not False
            or value["financial_import_allowed"] is not False
            or datetime.fromisoformat(value["captured_at"]).utcoffset() is None):
        _fail("BROKER_RECOVERY_MANIFEST")
    snapshot = _snapshot(value["snapshot"])
    if value["inventory_sha256"] != _sha(_encoded(snapshot)):
        _fail("BROKER_RECOVERY_MANIFEST")
    return raw, snapshot


def verify(directory, *, expected_manifest_sha256):
    """Verify exact members and their closure against an independent manifest pin."""
    try:
        root = _absolute(directory)
        raw, snapshot = _read_manifest(root, expected_manifest_sha256)
        files = snapshot["files"]
        _tree(root, {*files, MANIFEST_NAME})
        for name, info in files.items():
            _stream(root / name, info["size"], expected=info)
        _verify_closure(root, snapshot)
        _tree(root, {*files, MANIFEST_NAME})
        if _stream(root / MANIFEST_NAME, _MAX_MANIFEST, collect=True) != raw:
            _fail("BROKER_RECOVERY_CHANGED")
        return _proof(snapshot, expected_manifest_sha256)
    except BrokerRecoveryBundleError:
        raise
    except (OSError, TypeError, ValueError, KeyError, OverflowError, RecursionError):
        _fail("BROKER_RECOVERY_VERIFY")


def pack(inventory, target, *, expected_inventory_sha256, acl_check=kit._default_acl, protect_path=_secure_new):
    """Copy only captured members, then publish a manifest after source and closure checks."""
    try:
        snapshot, sources = _prepare(inventory)
        summary = _summary(snapshot)
        if summary["inventory_sha256"] != _pin(expected_inventory_sha256):
            _fail("BROKER_RECOVERY_INVENTORY_PIN")
        state_root = sources["state/seed.json"].parent
        if any(source.parent != state_root for name, source in sources.items() if name.startswith("state/")):
            _fail("BROKER_RECOVERY_SOURCE")
        capture.verify_snapshot(inventory, state_root=state_root)
        output = _target(target, {source.parent for source in sources.values()}, acl_check, protect_path)
        files = snapshot["files"]
        _copy_files(output, files, sources, protect_path)
        _tree(output, files)
        _verify_closure(output, snapshot)
        for name, info in files.items():
            _stream(sources[name], info["size"], expected=info)
        capture.verify_snapshot(inventory, state_root=state_root)
        manifest = _encoded({"contract": CONTRACT, "captured_at": datetime.now(timezone.utc).isoformat(),
                             "snapshot": snapshot, "inventory_sha256": summary["inventory_sha256"],
                             "activated": False, "financial_import_allowed": False})
        if len(manifest) > _MAX_MANIFEST:
            _fail("BROKER_RECOVERY_MANIFEST")
        with (output / MANIFEST_NAME).open("xb") as stream:
            protect_path(output / MANIFEST_NAME, directory=False)
            stream.write(manifest)
            stream.flush()
            os.fsync(stream.fileno())
        return verify(output, expected_manifest_sha256=_sha(manifest))
    except BrokerRecoveryBundleError:
        raise
    except (OSError, TypeError, ValueError, KeyError, OverflowError, RecursionError):
        _fail("BROKER_RECOVERY_PACK")


def restore(directory, target, *, expected_manifest_sha256, acl_check=kit._default_acl, protect_path=_secure_new):
    """Verify and copy to a new private folder, preserving the original snapshot."""
    try:
        source = _absolute(directory)
        proof = verify(source, expected_manifest_sha256=expected_manifest_sha256)
        raw, snapshot = _read_manifest(source, expected_manifest_sha256)
        output = _target(target, {source}, acl_check, protect_path)
        files = snapshot["files"]
        _copy_files(output, files, {name: source / name for name in files}, protect_path)
        _tree(output, files)
        _verify_closure(output, snapshot)
        verify(source, expected_manifest_sha256=expected_manifest_sha256)
        _copy_files(output, {MANIFEST_NAME: {"size": len(raw), "sha256": expected_manifest_sha256}},
                    {MANIFEST_NAME: source / MANIFEST_NAME}, protect_path)
        verify(output, expected_manifest_sha256=expected_manifest_sha256)
        return {**proof, "restored_to_new_directory": True}
    except BrokerRecoveryBundleError:
        raise
    except (OSError, TypeError, ValueError, KeyError, OverflowError, RecursionError):
        _fail("BROKER_RECOVERY_RESTORE")
