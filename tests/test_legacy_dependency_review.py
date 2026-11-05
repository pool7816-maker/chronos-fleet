"""Static evidence must expose uncertainty without executing inspected code."""
import hashlib
import json
from pathlib import Path

import pytest

import inspect_legacy_dependencies as cli
import legacy_dependency_review as review


def inspect(sources, targets=("old.py",)):
    return review.review_sources({name: value.encode() for name, value in sources.items()}, targets=targets)


def matching(report, *, source=None, target=None, kind=None):
    return [item for item in report["findings"]
            if (source is None or item["source"] == source)
            and (target is None or item.get("target") == target)
            and (kind is None or item["kind"] == kind)]


def test_static_local_relative_imports_include_package_initializers_without_execution():
    report = inspect({"pkg/__init__.py": "raise RuntimeError('MUST_NOT_EXECUTE')",
                      "pkg/old.py": "VALUE = 1", "pkg/entry.py": "from . import old\ndef local():\n    from .old import VALUE\n"},
                     ("pkg/old.py", "pkg/__init__.py"))
    imports = matching(report, source="pkg/entry.py", target="pkg/old.py", kind="STATIC_IMPORT")
    assert {item["scope"] for item in imports} == {"<module>", "local"}
    assert matching(report, source="pkg/entry.py", target="pkg/__init__.py", kind="STATIC_IMPORT")
    assert report["inspected_source_executed"] is False
    assert not any(target["safe_to_delete"] for target in report["targets"])


def test_dynamic_aliases_literal_and_unresolved_paths_are_separate_and_redacted():
    report = inspect({"old.py": "x=1", "entry.py":
        "import importlib as il\nfrom importlib import import_module as load\n"
        "il.import_module('old')\nload(secret_token)\n__import__('old')\n"
        "il.util.spec_from_file_location('x', secret_path)\nexec('DO_NOT_PRINT_THIS_SECRET')\n"})
    assert len(matching(report, target="old.py", kind="DYNAMIC_LITERAL_IMPORT_CANDIDATE")) == 2
    assert matching(report, kind="DYNAMIC_IMPORT_UNRESOLVED")
    assert matching(report, kind="DYNAMIC_FILE_LOADING_UNRESOLVED")
    assert matching(report, kind="CODE_EVALUATION_UNRESOLVED")
    assert "DO_NOT_PRINT_THIS_SECRET" not in json.dumps(report)
    assert "secret_token" not in json.dumps(report)


def test_dynamic_relative_import_uses_explicit_package_and_unknown_package_stays_unresolved():
    report = inspect({"pkg/__init__.py": "", "pkg/old.py": "x=1", "pkg/entry.py":
                      "from importlib import import_module as load\n"
                      "load('.old', __package__)\nload('.old', unknown_package)\n"}, ("pkg/old.py",))
    assert len(matching(report, target="pkg/old.py", kind="DYNAMIC_LITERAL_IMPORT_CANDIDATE")) == 1
    assert len(matching(report, kind="DYNAMIC_IMPORT_UNRESOLVED")) == 1


def test_string_cli_install_recovery_and_historical_references_do_not_prove_runtime_use():
    report = inspect({"old.py": "x=1", "setup_restore.ps1": "python old.py --dry-run\n",
                      "docs/HISTORY.md": "old.py legacy_v5\n", "entry.py": "name = 'old_other.py'\n"})
    hits = matching(report, source="setup_restore.ps1", target="old.py")
    assert hits and "SHELL_ENTRYPOINT_SOURCE" in hits[0]["source_categories"]
    assert "INSTALLATION_OR_SCHEDULING_SOURCE" in hits[0]["source_categories"]
    assert "RECOVERY_OR_ARCHIVE_SOURCE" in hits[0]["source_categories"]
    assert matching(report, source="docs/HISTORY.md", kind="LEGACY_POLICY_HISTORY_MARKER")
    assert not matching(report, source="entry.py", target="old.py")
    assert report["immediate_deletion_certifications"] == 0


