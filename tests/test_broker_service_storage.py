"""Exercise the service storage boundary with synthetic security descriptors."""
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

import broker_service_storage as storage
from broker_credentials import (
    ADMINISTRATORS_SID, FULL_CONTROL, LOCAL_SERVICE_SID, READ_AND_EXECUTE, SYNCHRONIZE, SYSTEM_SID,
)


def _descriptor(*, directory, protected, owner=ADMINISTRATORS_SID, service_mask=0x1301BF):
    flags = (3 if directory else 0) | (0 if protected else 16)
    return {
        "owner": owner,
        "protected": protected,
        "aces": [
            (ADMINISTRATORS_SID, 0, flags, FULL_CONTROL),
            (SYSTEM_SID, 0, flags, FULL_CONTROL),
            (LOCAL_SERVICE_SID, 0, flags, service_mask),
        ],
    }


@pytest.fixture
def storage_dirs(tmp_path, monkeypatch):
    state, evidence = tmp_path / "state", tmp_path / "evidence"
    state.mkdir()
    evidence.mkdir()
    monkeypatch.setattr(storage, "STATE_ROOT", state)
    monkeypatch.setattr(storage, "EVIDENCE_ROOT", evidence)
    acl_calls = []

    def describe(path):
        acl_calls.append(path)
        if path == state / "seed.json":
            return _descriptor(directory=False, protected=True, service_mask=READ_AND_EXECUTE | SYNCHRONIZE)
        root = path in (state, evidence)
        return _descriptor(directory=path.is_dir(), protected=root,
                           owner=ADMINISTRATORS_SID if root else LOCAL_SERVICE_SID)

    monkeypatch.setattr(storage, "_descriptor", describe)
    return state, evidence, acl_calls


@pytest.mark.parametrize("directory", [False, True])
def test_inherited_children_can_be_created_by_local_service(directory):
    storage._validate_descriptor(
        **_descriptor(directory=directory, protected=False, owner=LOCAL_SERVICE_SID), directory=directory)


@pytest.mark.parametrize("case", ["wrong_owner", "unprotected", "wrong_flags", "local_full", "extra_ace", "deny"])
def test_root_requires_exact_protected_descriptor(case):
    value = _descriptor(directory=True, protected=True)
    if case == "wrong_owner":
        value["owner"] = LOCAL_SERVICE_SID
    elif case == "unprotected":
        value["protected"] = False
    elif case == "wrong_flags":
        value["aces"][0] = (ADMINISTRATORS_SID, 0, 19, FULL_CONTROL)
    elif case == "local_full":
        value["aces"][2] = (LOCAL_SERVICE_SID, 0, 3, FULL_CONTROL)
    elif case == "extra_ace":
        value["aces"].append(("S-1-1-0", 0, 3, FULL_CONTROL))
    else:
        value["aces"][2] = (LOCAL_SERVICE_SID, 1, 3, 0x1301BF)
    with pytest.raises(storage.ServiceStorageError, match="ACL"):
        storage._validate_descriptor(**value, directory=True, root=True)


def test_seed_retains_exact_separate_read_only_acl(storage_dirs, monkeypatch):
    state, _, _ = storage_dirs
    seed = state / "seed.json"
    seed.write_bytes(b"{}\n")
    assert storage.read_private(seed, limit=3) == b"{}\n"
    original = storage._descriptor
    monkeypatch.setattr(storage, "_descriptor", lambda path:
                        _descriptor(directory=False, protected=True) if path == seed else original(path))
    with pytest.raises(storage.ServiceStorageError, match="ACL"):
        storage.read_private(seed)


def test_scope_rejects_other_folders_before_acl_or_content_read(storage_dirs):
    state, evidence, acl_calls = storage_dirs
    outside = evidence.parent / "outside"
    outside.mkdir()
    target = outside / "payload.json"
    target.write_bytes(b"{}\n")
    for path in (target, state / ".." / "outside" / "payload.json", evidence / "NUL.json",
                 evidence / "payload.json:stream"):
        with pytest.raises(storage.ServiceStorageError, match="SCOPE"):
            storage.read_private(path)
    assert not acl_calls


