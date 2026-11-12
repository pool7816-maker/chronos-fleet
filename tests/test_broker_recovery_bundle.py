"""Synthetic, pointer-bound broker evidence. No live source is used."""
import copy
import gzip
import hashlib
import json
import os
from pathlib import Path

import pytest

import broker_collection_state as collection
import broker_recovery_bundle as bundle
import broker_recovery_inventory as capture
import broker_rollforward_store as rollforward


def _raw(value):
    return json.dumps(value, sort_keys=True).encode("ascii")


def _sha(value):
    return hashlib.sha256(value).hexdigest()


def _permission_stub(path, *, directory=False):
    pass


_OPTIONS = {"acl_check": _permission_stub, "protect_path": _permission_stub}


@pytest.fixture
def inventory(tmp_path, monkeypatch):
    source = tmp_path / "source"
    files = []

    def add(logical, raw):
        path = source / logical
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        row = {"logical_path": logical, "source_path": path, "size": len(raw), "sha256": _sha(raw)}
        files.append(row)
        return {"bytes": row["size"], "sha256": row["sha256"]}

    seed = add("state/seed.json", _raw({"contract": collection.SEED_CONTRACT,
                                      "credential_envelope_sha256": "1" * 64, "requests": []}))["sha256"]
    archives = {}
    members = {"meritz_history": "partition_result.json", "toss_history": "history_result.json",
               "meritz_fx": "fx_result.json", "toss_fx": "fx_result.json"}
    for role, basename in capture.ARCHIVE_MANIFESTS.items():
        member = members[role]
        file_info = add(f"archives/{role}/{member}", _raw({"synthetic": role}))
        pin = add(f"archives/{role}/{basename}", _raw({"files": {member: file_info},
                                                      "financial_import_allowed": False}))["sha256"]
        archives[role] = {"sha256": pin, "folder": "D:/original-location-never-opened"}
    master = add("archives/meritz_stock_master/" + capture.STOCK_MASTER_NAME, b"synthetic master\n")
    archives["meritz_stock_master"] = {"sha256": master["sha256"], "folder": "D:/unavailable-origin"}
    config = add("state/rollforward-config.json", _raw({"contract": rollforward.CONFIG_CONTRACT,
        "from_day": "2021-11-09", "baseline_through": "2026-11-08", "archives": archives,
        "seed_sha256": seed}))["sha256"]

    previous = None
    for index in (1, 2):
        run = f"broker-collection-20261109-{index:012x}"
        prefix = "evidence/" + run + "/"
        result = {"seed_sha256": seed, "db_writes": False, "financial_import_allowed": False,
                  "prior_pointer_sha256": _sha(previous) if previous else None}
        items = {collection.RESULT_NAME: add(prefix + collection.RESULT_NAME, _raw(result))}
        if previous:
            items[collection.PREVIOUS_NAME] = add(prefix + collection.PREVIOUS_NAME, previous)
        manifest = add(prefix + collection.MANIFEST_NAME, _raw({"contract": collection.MANIFEST_CONTRACT,
            "seed_sha256": seed, "files": items, "financial_import_allowed": False}))
        previous = _raw({"seed_sha256": seed, "run_folder": run, "manifest_sha256": manifest["sha256"]})
    current = add("state/current.json", previous)["sha256"]
    generation_name = "rollforward-" + "b" * 32 + ".json.gz"
    generation = gzip.compress(_raw({"contract": rollforward.GENERATION_CONTRACT,
        "config_sha256": config, "financial_import_allowed": False, "collection_pointer_sha256": current}))
    add("state/" + generation_name, generation)
    review = add("state/rollforward-current.json", _raw({"generation": generation_name,
        "config_sha256": config, "sha256": _sha(generation)}))["sha256"]
    value = {"contract": capture.CONTRACT, "files": files, "run_count": 2,
             "seed_sha256": seed, "config_sha256": config,
             "collection_pointer_sha256": current, "review_pointer_sha256": review}

    def validate_heads(candidate, *, state_root):
        assert state_root == source / "state"
        for key, path in bundle._HEAD_PINS.items():
            if _sha((source / path).read_bytes()) != candidate[key]:
                raise capture.BrokerRecoveryInventoryError("BROKER_RECOVERY_HEAD_CHANGED")

    monkeypatch.setattr(capture, "verify_snapshot", validate_heads)
    return value


