"""The rehearsal must not turn a mistaken path into an operating writer."""
import json
from pathlib import Path

import pytest

import rehearse_platform_records as rehearsal
import server_backup


@pytest.fixture
def bundle(temp_db, tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    server_backup._copy_new(temp_db.path, source / "chronos.db")
    directory = tmp_path / "backups"
    manifest = server_backup.create_backup(source / "chronos.db", directory)
    return manifest


def test_default_plan_verifies_but_creates_no_fixture(bundle, tmp_path):
    destination = tmp_path / "new-fixture"
    original = bundle.read_bytes()
    result = rehearsal.plan(bundle, destination)
    assert result["writes"] is False and result["production_activation"] is False
    assert result["cloud_evidence"] == "SIMULATED_LOCAL_FIXTURE_ONLY"
    assert bundle.read_bytes() == original and not destination.exists()


@pytest.mark.parametrize("location", ["existing", "in-backups", "in-code", "in-source"])
def test_rejects_existing_or_operating_adjacent_storage(bundle, tmp_path, monkeypatch, location):
    root = tmp_path / "code"
    root.mkdir()
    monkeypatch.setattr(rehearsal, "ROOT", root)
    destination = {"existing": root, "in-backups": bundle.parent / "fixture",
                   "in-code": root / "fixture", "in-source": tmp_path / "source" / "fixture"}[location]
    with pytest.raises(ValueError):
        rehearsal.plan(bundle, destination)
    assert not (destination / "rehearsal.json").exists()


def test_invalid_backup_cannot_create_destination(bundle, tmp_path):
    value = json.loads(bundle.read_text(encoding="utf-8"))
    value["database_sha256"] = "0" * 64
    bundle.write_text(json.dumps(value), encoding="utf-8")
    destination = tmp_path / "new-fixture"
    with pytest.raises(server_backup.BackupError):
        rehearsal.prepare(bundle, destination)
    assert not destination.exists()


def test_worker_rejects_the_real_checkout_even_with_fake_marker(tmp_path):
    marker = tmp_path / "rehearsal.json"
    marker.write_text(json.dumps({"contract": rehearsal.CONTRACT, "fixture_profile_only": True,
        "production_activation": False, "app_root": str(rehearsal.ROOT)}), encoding="utf-8")
    with pytest.raises(ValueError, match="newly prepared"):
        rehearsal.serve(marker)


def test_relative_paths_cannot_choose_a_different_cwd():
    with pytest.raises(ValueError, match="absolute"):
        rehearsal.plain_path(Path("data/chronos.db"))


def test_new_evidence_is_never_overwritten(tmp_path):
    proof = tmp_path / "proof.json"
    rehearsal.save_new(proof, {"first": True})
    with pytest.raises(FileExistsError):
        rehearsal.save_new(proof, {"first": False})
    assert json.loads(proof.read_text()) == {"first": True}