def test_hardlink_and_reparse_point_are_refused(storage_dirs, monkeypatch):
    state, _, _ = storage_dirs
    target = state / "current.json"
    target.write_bytes(b"{}\n")
    os.link(target, state / "copy.json")
    with pytest.raises(storage.ServiceStorageError, match="LINK"):
        storage.read_private(target)

    other = state / "protected.json"
    other.write_bytes(b"{}\n")
    real_lstat = Path.lstat

    def pretend_reparse(path):
        info = real_lstat(path)
        if path == other:
            return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400)
        return info

    monkeypatch.setattr(Path, "lstat", pretend_reparse)
    with pytest.raises(storage.ServiceStorageError, match="LINK"):
        storage.read_private(other)


def test_writer_keeps_exact_bytes_and_never_overwrites(storage_dirs):
    _, evidence, acl_calls = storage_dirs
    folder = evidence / "run-1"
    writer = storage.ServiceEvidenceWriter()
    pin = writer(folder, "collection_result.json", {"kind": "synthetic"})
    path = folder / "collection_result.json"
    raw = storage.read_private(path, expected_sha256=pin)
    assert json.loads(raw) == {"kind": "synthetic"}
    assert pin == hashlib.sha256(raw).hexdigest()
    assert {evidence, folder, path}.issubset(set(acl_calls))

    previous = b'{"example":"prior bytes"}\n'
    previous_pin = writer.write_bytes(folder, "previous_pointer.json", previous)
    assert storage.read_private(folder / "previous_pointer.json", expected_sha256=previous_pin) == previous
    with pytest.raises(storage.ServiceStorageError, match="NEW_REQUIRED"):
        writer(folder, "collection_result.json", {"replacement": True})
    with pytest.raises(storage.ServiceStorageError, match="NEW_REQUIRED"):
        storage.ServiceEvidenceWriter()(folder, "unreviewed.json", {})
    with pytest.raises(storage.ServiceStorageError, match="SCOPE"):
        writer(evidence / "other", "replacement.json", {})
    assert path.read_bytes() == raw


def test_readback_digest_bounds_and_invalid_payload(storage_dirs, monkeypatch):
    state, evidence, _ = storage_dirs
    current = state / "current.json"
    current.write_bytes(b"{}\n")
    with pytest.raises(storage.ServiceStorageError, match="PIN"):
        storage.read_private(current, expected_sha256="0" * 64)
    with pytest.raises(storage.ServiceStorageError, match="LIMIT"):
        storage.read_private(current, limit=2)
    folder = evidence / "run-2"
    writer = storage.ServiceEvidenceWriter()
    with pytest.raises(storage.ServiceStorageError, match="PAYLOAD"):
        writer(folder, "invalid.json", {"number": float("nan")})
    assert not folder.exists()
    monkeypatch.setattr(storage, "MAX_FILES", 1)
    writer(folder, "one.json", {})
    with pytest.raises(storage.ServiceStorageError, match="LIMIT"):
        writer(folder, "two.json", {})
    assert sorted(path.name for path in folder.iterdir()) == ["one.json"]


def test_modified_parent_acl_blocks_even_correct_file_acl(storage_dirs, monkeypatch):
    _, evidence, _ = storage_dirs
    folder = evidence / "run-3"
    path = folder / "one.json"
    writer = storage.ServiceEvidenceWriter()
    writer(folder, path.name, {})
    original = storage._descriptor

    def changed(path):
        if path == folder:
            return _descriptor(directory=True, protected=False, owner=LOCAL_SERVICE_SID, service_mask=FULL_CONTROL)
        return original(path)

    monkeypatch.setattr(storage, "_descriptor", changed)
    with pytest.raises(storage.ServiceStorageError, match="ACL"):
        storage.read_private(path)
