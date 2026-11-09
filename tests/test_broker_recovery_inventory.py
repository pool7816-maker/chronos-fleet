"""Recovery closure, permission boundaries and snapshot-race checks."""
import gzip

import pytest

import broker_collection_state as collection
from broker_collection_plan import CHECKPOINT, HISTORY_DATE_BASIS
import broker_recovery_inventory as inventory
import broker_review_store
import broker_rollforward_baseline as baseline
from broker_rollforward_merge import CONTRACT as MERGE_CONTRACT
import broker_rollforward_store as review
from research_observations import digest


FIRST = "2021-11-08"
THROUGH = "2026-11-07"
RUN_PREFIX = "broker-collection-20261109-"


def _sha(raw):
    return collection._hash(raw)


def _json(path, data):
    raw = review._json(data)
    path.write_bytes(raw)
    return raw


class Snapshot:
    def __init__(self, root):
        self.state = root / "state"
        self.evidence = root / "evidence"
        self.archives = root / "archives"
        for path in (self.state, self.evidence, self.archives):
            path.mkdir()

        sources = {}
        for role, name in inventory.ARCHIVE_MANIFESTS.items():
            folder = self.archives / role
            folder.mkdir()
            member = {"meritz_history": "partition_result.json", "toss_history": "history_result.json"}.get(role, "fx_result.json")
            raw = _json(folder / member, {"synthetic": True})
            manifest = _json(folder / name, {"files": {member: {"bytes": len(raw), "sha256": _sha(raw)}}})
            sources[role] = {"folder": str(folder), "sha256": _sha(manifest), "account_scope_sha256": "a" * 64}
        folder = self.archives / "master"
        folder.mkdir()
        master = b"synthetic stock master"
        (folder / inventory.STOCK_MASTER_NAME).write_bytes(master)
        (folder / "unrelated-private.txt").write_bytes(b"exclude")
        sources["meritz_stock_master"] = {"folder": str(folder), "sha256": _sha(master)}

        self.scopes = [{"resource": resource, "account_scope_sha256": "a" * 64, "source_sha256": "b" * 64}
                       for resource in HISTORY_DATE_BASIS]
        self.requests = []
        for scope in self.scopes:
            checkpoint = {"contract": CHECKPOINT, "scope": scope, "coverage_start": FIRST,
                          "last_covered_day": THROUGH, "evidence_sha256": sources[review._BASELINE_ARCHIVES[scope["resource"]]]["sha256"],
                          "previous_checkpoint_sha256": None, "plan_sha256": None, "completion_sha256": None}
            self.requests.append({"scope": scope, "checkpoint": checkpoint, "expected_checkpoint_sha256": digest(checkpoint)})
        self.seed_sha = _sha(_json(self.state / "seed.json", {"contract": collection.SEED_CONTRACT,
                            "credential_envelope_sha256": "c" * 64, "requests": self.requests}))
        self.config_sha = _sha(_json(self.state / review.CONFIG_NAME, {"contract": review.CONFIG_CONTRACT,
                            "seed_sha256": self.seed_sha, "from_day": FIRST, "baseline_through": THROUGH,
                            "archives": sources}))
        self.prior = self.run("1")
        self.current = self.run("2", previous=self.prior)
        self.publish(self.current)
        (self.state / "broker-dpapi.json").write_bytes(b"exclude")
        (self.state / ("rollforward-" + "e" * 32 + ".json.gz")).write_bytes(b"exclude")
        (self.evidence / (RUN_PREFIX + "0" * 12)).mkdir()

    def run(self, run_number, *, previous=None, extra=None):
        folder = self.evidence / (RUN_PREFIX + run_number * 12)
        folder.mkdir()
        raw = _json(folder / collection.RESULT_NAME, {"seed_sha256": self.seed_sha,
                    "financial_import_allowed": False, "db_writes": False,
                    "prior_pointer_sha256": None if previous is None else _sha(previous),
                    "next_requests": self.requests})
        members = {collection.RESULT_NAME: raw}
        if previous is not None:
            (folder / collection.PREVIOUS_NAME).write_bytes(previous)
            members[collection.PREVIOUS_NAME] = previous
        if extra is not None:
            (folder / extra).write_bytes(b"blocked")
            members[extra] = b"blocked"
        manifest = _json(folder / collection.MANIFEST_NAME, {"contract": collection.MANIFEST_CONTRACT,
                        "seed_sha256": self.seed_sha, "financial_import_allowed": False,
                        "files": {name: {"bytes": len(value), "sha256": _sha(value)}
                                  for name, value in members.items()}})
        return review._json({"seed_sha256": self.seed_sha, "run_folder": folder.name, "manifest_sha256": _sha(manifest)})

    def publish(self, pointer):
        (self.state / collection.POINTER_NAME).write_bytes(pointer)
        filename = "rollforward-" + "d" * 32 + ".json.gz"
        raw = gzip.compress(review._json({"contract": review.GENERATION_CONTRACT,
                    "config_sha256": self.config_sha, "financial_import_allowed": False,
                    "collection_pointer_sha256": _sha(pointer), "merged": {
                        "contract": MERGE_CONTRACT, "from_day": FIRST, "to_day": "2026-11-08", "scopes": self.scopes}}))
        (self.state / filename).write_bytes(raw)
        _json(self.state / review.POINTER_NAME, {"generation": filename, "sha256": _sha(raw),
                                               "config_sha256": self.config_sha})

    def capture(self):
        return inventory.capture_inventory(expected_seed_sha256=self.seed_sha, expected_config_sha256=self.config_sha,
                                           state_root=self.state, evidence_root=self.evidence)


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    instance = Snapshot(tmp_path)
    monkeypatch.setattr(collection, "_acl", lambda path: None)
    monkeypatch.setattr(broker_review_store, "_acl", lambda path, **kwargs: None)
    monkeypatch.setattr(baseline, "OUTPUT_ROOT", instance.archives)
    # Source-specific baseline semantic verification has independent tests.
    monkeypatch.setattr(baseline, "load_baseline", lambda *args, **kwargs: None)
    return instance


