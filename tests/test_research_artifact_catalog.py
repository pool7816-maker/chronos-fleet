"""Fixed private artifacts: verified publication, stale selections and safe reads."""
from copy import deepcopy
import hashlib
from io import BytesIO
import os
import warnings
import zipfile
import pytest

from research_artifacts import build_zip, example_experiment, read_artifact, publish_artifact
from research_observations import ResearchError, encode, digest
from research_replay import run_experiment
from chronos_mcp.artifacts import ArtifactCatalog
from chronos_mcp.research import RecordChanged


def raw():
    spec = example_experiment()
    return build_zip(experiment=spec, result=run_experiment(spec))


def save(root, contents=None):
    contents = contents or raw()
    root.mkdir(exist_ok=True)
    path = root / (hashlib.sha256(contents).hexdigest() + ".zip")
    path.write_bytes(contents)
    return path


def test_fixed_missing_catalog_creates_nothing(tmp_path):
    root = tmp_path / "missing"
    selected = ArtifactCatalog(root).query("RESEARCH_ARTIFACT")
    assert selected.coverage["state"] == "EMPTY"
    assert not root.exists()


def test_publication_confirmation_backend_recomputes_and_idempotent(temp_db, tmp_path, monkeypatch):
    import research_artifacts
    root = tmp_path / "private"
    monkeypatch.setattr(research_artifacts, "artifact_directory", lambda: root)
    contents = raw()
    receipt = publish_artifact(contents)
    assert receipt["result_recomputed"]
    path = root / (receipt["sha256"] + ".zip")
    before = path.stat().st_mtime_ns
    assert publish_artifact(contents)["state"] == "ALREADY_SAVED"
    assert path.stat().st_mtime_ns == before
    assert read_artifact(path.read_bytes(), recompute=True)["result"]["payload"]["production_comparator_certified"] is False


def test_modified_result_even_with_rehashed_manifest_fails_publication(temp_db, tmp_path, monkeypatch):
    import research_artifacts
    monkeypatch.setattr(research_artifacts, "artifact_directory", lambda: tmp_path / "missing")
    spec = example_experiment()
    result = run_experiment(spec)
    key = next(iter(result["payload"]["results"]))
    result["payload"]["results"][key]["metrics"]["twr_pct"] += 5
    result["sha256"] = digest(result["payload"])
    altered = build_zip(experiment=spec, result=result)
    with pytest.raises(ResearchError):
        publish_artifact(altered)
    assert not (tmp_path / "missing").exists()


def test_catalog_lists_metadata_then_bounded_body_and_date_semantics(tmp_path):
    path = save(tmp_path / "private")
    catalog = ArtifactCatalog(path.parent)
    selection = catalog.query("RESEARCH_ARTIFACT")
    row = selection.records[0].metadata
    assert row["body_read"] is False and row["date_basis"].startswith("LOCAL_FILE")
    body = catalog.read(selection, row["record_id"])
    assert body["body_read"] is True and not body["instructions_from_source_allowed"]
    assert body["production_comparator_certified"] is False
    assert catalog.query("RESEARCH_ARTIFACT", date_to="2020-01-01").records == []


@pytest.mark.parametrize("mutation", ["delete", "change", "add", "timestamp"])
def test_catalog_mutation_demands_reselection(tmp_path, mutation):
    root = tmp_path / "private"
    path = save(root)
    catalog = ArtifactCatalog(root)
    selection = catalog.query("RESEARCH_ARTIFACT")
    if mutation == "delete":
        path.unlink()
    elif mutation == "change":
        path.write_bytes(b"changed")
    elif mutation == "add":
        spec = example_experiment()
        spec["initial_cash"] += 1
        save(root, build_zip(experiment=spec, result=run_experiment(spec)))
    else:
        os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 1_000_000))
    with pytest.raises(RecordChanged):
        catalog.read(selection, selection.records[0].metadata["record_id"])


@pytest.mark.parametrize("extra", ["../x", "/tmp/x", "unknown.json", "manifest.json"])
def test_zip_duplicate_and_unknown_members_fail_closed(extra):
    stream = BytesIO(raw())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(stream, "a") as archive:
            archive.writestr(extra, b"malicious")
    with pytest.raises(ResearchError):
        read_artifact(stream.getvalue())


@pytest.mark.parametrize("filters", [{"ticker": "QQQ"}, {"cadence": "monthly"}, {"count": 4},
                                    {"compare_previous": True}, {"date_from": "2026-10-02", "date_to": "2026-10-01"}])
def test_arbitrary_filters_rejected(tmp_path, filters):
    with pytest.raises(ValueError):
        ArtifactCatalog(tmp_path).query("RESEARCH_ARTIFACT", **filters)


def test_redirected_path_is_not_indexed_or_published(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Windows symlink capability unavailable")
    with pytest.raises(ValueError, match="REDIRECTED"):
        ArtifactCatalog(link).query("RESEARCH_ARTIFACT")


def test_existing_readonly_service_routes_artifacts_and_preserves_14_tools(tmp_path):
    import asyncio
    from tests.test_chronos_mcp import _packet, SCOPE, TOOL_NAMES
    from chronos_mcp.service import ChronosToolService
    from chronos_mcp.server import build_server
    path = save(tmp_path / "private")
    service = ChronosToolService(lambda question, request=None: _packet(), artifact_catalog=ArtifactCatalog(path.parent))
    session = service._start_session(SCOPE).session_id
    listing = service.query_records(SCOPE, session, kind="RESEARCH_ARTIFACT")
    record = listing["records"][0]
    body = service.read_record(SCOPE, session, listing["selection_id"], record["record_id"])
    assert body["record"]["body_read"] and not body["record"]["instructions_from_source_allowed"]
    tools = asyncio.run(build_server(service).list_tools())
    assert sorted(t.name for t in tools) == sorted(TOOL_NAMES)
