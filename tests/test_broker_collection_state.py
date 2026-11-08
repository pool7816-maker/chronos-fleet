"""CAS and protected evidence behavior using only synthetic local files."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os

import pytest

import broker_collection_state as state_store
import broker_review_store
from broker_collection_execution import execute_plan
from broker_collection_plan import CHECKPOINT
from research_observations import digest


_NOW = datetime(2026, 1, 8, 4, tzinfo=timezone.utc)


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
            misbind_window=False):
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

    result = execute_plan(state.requests, now=now, fetch=fetch, store=store)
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


def test_detects_tampered_latest_evidence_without_falling_back_to_seed(private):
    initial = _load(private)
    with state_store.collection_lock(state_root=private[0]) as lock:
        bundle = _bundle(private, initial)
        _commit(private, initial, bundle, lock)
    (bundle[0] / "window_01.json").write_bytes(b"{}\n")
    with pytest.raises(state_store.CollectionStateError, match="COLLECTION_FILE"):
        _load(private)


def test_verified_bytes_do_not_authorize_misbound_window(private):
    initial = _load(private)
    with state_store.collection_lock(state_root=private[0]) as lock:
        bundle = _bundle(private, initial, misbind_window=True)
        with pytest.raises(state_store.CollectionStateError, match="COLLECTION_WINDOW_BINDING"):
            _commit(private, initial, bundle, lock)
    assert _load(private) == initial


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


def test_exclusive_lock_never_removes_another_lock(private):
    root = private[0]
    with pytest.raises(state_store.CollectionStateError, match="COLLECTION_LOCK_CHANGED"):
        with state_store.collection_lock(state_root=root) as lock:
            with pytest.raises(state_store.CollectionStateError, match="COLLECTION_LOCK_BUSY"):
                with state_store.collection_lock(state_root=root):
                    pytest.fail("Nested collection lock unexpectedly acquired")
            lock.path.unlink()
            lock.path.write_bytes(b"other owner")
    assert (root / "collection.lock").read_bytes() == b"other owner"


def test_linked_seed_refused_even_with_correct_hash(private):
    root, _, seed, _ = private
    os.link(seed, root / "copy.json")
    with pytest.raises(state_store.CollectionStateError, match="COLLECTION_FILE_LINK"):
        _load(private)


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