def test_capture_only_traverses_pinned_chain_and_selected_baseline_files(snapshot):
    result = snapshot.capture()
    inventory.verify_snapshot(result, state_root=snapshot.state)
    assert result["run_count"] == 2
    assert result["contract"] == inventory.CONTRACT
    rows = result["files"]
    names = [row["logical_path"] for row in rows]
    assert len(names) == len(set(names)) == 19
    assert names == sorted(names)
    assert all(inventory.validate_logical_path(name) == name for name in names)
    assert all(row["size"] == row["source_path"].stat().st_size for row in rows)
    assert f"archives/meritz_stock_master/{inventory.STOCK_MASTER_NAME}" in names
    assert f"evidence/{RUN_PREFIX + '2' * 12}/previous_pointer.json" in names


def test_stale_publication_cannot_be_captured(snapshot):
    (snapshot.state / collection.POINTER_NAME).write_bytes(snapshot.prior)
    with pytest.raises(inventory.BrokerRecoveryInventoryError, match="BROKER_RECOVERY_PUBLICATION_STALE"):
        snapshot.capture()


def test_rejects_pointer_changed_during_traversal(snapshot, monkeypatch):
    def replace_collection_head(*args, **kwargs):
        (snapshot.state / collection.POINTER_NAME).write_bytes(snapshot.prior)

    monkeypatch.setattr(baseline, "load_baseline", replace_collection_head)
    with pytest.raises(inventory.BrokerRecoveryInventoryError, match="BROKER_RECOVERY_HEAD_CHANGED"):
        snapshot.capture()


def test_verify_snapshot_detects_later_head_change(snapshot):
    captured = snapshot.capture()
    (snapshot.state / collection.POINTER_NAME).write_bytes(snapshot.prior)
    with pytest.raises(inventory.BrokerRecoveryInventoryError, match="BROKER_RECOVERY_HEAD_CHANGED"):
        inventory.verify_snapshot(captured, state_root=snapshot.state)


def test_manifest_pin_cannot_expand_recovery_to_unrecognized_file(snapshot):
    pointer = snapshot.run("3", previous=snapshot.current, extra="credential.json")
    snapshot.publish(pointer)
    with pytest.raises(inventory.BrokerRecoveryInventoryError, match="BROKER_RECOVERY_LOGICAL_PATH"):
        snapshot.capture()


def test_manifest_member_bytes_are_verified(snapshot):
    member = snapshot.evidence / (RUN_PREFIX + "1" * 12) / collection.RESULT_NAME
    member.write_bytes(b"tampered")
    with pytest.raises(inventory.BrokerRecoveryInventoryError, match="BROKER_RECOVERY_INVENTORY_UNAVAILABLE"):
        snapshot.capture()


def test_chain_cap_refuses_partial_inventory(snapshot, monkeypatch):
    monkeypatch.setattr(inventory, "MAX_RUNS", 1)
    with pytest.raises(inventory.BrokerRecoveryInventoryError, match="BROKER_RECOVERY_CHAIN"):
        snapshot.capture()


@pytest.mark.parametrize("name", [
    "/state/seed.json", "state/../seed.json", "state/broker-dpapi.json", "state/Seed.json", "state/seed.json:stream",
    "archives/meritz_fx/toss_get_001.json", "archives/meritz_stock_master/secret.json", "archives/../fx_manifest.json",
    f"evidence/{RUN_PREFIX + '1' * 12}/credential.json", f"evidence/{RUN_PREFIX + '1' * 12}/window_01.json/extra",
    r"state\seed.json",
])
def test_only_specific_posix_names_are_exportable(name):
    with pytest.raises(inventory.BrokerRecoveryInventoryError, match="BROKER_RECOVERY_LOGICAL_PATH"):
        inventory.validate_logical_path(name)