def test_zero_references_missing_target_parse_errors_and_ambiguous_modules_are_not_deletion_proof():
    report = inspect({"old.py": "x=1", "old/__init__.py": "x=1", "broken.py": "wrong(\n"},
                     ("old.py", "absent.py"))
    assert report["ambiguous_module_names"] == ["old"]
    assert matching(report, source="broken.py", kind="PYTHON_PARSE_UNRESOLVED")
    assert all(item["review_state"] == "NO_REFERENCE_FOUND_IN_SELECTED_STATIC_SCOPE" for item in report["targets"])
    assert all(item["safe_to_delete"] is False for item in report["targets"])
    assert next(item for item in report["targets"] if item["path"] == "absent.py")["present_in_selected_source"] is False


def test_frozen_seeds_projection_follows_transitive_and_local_imports_without_provider_execution():
    report = inspect({"annex_runtime_registry.py": "raise RuntimeError('DO_NOT_RUN')\nSEEDS=('entry',)\n",
                      "entry.py": "def f():\n    import middle\n", "middle.py": "import old\n",
                      "old.py": "x=1"})
    projection = report["frozen_closure_projections"][0]
    assert set(projection["files_lf_sha256"]) == {"entry.py", "middle.py", "old.py"}
    assert projection["selected_target_members"] == ["old.py"]
    assert projection["runtime_or_old_capsule_verified"] is False
    changed = inspect({"annex_runtime_registry.py": "SEEDS=load_seeds()\n", "old.py": "x=1"})
    assert changed["frozen_closure_projections"][0]["status"] == "SEEDS_UNRESOLVED"
    overridden = inspect({"annex_runtime_registry.py": "SEEDS=('old',)\nSEEDS=unknown()\n", "old.py": "x=1"})
    assert overridden["frozen_closure_projections"][0]["status"] == "SEEDS_UNRESOLVED"


def manifest(files=None):
    payload = {"contract": "chronos.annex_runtime_manifest.v1", "files": files or {"old.py": "0" * 64}}
    value = {"payload": payload, "sha256": review.digest(payload)}
    raw = json.dumps(value).encode()
    return raw, hashlib.sha256(raw).hexdigest()


def test_selected_manifest_metadata_is_pinned_and_never_opens_members():
    raw, pin = manifest()
    report = review.review_sources({"old.py": b"x=1"}, targets=("old.py",), selected_manifests=[(raw, pin)])
    metadata = report["selected_manifest_metadata"][0]
    assert metadata["selected_target_members"] == ["old.py"]
    assert metadata["member_contents_opened"] is False
    assert metadata["bundle_verified"] is False
    with pytest.raises(review.DependencyReviewError, match="PIN"):
        review.review_sources({"old.py": b"x=1"}, targets=("old.py",), selected_manifests=[(raw, "f" * 64)])
    bad, bad_pin = manifest({"../old.py": "0" * 64})
    with pytest.raises(review.DependencyReviewError, match="SOURCE_PATH"):
        review.review_sources({"old.py": b"x=1"}, targets=("old.py",), selected_manifests=[(bad, bad_pin)])


def test_duplicate_manifest_keys_and_extra_payload_tampering_are_rejected():
    raw = b'{"payload": {}, "payload": {}, "sha256": "x"}'
    with pytest.raises(review.DependencyReviewError, match="DUPLICATE"):
        review.review_sources({"old.py": b"x=1"}, targets=("old.py",),
                              selected_manifests=[(raw, hashlib.sha256(raw).hexdigest())])
    raw, _ = manifest()
    raw = raw.replace(b'"old.py"', b'"new.py"')
    with pytest.raises(review.DependencyReviewError, match="SCHEMA"):
        review.review_sources({"old.py": b"x=1"}, targets=("old.py",),
                              selected_manifests=[(raw, hashlib.sha256(raw).hexdigest())])


@pytest.mark.parametrize("name", ["../old.py", "logs/old.py", "a\\old.py", "C:/old.py", "chronos.db", ".env"])
def test_source_paths_cannot_escape_or_select_private_storage(name):
    with pytest.raises(review.DependencyReviewError):
        review.review_sources({name: b"x=1"}, targets=("old.py",))


