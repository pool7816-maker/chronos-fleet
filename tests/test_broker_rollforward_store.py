"""Atomic publication and read-only view behavior with isolated synthetic evidence."""
from datetime import datetime, timezone
import json
import os

import pytest

import broker_collection_state as collection
from broker_collection_plan import CHECKPOINT, HISTORY_DATE_BASIS
import broker_review_store
import broker_rollforward_baseline
import broker_rollforward_store as store
from broker_rollforward_views import load_fx_view, load_history_view
from research_observations import digest


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows collection lock")

FIRST, BASE_LAST, NEW_LAST = "2026-10-01", "2026-10-02", "2026-10-03"
NOW = datetime(2026, 10, 4, 3, tzinfo=timezone.utc)


def _window(scope, *, first=FIRST, last=BASE_LAST, at="2026-10-03T01:00:00+00:00", rows=None):
    return {"scope": scope, "date_basis": HISTORY_DATE_BASIS[scope["resource"]],
            "from_day": first, "to_day": last, "status": "COMPLETE", "observed_at": at,
            "evidence_ref": "e" * 64, "manifest_sha256": "f" * 64, "rows": rows or []}


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    state, evidence = tmp_path / "state", tmp_path / "evidence"
    state.mkdir()
    evidence.mkdir()
    monkeypatch.setattr(collection, "_acl", lambda *a, **k: None)
    monkeypatch.setattr(collection, "_secure_new", lambda *a, **k: None)
    monkeypatch.setattr(broker_review_store, "_acl", lambda *a, **k: None)
    monkeypatch.setattr(store, "_secure_new", lambda *a, **k: None)
    scopes = [{"resource": resource, "account_scope_sha256": "a" * 64, "source_sha256": "b" * 64}
              for resource in HISTORY_DATE_BASIS]
    checkpoints = [{"contract": CHECKPOINT, "scope": scope, "coverage_start": FIRST,
                    "last_covered_day": BASE_LAST, "evidence_sha256": "c" * 64,
                    "previous_checkpoint_sha256": None, "plan_sha256": None, "completion_sha256": None}
                   for scope in scopes]
    seed = store._json({"contract": collection.SEED_CONTRACT, "credential_envelope_sha256": "d" * 64,
                        "requests": [{"scope": scope, "checkpoint": checkpoint,
                                      "expected_checkpoint_sha256": digest(checkpoint)}
                                     for scope, checkpoint in zip(scopes, checkpoints)]})
    (state / "seed.json").write_bytes(seed)
    seed_sha = collection._hash(seed)
    config = store._json({"contract": store.CONFIG_CONTRACT, "seed_sha256": seed_sha, "from_day": FIRST,
                          "baseline_through": BASE_LAST, "archives": {
                              key: {"sha256": "c" * 64} for key in set(store._BASELINE_ARCHIVES.values())}})
    monkeypatch.setattr(broker_rollforward_baseline, "load_baseline", lambda *a, **k: {
        "windows": [_window(scope) for scope in scopes], "meritz_symbols": {}, "toss_closed_orders": []})
    source = {"windows": [], "seed_sha256": seed_sha, "current_pointer_sha256": None,
              "chain_limited": False, "reached_prior": True}
    monkeypatch.setattr(store, "load_daily_windows", lambda **kwargs: source)
    return state, evidence, seed_sha, config, scopes, source


def _activate(fixture):
    root, evidence, seed_sha, raw, _, _ = fixture
    with collection.collection_lock(state_root=root) as lock:
        result = store.activate_rollforward(raw, expected_config_sha256=collection._hash(raw),
            seed_sha256=seed_sha, lock=lock, state_root=root, evidence_root=evidence, now=NOW)
    assert result["status"] == "PUBLISHED"


def _update(fixture):
    root, evidence, seed_sha, _, _, _ = fixture
    with collection.collection_lock(state_root=root) as lock:
        return store.publish_rollforward(lock, seed_sha256=seed_sha, state_root=root,
                                         evidence_root=evidence, now=NOW)


def _advance(fixture):
    root, _, _, _, scopes, source = fixture
    raw = b"synthetic independent collection pointer"
    (root / collection.POINTER_NAME).write_bytes(raw)
    source["current_pointer_sha256"] = collection._hash(raw)
    source["windows"] = [_window(scope, first=NEW_LAST, last=NEW_LAST, at=NOW.isoformat()) for scope in scopes]


def test_activation_and_incremental_publish_keep_previous_generation(fixture):
    root, _, _, _, _, _ = fixture
    assert store.load_published(state_root=root) == (None, None, False)
    assert _update(fixture)["status"] == "NOT_CONFIGURED"
    _activate(fixture)
    _, first, current = store.load_published(state_root=root)
    assert current and first["merged"]["to_day"] == BASE_LAST
    assert _update(fixture)["status"] == "CURRENT"
    old_path = next(root.glob("rollforward-*.json.gz"))
    old_sha = collection._hash(old_path.read_bytes())

    _advance(fixture)
    assert store.load_published(state_root=root)[2] is False
    assert _update(fixture)["daily_windows"] == 5
    config, second, current = store.load_published(state_root=root)
    assert current and second["merged"]["to_day"] == NEW_LAST and len(second["merged"]["days"]) == 15
    assert len(list(root.glob("rollforward-*.json.gz"))) == 2
    assert collection._hash(old_path.read_bytes()) == old_sha
    fx = load_fx_view(config, second, current)
    history = load_history_view(config, second, current, load_ledger=lambda a, b: ([], {"trade_revision": 2}, []))
    assert fx["to_date"] == history["to_date"] == NEW_LAST
    assert fx["canonical_write"] is history["financial_import_allowed"] is False
    assert history["ledger_state"]["trade_revision"] == 2


def test_failed_publish_preserves_the_prior_readable_snapshot(fixture, monkeypatch):
    root, _, _, _, _, _ = fixture
    _activate(fixture)
    prior = (root / store.POINTER_NAME).read_bytes()
    _advance(fixture)

    def fail_replace(*args):
        raise OSError("synthetic interrupted publication")

    monkeypatch.setattr(store.os, "replace", fail_replace)
    with pytest.raises(OSError):
        _update(fixture)
    assert (root / store.POINTER_NAME).read_bytes() == prior
    _, generation, current = store.load_published(state_root=root)
    assert not current and generation["merged"]["to_day"] == BASE_LAST


def test_unverified_source_chain_or_generation_does_not_silently_replace(fixture):
    root, _, _, _, _, source = fixture
    _activate(fixture)
    _advance(fixture)
    source["chain_limited"] = True
    with pytest.raises(store.RollforwardError, match="ROLLFORWARD_SOURCE_CHAIN"):
        _update(fixture)
    pointer = json.loads((root / store.POINTER_NAME).read_bytes())
    (root / pointer["generation"]).write_bytes(b"tampered")
    with pytest.raises(store.RollforwardError, match="ROLLFORWARD_GENERATION_PIN"):
        store.load_published(state_root=root)
