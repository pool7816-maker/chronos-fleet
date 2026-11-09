"""Protected broker collection state. Only a locked commit replaces current.json."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import uuid

from broker_collection_plan import COMPLETION, MAX_WINDOWS_PER_RUN, advance_checkpoint, build_plan
from broker_review_store import OUTPUT_ROOT, _acl, _no_links, _parse, _read, _secure_new
from broker_service_storage import EVIDENCE_ROOT as SERVICE_EVIDENCE_ROOT, STATE_ROOT, read_private, verify_path
from research_observations import digest


SEED_CONTRACT = "chronos.broker_collection_seed.v1"
MANIFEST_CONTRACT = "chronos.broker_collection_manifest.v1"
POINTER_NAME = "current.json"
MANIFEST_NAME = "collection_manifest.json"
RESULT_NAME = "collection_result.json"
PREVIOUS_NAME = "previous_pointer.json"
_MAX_POINTER, _MAX_SEED, _MAX_MANIFEST = 2048, 256_000, 65_536
_MAX_FILES, _MAX_TOTAL, _MAX_FILE = 96, 48_000_000, 16_000_000
_FOLDER_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,119}")
_JSON_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,119}\.json")
_STATUSES = {"COMPLETE", "PARTIAL", "FAILED"}


class CollectionStateError(ValueError):
    """Fixed diagnostics. Paths and private data never appear in an error."""


def _fail(code="COLLECTION_STATE_INVALID"):
    raise CollectionStateError(code)


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _pin(value):
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
        _fail("COLLECTION_SHA_REQUIRED")
    return value


def _service_path(path):
    return any(path == root or path.is_relative_to(root) for root in (STATE_ROOT, SERVICE_EVIDENCE_ROOT))


def _verify_new_state_file(path):
    if _service_path(path):
        verify_path(path, directory=False)
    else:
        _secure_new(path, directory=False)


def _root(value, *, private):
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        _fail()
    _no_links(path)
    if not path.is_dir():
        _fail()
    if _service_path(path):
        verify_path(path, directory=True)
    elif private:
        _acl(path)
    return path


def _regular_identity(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400):
        _fail("COLLECTION_FILE_LINK")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _read_bound(path, *, limit, inherited=False):
    identity = _regular_identity(path)
    raw = read_private(path, limit=limit) if _service_path(path) else _read(path, limit=limit, inherited=inherited)
    if _regular_identity(path) != identity or len(raw) != identity[2]:
        _fail("COLLECTION_FILE_CHANGED")
    return raw


def _read_pointer(root):
    path = root / POINTER_NAME
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    return _read_bound(path, limit=_MAX_POINTER)


def _parse_pointer(raw, seed_sha256):
    value = _parse(raw)
    if (type(value) is not dict or set(value) != {"seed_sha256", "run_folder", "manifest_sha256"}
            or value["seed_sha256"] != seed_sha256 or not isinstance(value["run_folder"], str)
            or not _FOLDER_NAME.fullmatch(value["run_folder"])):
        _fail("COLLECTION_POINTER_INVALID")
    _pin(value["manifest_sha256"])
    return value


def _requests(value):
    if type(value) is not list or not value:
        _fail("COLLECTION_REQUESTS_INVALID")
    build_plan(value, now=datetime.now(timezone.utc))
    return value


def _load_seed(seed, seed_sha256, root):
    path = Path(seed)
    if path.parent != root or not _JSON_NAME.fullmatch(path.name) or path.name.casefold() == POINTER_NAME:
        _fail("COLLECTION_SEED_PATH")
    raw = _read_bound(path, limit=_MAX_SEED)
    if _hash(raw) != _pin(seed_sha256):
        _fail("COLLECTION_SEED_PIN")
    seed_data = _parse(raw)
    if (type(seed_data) is not dict or set(seed_data) != {"contract", "credential_envelope_sha256", "requests"}
            or seed_data["contract"] != SEED_CONTRACT):
        _fail("COLLECTION_SEED_INVALID")
    return _pin(seed_data["credential_envelope_sha256"]), _requests(seed_data["requests"])


def _bundle(folder, evidence_root, manifest_sha256, seed_sha256, *, metadata_only=False):
    """Verify a full bundle, or only its manifest-bound receipts for monitoring."""
    folder = Path(folder)
    root = _root(evidence_root, private=False)
    if folder.parent != root or not _FOLDER_NAME.fullmatch(folder.name):
        _fail("COLLECTION_RUN_PATH")
    _root(folder, private=True)
    manifest_raw = _read_bound(folder / MANIFEST_NAME, limit=_MAX_MANIFEST, inherited=True)
    if _hash(manifest_raw) != _pin(manifest_sha256):
        _fail("COLLECTION_MANIFEST_PIN")
    manifest = _parse(manifest_raw)
    if (type(manifest) is not dict
            or set(manifest) != {"contract", "seed_sha256", "files", "financial_import_allowed"}
            or manifest["contract"] != MANIFEST_CONTRACT or manifest["seed_sha256"] != seed_sha256
            or manifest["financial_import_allowed"] is not False):
        _fail("COLLECTION_MANIFEST_INVALID")
    files = manifest["files"]
    if (type(files) is not dict or not 1 <= len(files) <= _MAX_FILES
            or MANIFEST_NAME in files or RESULT_NAME not in files
            or not all(_JSON_NAME.fullmatch(name) for name in files)):
        _fail("COLLECTION_MANIFEST_INVALID")
    expected_names = set(files) | {MANIFEST_NAME}
    if {path.name for path in folder.iterdir()} != expected_names:
        _fail("COLLECTION_BUNDLE_FILES")
    raw_by_name, total = {}, 0
    for name, entry in files.items():
        if (type(entry) is not dict or set(entry) != {"bytes", "sha256"}
                or type(entry["bytes"]) is not int or not 1 <= entry["bytes"] <= _MAX_FILE):
            _fail("COLLECTION_MANIFEST_INVALID")
        total += entry["bytes"]
        if total > _MAX_TOTAL:
            _fail("COLLECTION_BUNDLE_SIZE")
        pin = _pin(entry["sha256"])
        if metadata_only and name not in (RESULT_NAME, PREVIOUS_NAME):
            continue
        raw = _read_bound(folder / name, limit=entry["bytes"], inherited=True)
        if len(raw) != entry["bytes"] or _hash(raw) != pin:
            _fail("COLLECTION_FILE_PIN")
        if name in (RESULT_NAME, PREVIOUS_NAME) or re.fullmatch(r"window_[0-9]{2}\.json", name):
            raw_by_name[name] = raw
    if {path.name for path in folder.iterdir()} != expected_names:
        _fail("COLLECTION_BUNDLE_FILES")
    result = _parse(raw_by_name[RESULT_NAME])
    if (type(result) is not dict or result.get("seed_sha256") != seed_sha256
            or result.get("financial_import_allowed") is not False
            or result.get("db_writes") is not False or "prior_pointer_sha256" not in result):
        _fail("COLLECTION_RESULT_AUTHORITY")
    previous = raw_by_name.get(PREVIOUS_NAME)
    prior_pin = result["prior_pointer_sha256"]
    if prior_pin is None:
        if previous is not None:
            _fail("COLLECTION_PREVIOUS_POINTER")
    elif previous is None or _hash(previous) != _pin(prior_pin):
        _fail("COLLECTION_PREVIOUS_POINTER")
    else:
        _parse_pointer(previous, seed_sha256)
    if metadata_only:
        outcomes = result.get("outcomes")
        if not isinstance(outcomes, list) or not 1 <= len(outcomes) <= MAX_WINDOWS_PER_RUN:
            _fail("COLLECTION_OUTCOMES_INVALID")
        for index, outcome in enumerate(outcomes, 1):
            evidence = outcome.get("evidence_sha256") if isinstance(outcome, dict) else None
            if evidence is not None and _pin(evidence) != files.get(f"window_{index:02d}.json", {}).get("sha256"):
                _fail("COLLECTION_WINDOW_PIN")
    return result, previous, raw_by_name


def _same_scopes(first, second):
    if [row["scope"] for row in first] != [row["scope"] for row in second]:
        _fail("COLLECTION_SCOPE_CHANGED")


@dataclass(frozen=True)
class CollectionState:
    seed_path: Path
    seed_sha256: str
    credential_envelope_sha256: str
    requests: list
    pointer_raw: bytes | None

    @property
    def pointer_sha256(self):
        return None if self.pointer_raw is None else _hash(self.pointer_raw)


def load_state(seed, expected_seed_sha256, *, state_root=STATE_ROOT, evidence_root=OUTPUT_ROOT):
    """Read a pinned seed and the current verified run, without creating state."""
    try:
        root = _root(state_root, private=True)
        credential_pin, requests = _load_seed(seed, expected_seed_sha256, root)
        pointer_raw = _read_pointer(root)
        if pointer_raw is not None:
            pointer = _parse_pointer(pointer_raw, expected_seed_sha256)
            result, _, _ = _bundle(Path(evidence_root) / pointer["run_folder"], evidence_root,
                                   pointer["manifest_sha256"], expected_seed_sha256)
            next_requests = _requests(result["next_requests"])
            _same_scopes(requests, next_requests)
            requests = next_requests
        return CollectionState(Path(seed), expected_seed_sha256, credential_pin, requests, pointer_raw)
    except CollectionStateError:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        _fail()


@dataclass(frozen=True)
class _CollectionLock:
    path: Path
    identity: tuple
    handle: object


def _assert_lock(lock):
    if not isinstance(lock, _CollectionLock):
        _fail("COLLECTION_LOCK_REQUIRED")
    import pywintypes
    import win32file

    try:
        info = win32file.GetFileInformationByHandle(lock.handle)
        file_index = (info[8] << 32) | info[9]
        if (file_index != lock.identity[1] or info[5:8] != (0, 0, 1)
                or _regular_identity(lock.path) != lock.identity):
            _fail("COLLECTION_LOCK_CHANGED")
        if _service_path(lock.path):
            verify_path(lock.path, directory=False)
        else:
            _acl(lock.path)
    except (OSError, ValueError, pywintypes.error):
        _fail("COLLECTION_LOCK_CHANGED")


@contextmanager
def collection_lock(*, state_root=STATE_ROOT):
    """Create an exclusive lock removed by Windows when its owner exits."""
    if os.name != "nt":
        _fail("COLLECTION_LOCK_WINDOWS_REQUIRED")
    import pywintypes
    import win32con
    import win32file
    import winerror

    try:
        root = _root(state_root, private=True)
        path = root / "collection.lock"
        # Keep the original path so older workers see the same exclusion.
        # CREATE_NEW never opens, replaces, or deletes a legacy lock.
        handle = win32file.CreateFile(
            str(path), win32con.GENERIC_READ | win32con.DELETE,
            win32con.FILE_SHARE_READ, None, win32con.CREATE_NEW,
            win32con.FILE_FLAG_DELETE_ON_CLOSE | win32file.FILE_FLAG_OPEN_REPARSE_POINT, None,
        )
    except pywintypes.error as error:
        if error.winerror in {winerror.ERROR_FILE_EXISTS, winerror.ERROR_ALREADY_EXISTS}:
            _fail("COLLECTION_LOCK_BUSY")
        _fail("COLLECTION_LOCK_UNAVAILABLE")
    except (OSError, ValueError, TypeError):
        _fail("COLLECTION_LOCK_UNAVAILABLE")
    try:
        _verify_new_state_file(path)
        lock = _CollectionLock(path, _regular_identity(path), handle)
        _assert_lock(lock)
        try:
            yield lock
        finally:
            _assert_lock(lock)
    finally:
        handle.Close()


def _verify_transition(requests, result, raw_files, folder_name):
    plan, plan_sha = result["plan"], _pin(result["plan_sha256"])
    planned = datetime.fromisoformat(plan["planned_at"])
    followup = any(item["reason"] == "FOLLOWUP_NOT_SELECTED" for item in plan["blocked"])
    selected = frozenset(digest(window["scope"]) for window in plan["windows"]) if followup else None
    if (digest(plan) != plan_sha or build_plan(requests, now=planned, max_windows=plan["max_windows"],
                                              max_window_days=plan["max_window_days"], catchup_scopes=selected) != plan):
        _fail("COLLECTION_PLAN_CHANGED")
    outcomes = result["outcomes"]
    windows = plan["windows"]
    if type(outcomes) is not list or len(outcomes) != len(windows) or not windows:
        _fail("COLLECTION_OUTCOMES_INVALID")
    current = {digest(row["scope"]): row for row in requests}
    seen_pins = {row["checkpoint"]["evidence_sha256"] for row in requests if row["checkpoint"] is not None}
    updated = {}
    for index, (window, outcome) in enumerate(zip(windows, outcomes), 1):
        if (type(outcome) is not dict or outcome.get("window") != window or outcome["status"] not in _STATUSES
                or type(outcome["checkpoint_advanced"]) is not bool):
            _fail("COLLECTION_OUTCOMES_INVALID")
        status = outcome["status"]
        source_status = outcome["source_status"]
        evidence_pin = outcome["evidence_sha256"]
        if source_status not in _STATUSES | {None} or (status != "FAILED" and status != source_status):
            _fail("COLLECTION_OUTCOMES_INVALID")
        if evidence_pin is not None:
            raw = raw_files.get(f"window_{index:02d}.json")
            if raw is None or _hash(raw) != _pin(evidence_pin) or evidence_pin in seen_pins:
                _fail("COLLECTION_WINDOW_PIN")
            seen_pins.add(evidence_pin)
            evidence = _parse(raw)
            if (evidence["run_id"] != folder_name or evidence["scope_window"] != window
                    or evidence["source_reply"]["window"] != window
                    or evidence["source_reply"]["status"] != (source_status or "FAILED")):
                _fail("COLLECTION_WINDOW_BINDING")
            from broker_collection_sources import verify_partition
            verify_partition(evidence["source_reply"])
        elif status != "FAILED":
            _fail("COLLECTION_WINDOW_PIN")
        key = digest(window["scope"])
        previous = current[key]
        next_row = previous
        if status == "COMPLETE" and window["mode"] != "SNAPSHOT":
            completion = {field: window[field] for field in
                          ("scope", "date_basis", "from_day", "to_day", "previous_checkpoint_sha256")}
            completion.update(contract=COMPLETION, status="COMPLETE", completed_at=plan["planned_at"],
                              evidence_sha256=evidence_pin, plan_sha256=plan_sha)
            checkpoint = advance_checkpoint(
                previous["checkpoint"], expected_checkpoint_sha256=previous["expected_checkpoint_sha256"],
                plan=plan, expected_plan_sha256=plan_sha, completion=completion,
                expected_completion_sha256=digest(completion),
            )
            next_row = {**previous, "checkpoint": checkpoint, "expected_checkpoint_sha256": digest(checkpoint)}
        if outcome["checkpoint_advanced"] != (next_row != previous):
            _fail("COLLECTION_ADVANCE_MISMATCH")
        updated[key] = next_row
    if [updated.get(key, row) for key, row in current.items()] != result["next_requests"]:
        _fail("COLLECTION_ADVANCE_MISMATCH")


def commit_state(state, run_folder, expected_manifest_sha256, *, lock, evidence_root=OUTPUT_ROOT):
    """Verify run evidence and CAS the exact previous pointer under the collection lock."""
    try:
        _assert_lock(lock)
        root = _root(lock.path.parent, private=True)
        if not isinstance(state, CollectionState) or state.seed_path.parent != root:
            _fail("COLLECTION_LOCK_SCOPE")
        latest = load_state(state.seed_path, state.seed_sha256, state_root=root, evidence_root=evidence_root)
        if latest != state:
            _fail("COLLECTION_POINTER_CAS")
        folder = Path(run_folder)
        result, previous, files = _bundle(folder, evidence_root, expected_manifest_sha256, state.seed_sha256)
        if previous != state.pointer_raw or result["prior_pointer_sha256"] != state.pointer_sha256:
            _fail("COLLECTION_POINTER_CAS")
        next_requests = _requests(result["next_requests"])
        _same_scopes(state.requests, next_requests)
        _verify_transition(state.requests, result, files, folder.name)

        pointer = {"seed_sha256": state.seed_sha256, "run_folder": folder.name,
                   "manifest_sha256": expected_manifest_sha256}
        raw = (json.dumps(pointer, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
        staging = root / f".current_{uuid.uuid4().hex}.tmp"
        with staging.open("xb") as stream:
            _verify_new_state_file(staging)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if _read_bound(staging, limit=_MAX_POINTER) != raw:
            _fail("COLLECTION_POINTER_READBACK")
        _assert_lock(lock)
        if _read_pointer(root) != state.pointer_raw:
            _fail("COLLECTION_POINTER_CAS")
        _load_seed(state.seed_path, state.seed_sha256, root)
        os.replace(staging, root / POINTER_NAME)
        if _read_pointer(root) != raw:
            _fail("COLLECTION_POINTER_READBACK")
        return pointer
    except CollectionStateError:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        _fail()