def test_count_bytes_nodes_and_findings_limits_fail_closed(monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(review, "MAX_TOTAL_BYTES", 1)
        with pytest.raises(review.DependencyReviewError, match="TOTAL_BYTES"):
            inspect({"old.py": "x=1"})
    with monkeypatch.context() as patch:
        patch.setattr(review, "MAX_AST_NODES", 1)
        with pytest.raises(review.DependencyReviewError, match="AST_NODE_COUNT"):
            inspect({"old.py": "x=1"})
    with monkeypatch.context() as patch:
        patch.setattr(review, "MAX_FINDINGS", 0)
        with pytest.raises(review.DependencyReviewError, match="FINDING_COUNT"):
            inspect({"old.py": "x=1", "entry.py": "import old"})


def test_source_identity_uses_bytes_and_not_mtime_or_prior_parse_cache():
    first = inspect({"old.py": "x=1\n", "entry.py": "import old\n"})
    second = inspect({"old.py": "x=2\n", "entry.py": "import old\n"})
    assert first["source_sha256"] != second["source_sha256"]
    assert first == inspect({"entry.py": "import old\n", "old.py": "x=1\n"})


def fake_git(root, args):
    if args == ["rev-parse", "--show-toplevel"]:
        return str(root).encode() + b"\n"
    if args == ["rev-parse", "HEAD"]:
        return b"a" * 40 + b"\n"
    assert args == ["ls-files", "-z", "--cached"]
    return b"old.py\0chronos.local.json\0chronos.db\0logs/ignored.py\0"


def test_cli_reads_only_selected_tracked_text_and_refuses_existing_output(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "old.py").write_text("raise RuntimeError('NO_EXECUTION')\n", encoding="utf-8")
    # Listed excluded paths need not even exist: no content is read from them.
    monkeypatch.setattr(cli, "_git", fake_git)
    output = tmp_path / "new-evidence"
    result = cli.run(root, output, targets=("old.py",))
    report = json.loads((output / "dependency_review.json").read_text(encoding="utf-8"))
    assert result["source_files"] == 1
    assert report["capture"]["excluded_files"] == 3
    assert report["capture"]["private_settings_opened"] is False
    before = (output / "dependency_review.json").read_bytes()
    with pytest.raises(review.DependencyReviewError, match="NEW_EXTERNAL"):
        cli.run(root, output, targets=("old.py",))
    assert (output / "dependency_review.json").read_bytes() == before


def test_cli_refuses_linked_sources_and_concurrent_changes(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    source = root / "old.py"
    source.write_text("x=1", encoding="utf-8")
    monkeypatch.setattr(cli, "_git", fake_git)
    original = cli.tracked_sources
    calls = []

    def changing(directory):
        result = original(directory)
        calls.append(True)
        if len(calls) == 1:
            source.write_text("x=2", encoding="utf-8")
        return result

    monkeypatch.setattr(cli, "tracked_sources", changing)
    output = tmp_path / "never-created"
    with pytest.raises(review.DependencyReviewError, match="SOURCE_CHANGED"):
        cli.run(root, output, targets=("old.py",))
    assert not output.exists()
    monkeypatch.setattr(cli, "tracked_sources", original)
    # A hard-linked source could alias an unselected private file.
    import os
    os.link(source, root / "alias.py")
    with pytest.raises(review.DependencyReviewError, match="HARD_LINKED"):
        cli.tracked_sources(root)


def test_cli_safe_errors_never_print_raw_os_errors_or_selected_content(tmp_path, monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise OSError("SECRET_TOKEN_DO_NOT_ECHO")
    monkeypatch.setattr(cli, "run", fail)
    assert cli.main(["--source-root", str(tmp_path), "--output-dir", str(tmp_path / "new")]) == 2
    output = capsys.readouterr().out
    assert "SECRET_TOKEN" not in output
    assert json.loads(output)["reason"] == "REVIEW_READ_FAILED"