def _pack(inventory, path):
    plan = bundle.plan(inventory)
    return bundle.pack(inventory, path, expected_inventory_sha256=plan["inventory_sha256"], **_OPTIONS)


def test_roundtrip_is_portable_and_copies_only_bound_members(inventory, tmp_path):
    before = {str(row["source_path"]): row["source_path"].read_bytes() for row in inventory["files"]}
    target, restored = tmp_path / "bundle", tmp_path / "restored"
    result = _pack(inventory, target)
    assert result["file_count"] == len(inventory["files"]) and result["run_count"] == 2
    assert result["local_assets_verified"] and result["activated"] is False
    raw = (target / bundle.MANIFEST_NAME).read_bytes()
    assert str(tmp_path).encode() not in raw and b"source_path" not in raw
    pin = result["manifest_sha256"]
    assert bundle.verify(target, expected_manifest_sha256=pin) == result
    assert bundle.restore(target, restored, expected_manifest_sha256=pin, **_OPTIONS)["restored_to_new_directory"]
    assert bundle.verify(restored, expected_manifest_sha256=pin) == result
    assert all(Path(path).read_bytes() == raw for path, raw in before.items())
    with pytest.raises(bundle.BrokerRecoveryBundleError):
        bundle.restore(target, restored, expected_manifest_sha256=pin, **_OPTIONS)


def test_manifest_pin_and_extra_member_fail_closed(inventory, tmp_path):
    target = tmp_path / "bundle"
    pin = _pack(inventory, target)["manifest_sha256"]
    with pytest.raises(bundle.BrokerRecoveryBundleError, match="MANIFEST_PIN"):
        bundle.verify(target, expected_manifest_sha256="0" * 64)
    (target / "state" / "unexpected.json").write_bytes(b"unreviewed")
    with pytest.raises(bundle.BrokerRecoveryBundleError, match="TREE"):
        bundle.verify(target, expected_manifest_sha256=pin)


def test_plan_rejects_unrelated_and_traversal_members(inventory):
    for name in ("state/../seed.json", "state/credentials.json", "state/current.json:stream", "database/main.db"):
        altered = copy.deepcopy(inventory)
        altered["files"][0]["logical_path"] = name
        with pytest.raises(bundle.BrokerRecoveryBundleError, match="PLAN"):
            bundle.plan(altered)
    altered = copy.deepcopy(inventory)
    altered["files"].append(copy.deepcopy(altered["files"][0]))
    with pytest.raises(bundle.BrokerRecoveryBundleError, match="SOURCE"):
        bundle.plan(altered)


def test_modified_source_never_produces_manifest(inventory, tmp_path):
    pin = bundle.plan(inventory)["inventory_sha256"]
    source = next(row["source_path"] for row in inventory["files"] if row["logical_path"].endswith(".mst"))
    source.write_bytes(b"changed contents\n")
    target = tmp_path / "incomplete"
    with pytest.raises(bundle.BrokerRecoveryBundleError):
        bundle.pack(inventory, target, expected_inventory_sha256=pin, **_OPTIONS)
    assert target.is_dir() and not (target / bundle.MANIFEST_NAME).exists()


def test_changed_head_stops_before_output(inventory, tmp_path):
    pin = bundle.plan(inventory)["inventory_sha256"]
    current = next(row["source_path"] for row in inventory["files"] if row["logical_path"] == "state/current.json")
    current.write_bytes(b"new head")
    target = tmp_path / "no-output"
    with pytest.raises(bundle.BrokerRecoveryBundleError):
        bundle.pack(inventory, target, expected_inventory_sha256=pin, **_OPTIONS)
    assert not target.exists()


def test_missing_reachable_run_never_becomes_a_valid_bundle(inventory, tmp_path):
    inventory["files"] = [row for row in inventory["files"] if "000000000001" not in row["logical_path"]]
    target = tmp_path / "missing-run"
    with pytest.raises(bundle.BrokerRecoveryBundleError):
        _pack(inventory, target)
    assert not (target / bundle.MANIFEST_NAME).exists()


