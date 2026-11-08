"""CAS and protected evidence behavior using only synthetic local files."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

import broker_collection_state as state_store
import broker_review_store
from broker_collection_execution import execute_plan
from broker_collection_plan import CHECKPOINT
from research_observations import digest


_NOW = datetime(2026, 1, 8, 4, tzinfo=timezone.utc)
_WINDOWS_LOCK = pytest.mark.skipif(os.name != "nt", reason="Windows collection lock")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _save(path, body):
    raw = (json.dumps(body, sort_keys=True) + "\n").encode("utf-8")
    path.write_bytes(raw)
    return _sha(raw)


@pytest.fixture
def private(tmp_path, monkeypatch):
    root, evidence = tmp_path / "state", tmp_path / "evidence"
    root.mkdir()
    evidence.mkdir()
    # Test the file/identity/hash contract without weakening the production ACL check.
    monkeypatch.setattr(state_store, "_acl", lambda path, **kwargs: None)
    monkeypatch.setattr(broker_review_store, "_acl", lambda path, **kwargs: None)
    monkeypatch.setattr(state_store, "_secure_new", lambda path, **kwargs: None)
    scope = {"resource": "toss.fx", "account_scope_sha256": "a" * 64, "source_sha256": "b" * 64}
    checkpoint = {
        "contract": CHECKPOINT, "scope": scope, "coverage_start": "2026-01-01",
        "last_covered_day": "2026-01-03", "evidence_sha256": "c" * 64,
        "previous_checkpoint_sha256": None, "plan_sha256": None, "completion_sha256": None,
    }
    seed = root / "seed.json"
    pin = _save(seed, {"contract": state_store.SEED_CONTRACT, "credential_envelope_sha256": "d" * 64,
                      "requests": [{"scope": scope, "checkpoint": checkpoint,
                                    "expected_checkpoint_sha256": digest(checkpoint)}]})
    return root, evidence, seed, pin


def _load(private):
    root, evidence, seed, pin = private
    return state_store.load_state(seed, pin, state_root=root, evidence_root=evidence)


def _bundle(private, state, *, name="run1", status="COMPLETE", now=_NOW, alter=None,
            misbind_window=False, max_window_days=31, catchup_scopes=None):
    folder = private[1] / name
    folder.mkdir()
    count = 0

    def fetch(window):
        return {"window": window, "status": status, "result": {"synthetic": True}}

    def store(window, reply):
        nonlocal count
        count += 1
        bound = {**window, "from_day": "2025-12-31"} if misbind_window else window
        return _save(folder / f"window_{count:02d}.json", {
            "run_id": name, "recorded_at": now.isoformat(), "scope_window": bound, "source_reply": reply,
        })

    result = execute_plan(state.requests, now=now, fetch=fetch, store=store,
                          max_window_days=max_window_days, catchup_scopes=catchup_scopes)
    result.update(seed_sha256=state.seed_sha256, prior_pointer_sha256=state.pointer_sha256)
    if alter is not None:
        alter(result)
    _save(folder / state_store.RESULT_NAME, result)
    if state.pointer_raw is not None:
        (folder / state_store.PREVIOUS_NAME).write_bytes(state.pointer_raw)
    files = {}
    for path in folder.iterdir():
        raw = path.read_bytes()
        files[path.name] = {"bytes": len(raw), "sha256": _sha(raw)}
    pin = _save(folder / state_store.MANIFEST_NAME, {
        "contract": state_store.MANIFEST_CONTRACT, "seed_sha256": state.seed_sha256,
        "financial_import_allowed": False, "files": files,
    })
    return folder, pin


def _commit(private, state, bundle, lock):
    return state_store.commit_state(state, *bundle, lock=lock, evidence_root=private[1])


def test_initial_load_is_read_only_and_requires_exact_seed_pin(private):
    state = _load(private)
    root, evidence, seed, _ = private
    assert state.pointer_raw is None and state.pointer_sha256 is None
    assert state.credential_envelope_sha256 == "d" * 64
    assert state.requests[0]["checkpoint"]["last_covered_day"] == "2026-01-03"
    assert list(root.iterdir()) == [seed] and list(evidence.iterdir()) == []
    with pytest.raises(state_store.CollectionStateError, match="COLLECTION_SEED_PIN"):
        state_store.load_state(seed, "e" * 64, state_root=root, evidence_root=evidence)


@_WINDOWS_LOCK
def test_followup_round_commits_only_its_selected_scope_and_retains_previous_pointer(private):
    root, evidence, seed, _ = private
    data = json.loads(seed.read_bytes())
    snapshot_scope = {**data["requests"][0]["scope"], "resource": "toss.cash"}
    data["requests"].append({"scope": snapshot_scope, "checkpoint": None, "expected_checkpoint_sha256": None})
    private = root, evidence, seed, _save(seed, data)
    with state_store.collection_lock(state_root=root) as lock:
        initial = _load(private)
        _commit(private, initial, _bundle(private, initial, max_window_days=2), lock)
        first = _load(private)
        assert first.requests[0]["checkpoint"]["last_covered_day"] == "2026-01-05"
        scopes = frozenset({digest(first.requests[0]["scope"])})
        second = _bundle(private, first, name="run2", max_window_days=2, catchup_scopes=scopes)
        _commit(private, first, second, lock)
        latest = _load(private)
        assert latest.requests[0]["checkpoint"]["last_covered_day"] == "2026-01-07"
        assert latest.requests[1] == first.requests[1]
        assert (evidence / "run2" / state_store.PREVIOUS_NAME).read_bytes() == first.pointer_raw


@_WINDOWS_LOCK
def test_lock_cas_advances_complete_window_and_preserves_partial_and_old_pointer(private):
    initial = _load(private)
    root = private[0]
    with state_store.collection_lock(state_root=root) as lock:
        first = _bundle(private, initial)
        assert _commit(private, initial, first, lock)["run_folder"] == "run1"
        advanced = _load(private)
        assert advanced.requests[0]["checkpoint"]["last_covered_day"] == "2026-01-07"

        stale = _bundle(private, initial, name="stale")
        with pytest.raises(state_store.CollectionStateError, match="COLLECTION_POINTER_CAS"):
            _commit(private, initial, stale, lock)

        partial = _bundle(private, advanced, name="run2", status="PARTIAL", now=_NOW + timedelta(days=1))
        assert _commit(private, advanced, partial, lock)["run_folder"] == "run2"
        latest = _load(private)
        assert latest.requests == advanced.requests
        assert (partial[0] / state_store.PREVIOUS_NAME).read_bytes() == advanced.pointer_raw
        assert (first[0] / state_store.RESULT_NAME).is_file()
    assert not (root / "collection.lock").exists()


@_WINDOWS_LOCK
def test_detects_tampered_latest_evidence_without_falling_back_to_seed(private):
    initial = _load(private)
    with state_store.collection_lock(state_root=private[0]) as lock:
        bundle = _bundle(private, initial)
        _commit(private, initial, bundle, lock)
    (bundle[0] / "window_01.json").write_bytes(b"{}\n")
    with pytest.raises(state_store.CollectionStateError, match="COLLECTION_FILE"):
        _load(private)


@_WINDOWS_LOCK
def test_verified_bytes_do_not_authorize_misbound_window(private):
    initial = _load(private)
    with state_store.collection_lock(state_root=private[0]) as lock:
        bundle = _bundle(private, initial, misbind_window=True)
        with pytest.raises(state_store.CollectionStateError, match="COLLECTION_WINDOW_BINDING"):
            _commit(private, initial, bundle, lock)
    assert _load(private) == initial


@_WINDOWS_LOCK
def test_forged_advance_with_valid_manifest_and_checkpoint_pin_is_rejected(private):
    initial = _load(private)

    def jump(result):
        request = result["next_requests"][0]
        request["checkpoint"]["last_covered_day"] = "2026-01-08"
        request["expected_checkpoint_sha256"] = digest(request["checkpoint"])

    with state_store.collection_lock(state_root=private[0]) as lock:
        bundle = _bundle(private, initial, alter=jump)
        with pytest.raises(state_store.CollectionStateError, match="COLLECTION_ADVANCE_MISMATCH"):
            _commit(private, initial, bundle, lock)
    assert _load(private) == initial


@_WINDOWS_LOCK
def test_windows_lock_excludes_other_processes_and_recovers_after_forced_exit(private):
    root = private[0]
    child = """