def test_hardlink_is_refused(inventory, tmp_path):
    pin = bundle.plan(inventory)["inventory_sha256"]
    source = next(row["source_path"] for row in inventory["files"] if row["logical_path"].endswith(".mst"))
    alias = tmp_path / "outside"
    os.link(source, alias)
    with pytest.raises(bundle.BrokerRecoveryBundleError, match="LINK"):
        bundle.pack(inventory, tmp_path / "hardlink", expected_inventory_sha256=pin, **_OPTIONS)


def test_existing_or_source_child_target_is_never_used(inventory, tmp_path):
    original_root = inventory["files"][0]["source_path"].parent
    with pytest.raises(bundle.BrokerRecoveryBundleError):
        _pack(inventory, original_root / "nested")
    assert not (original_root / "nested").exists()
    target = tmp_path / "existing"
    target.mkdir()
    marker = target / "untouched"
    marker.write_bytes(b"unchanged")
    with pytest.raises(bundle.BrokerRecoveryBundleError):
        _pack(inventory, target)
    assert marker.read_bytes() == b"unchanged"


def test_dangling_target_link_is_never_followed(inventory, tmp_path):
    missing, link = tmp_path / "missing", tmp_path / "link"
    try:
        link.symlink_to(missing, target_is_directory=True)
    except OSError:
        pytest.skip("Symbolic links unavailable in this test environment")
    with pytest.raises(bundle.BrokerRecoveryBundleError, match="TARGET_EXISTS"):
        _pack(inventory, link)
    assert link.is_symlink() and not missing.exists()


def _add_imports(inventory):
    from broker_review_store import INDEX_CONTRACT,MANIFEST_CONTRACT
    base=inventory['files'][0]['source_path'].parent.parent
    def add(name,value):
        raw=_raw(value);path=base/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        inventory['files'].append({'logical_path':name,'source_path':path,'size':len(raw),'sha256':_sha(raw)})
        return {'bytes':len(raw),'sha256':_sha(raw)}
    for broker in ('meritz','toss'):add(f'imports/{broker}/enrollment.json',{'synthetic':broker})
    attempt='d'*32;folder='original-reviewed-source'
    member=add(f'imports/review-source/{folder}/meritz_history.json',{'synthetic':'source'})
    manifest=add(f'imports/review-source/{folder}/review_manifest.json',{'contract':MANIFEST_CONTRACT,
        'attempt_id':attempt,'files':{'meritz_history.json':member}})
    start={'contract':INDEX_CONTRACT,'attempt_id':attempt,'started_at':'2026-11-09T01:00:00+00:00',
        'state':'RUNNING','source_folder':folder,'manifest_sha256':None}
    add(f'imports/review-index/{attempt}_started.json',start)
    add(f'imports/review-index/{attempt}_finished.json',{**start,'state':'FINISHED',
        'finished_at':'2026-11-09T01:01:00+00:00','manifest_sha256':manifest['sha256']})


def test_optional_imports_pack_as_one_closed_portable_source_chain(inventory,tmp_path):
    _add_imports(inventory)
    target=tmp_path/'with-imports';proof=_pack(inventory,target)
    assert proof['local_assets_verified'] and proof['activated'] is False
    assert bundle.verify(target,expected_manifest_sha256=proof['manifest_sha256'])==proof
    assert (target/'imports/toss/enrollment.json').is_file()


@pytest.mark.parametrize('part',['started','source','extra','orphan'])
def test_incomplete_or_orphan_imports_never_receive_a_recovery_manifest(inventory,tmp_path,part):
    _add_imports(inventory)
    if part=='extra':
        original=next(r for r in inventory['files'] if r['logical_path'].endswith('/meritz_history.json'))
        path=original['source_path'].with_name('unreferenced.json');path.write_bytes(b'{}')
        inventory['files'].append({'logical_path':original['logical_path'].replace('meritz_history','unreferenced'),
            'source_path':path,'size':2,'sha256':_sha(b'{}')})
    else:
        ending={'started':'_started.json','source':'/meritz_history.json','orphan':'imports/meritz/enrollment.json'}[part]
        inventory['files']=[r for r in inventory['files'] if not r['logical_path'].endswith(ending)]
    target=tmp_path/('incomplete-'+part)
    with pytest.raises(bundle.BrokerRecoveryBundleError):_pack(inventory,target)
    assert not (target/bundle.MANIFEST_NAME).exists()