import os
from pathlib import Path
import sys
import broker_collection_state as state_store

state_store._acl = lambda path: None
state_store._secure_new = lambda path, **kwargs: None
try:
    with state_store.collection_lock(state_root=Path(sys.argv[1])):
        os._exit(47)
except state_store.CollectionStateError as error:
    print(error)
    sys.exit(1)
"""
    command = [sys.executable, "-B", "-X", "utf8", "-c", child, str(root)]
    repo = Path(state_store.__file__).resolve().parent
    with state_store.collection_lock(state_root=root) as lock:
        contender = subprocess.run(command, cwd=repo, timeout=15, capture_output=True, text=True)
        assert contender.returncode == 1
        assert contender.stdout.strip() == "COLLECTION_LOCK_BUSY"
        assert lock.path.is_file()
        with pytest.raises(PermissionError):
            lock.path.unlink()

    stopped = subprocess.run(command, cwd=repo, timeout=15, capture_output=True, text=True)
    assert stopped.returncode == 47
    assert not lock.path.exists()
    with state_store.collection_lock(state_root=root):
        pass


@_WINDOWS_LOCK
def test_exclusive_lock_refuses_legacy_lock_and_rejects_linked_current_lock(private):
    root = private[0]
    legacy = root / "collection.lock"
    legacy.write_bytes(b"legacy owner")
    with pytest.raises(state_store.CollectionStateError, match="COLLECTION_LOCK_BUSY"):
        with state_store.collection_lock(state_root=root):
            pytest.fail("Legacy lock unexpectedly acquired")
    assert legacy.read_bytes() == b"legacy owner"
    legacy.unlink()

    alias = root / "lock-alias"
    with pytest.raises(state_store.CollectionStateError, match="COLLECTION_LOCK_CHANGED"):
        with state_store.collection_lock(state_root=root) as lock:
            os.link(lock.path, alias)
    assert not legacy.exists() and alias.exists()


def test_linked_seed_refused_even_with_correct_hash(private):
    root, _, seed, _ = private
    os.link(seed, root / "copy.json")
    with pytest.raises(state_store.CollectionStateError, match="COLLECTION_FILE_LINK"):
        _load(private)


@_WINDOWS_LOCK
def test_atomic_replace_failure_retains_previous_pointer_and_run_evidence(private, monkeypatch):
    initial = _load(private)

    def replace_failure(*args):
        raise OSError("PRIVATE_PATH_ERROR")

    with state_store.collection_lock(state_root=private[0]) as lock:
        first = _bundle(private, initial)
        _commit(private, initial, first, lock)
        advanced = _load(private)
        second = _bundle(private, advanced, name="run2", now=_NOW + timedelta(days=1))
        monkeypatch.setattr(state_store.os, "replace", replace_failure)
        with pytest.raises(state_store.CollectionStateError) as error:
            _commit(private, advanced, second, lock)
        assert "PRIVATE" not in str(error.value)
        assert _load(private) == advanced
        assert (second[0] / state_store.MANIFEST_NAME).is_file()
