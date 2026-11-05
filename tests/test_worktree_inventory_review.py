"""Disposable Git repositories only; never inspect the installed main checkout."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

import inspect_worktree_inventory as cli
import worktree_inventory_review as review


def git(root, *args):
    return subprocess.run(["git", "-c", f"safe.directory={root.as_posix()}", "-C", str(root), *args],
                          capture_output=True, check=True).stdout


@pytest.fixture
def repositories(tmp_path):
    main = tmp_path / "main"
    base = tmp_path / "worktrees"
    main.mkdir()
    base.mkdir()
    git(main, "init", "--initial-branch=master")
    git(main, "config", "user.name", "Disposable Fixture")
    git(main, "config", "user.email", "fixture@example.invalid")
    (main / ".gitignore").write_text("chronos.local.json\nchronos.server.local.json\n", encoding="utf-8")
    (main / "payload.txt").write_text("synthetic\n", encoding="utf-8")
    git(main, "add", ".")
    git(main, "commit", "-m", "synthetic base")
    for branch in ("merged", "ahead"):
        git(main, "worktree", "add", "-b", branch, str(base / branch))
    (base / "ahead" / "payload.txt").write_text("synthetic next\n", encoding="utf-8")
    git(base / "ahead", "add", ".")
    git(base / "ahead", "commit", "-m", "synthetic next")
    return main, base


def test_z_worktree_parser_preserves_registration_flags_without_reason_text():
    raw = (b"worktree /synthetic/main\0HEAD " + b"a" * 40 + b"\0branch refs/heads/master\0\0"
           b"worktree /synthetic/missing\0HEAD " + b"b" * 40 + b"\0detached\0locked PRIVATE_REASON\0prunable PRIVATE_PATH\0\0")
    result = review.parse_worktrees(raw)
    assert len(result) == 2 and result[1]["registered_locked"] and result[1]["registered_prunable"]
    assert "PRIVATE_REASON" not in json.dumps(result) and "PRIVATE_PATH" not in json.dumps(result)


@pytest.mark.parametrize("raw", [b"", b"worktree /x\n", b"worktree /x\0HEAD bad\0detached\0\0",
                               b"worktree /x\0HEAD " + b"a" * 40 + b"\0detached\0branch refs/heads/x\0\0"])
def test_invalid_or_ambiguous_worktree_metadata_fail_closed(raw):
    with pytest.raises(review.InventoryError):
        review.parse_worktrees(raw)


def test_status_parser_handles_rename_pairs_unmerged_and_untracked_without_names():
    raw = b"R  PRIVATE_NEW\0PRIVATE_OLD\0UU conflict.txt\0?? PRIVATE_UNTRACKED\0"
    result = review.parse_status(raw)
    assert result["entries"] == 3 and result["tracked_changes"] == 2 and result["untracked_entries"] == 1
    assert "PRIVATE" not in json.dumps(result) and not result["clean_in_observed_scope"]
    assert review.parse_status(b"")["clean_in_observed_scope"]
    with pytest.raises(review.InventoryError, match="RENAME"):
        review.parse_status(b"R  missing_pair\0")


def test_metadata_count_and_capture_limits(monkeypatch):
    monkeypatch.setattr(review, "MAX_STATUS_ENTRIES", 1)
    with pytest.raises(review.InventoryError, match="COUNT"):
        review.parse_status(b"?? one\0?? two\0")
    monkeypatch.setattr(review, "MAX_BRANCHES", 1)
    with pytest.raises(review.InventoryError, match="COUNT"):
        review.parse_branches(b"refs/heads/a\0" + b"a" * 40 + b"\nrefs/heads/b\0" + b"b" * 40 + b"\n")


def test_actual_fixture_inventory_tracks_ancestry_without_config_reads_or_index_writes(repositories):
    main, base = repositories
    private = main / "chronos.local.json"
    private.write_text("NOT_JSON_PRIVATE_CONFIG_DO_NOT_READ", encoding="utf-8")
    (base / "merged" / "PRIVATE_UNTRACKED_FILE.txt").write_text("synthetic", encoding="utf-8")
    index = main / ".git" / "index"
    before = (index.read_bytes(), index.stat().st_mtime_ns)
    report = review.inventory(main, base)
    assert report["result"] == "COMPLETE_METADATA_REVIEW"
    assert report["stable_registration_heads_and_branch_refs"]
    assert before == (index.read_bytes(), index.stat().st_mtime_ns)
    assert report["local_branches"]["refs/heads/merged"]["ancestor_of_master"]
    assert not report["local_branches"]["refs/heads/ahead"]["ancestor_of_master"]
    assert report["local_branches"]["refs/heads/ahead"]["contains_master"]
    assert report["worktrees"][0]["private_settings_presence"]["chronos.local.json"] == "PRESENT"
    assert "NOT_JSON_PRIVATE_CONFIG" not in json.dumps(report)
    assert "PRIVATE_UNTRACKED_FILE" not in json.dumps(report)
    assert all(item["safe_to_delete"] is False for item in report["worktrees"])
    assert review.summary(report)["immediate_deletion_certifications"] == 0


def test_missing_registered_worktree_is_partial_and_not_deletion_safe(repositories, monkeypatch):
    main, base = repositories
    original = review.presence
    missing = base / "merged"
    monkeypatch.setattr(review, "presence", lambda path: "ABSENT" if Path(path) == missing else original(path))
    report = review.inventory(main, base)
    assert report["result"] == "PARTIAL_METADATA_REVIEW"
    assert any(item["review_state"] == "WORKTREE_MISSING" for item in report["worktrees"])
    assert report["immediate_deletion_certifications"] == 0


def test_registered_path_outside_allowlist_and_locks_never_produce_clean_conclusions(repositories, tmp_path, monkeypatch):
    main, base = repositories
    outside = tmp_path / "outside"
    git(main, "worktree", "add", "-b", "outside", str(outside))
    original_plain_path = review.plain_path

    def refuse_outside_metadata(path):
        assert Path(path) != outside, "outside registration must be rejected before any lstat"
        return original_plain_path(path)

    monkeypatch.setattr(review, "plain_path", refuse_outside_metadata)
    (main / ".git" / "index.lock").write_bytes(b"")
    report = review.inventory(main, base)
    assert report["result"] == "PARTIAL_METADATA_REVIEW"
    states = {item["review_state"] for item in report["worktrees"]}
    assert "REGISTERED_PATH_OUTSIDE_ALLOWLIST" in states and "GIT_LOCK_PRESENT_OR_UNKNOWN" in states
    assert all(not item.get("status", {}).get("clean_in_observed_scope", False)
               for item in report["worktrees"] if item["review_state"] != "REVIEWED_METADATA_ONLY")


def test_redirected_git_metadata_location_is_rejected_before_lstat(tmp_path, monkeypatch):
    main, outside = tmp_path / "main", tmp_path / "unselected-private-repo"
    common = main / ".git"
    class FakeReader:
        def read(self, root, args):
            return 0, (str(main) + "\n" + str(outside) + "\n" + str(outside) + "\n").encode()

    def no_metadata_access(path):
        raise AssertionError("redirect must be rejected lexically without lstat")

    monkeypatch.setattr(review, "plain_path", no_metadata_access)
    with pytest.raises(review.InventoryError, match="GIT_LOCATION_REDIRECTED"):
        review._identity(FakeReader(), main, common)


def test_concurrent_branch_change_invalidates_boundary(repositories):
    main, base = repositories
    class ChangingReader(review.GitReader):
        changed = False
        def read(self, root, args, **kwargs):
            result = super().read(root, args, **kwargs)
            if args[0] == "status" and not self.changed:
                self.changed = True
                git(main, "branch", "concurrent-new-ref")
            return result
    report = review.inventory(main, base, reader=ChangingReader())
    assert not report["stable_registration_heads_and_branch_refs"]
    assert "REGISTRATION_OR_BRANCH_STATE_CHANGED" in report["failures"]
    assert report["result"] == "BLOCKED_UNSTABLE_OR_INCOMPLETE_BOUNDARY"


def test_head_branch_mismatch_and_git_location_redirection_fail_closed(repositories):
    main, base = repositories
    class RedirectedReader(review.GitReader):
        def read(self, root, args, **kwargs):
            result = super().read(root, args, **kwargs)
            if Path(root) == base / "merged" and args[:2] == ["rev-parse", "--path-format=absolute"]:
                lines = result[1].splitlines()
                lines[2] = str(base / "unexpected-private-repo").encode()
                return 0, b"\n".join(lines) + b"\n"
            return result
    report = review.inventory(main, base, reader=RedirectedReader())
    assert any(item["review_state"] == "GIT_LOCATION_REDIRECTED" for item in report["worktrees"])
    assert report["result"] == "PARTIAL_METADATA_REVIEW"


def test_plain_paths_reject_parent_escape_and_redirect_metadata(tmp_path, monkeypatch):
    with pytest.raises(review.InventoryError, match="ABSOLUTE"):
        review.plain_path(tmp_path / ".." / "other")
    monkeypatch.setattr(Path, "is_junction", lambda self: self == tmp_path, raising=False)
    with pytest.raises(review.InventoryError, match="REDIRECTED"):
        review.plain_path(tmp_path)


def test_command_timeout_output_limit_and_environment_guards(tmp_path, monkeypatch):
    actual = subprocess.Popen
    seen = []
    def helper(command, **kwargs):
        seen.append((command, kwargs["env"]))
        script = "pass" if "config" in command else "import time; time.sleep(2)"
        return actual([sys.executable, "-c", script], **kwargs)
    monkeypatch.setattr(subprocess, "Popen", helper)
    reader = review.GitReader(command_seconds=0.05)
    with pytest.raises(review.InventoryError, match="TIMEOUT"):
        reader.read(tmp_path, review.STATUS_ARGS)
    command, environment = seen[-1]
    assert "--no-optional-locks" in command and "core.fsmonitor=false" in command
    assert environment["GIT_OPTIONAL_LOCKS"] == "0" and environment["GIT_TERMINAL_PROMPT"] == "0"
    assert environment["GIT_NO_LAZY_FETCH"] == "1" and environment["LC_ALL"] == "C"
    monkeypatch.setattr(review, "MAX_GIT_BYTES", 32)
    def large(command, **kwargs):
        script = "pass" if "config" in command else "print('PRIVATE_SECRET' * 1000)"
        return actual([sys.executable, "-c", script], **kwargs)
    monkeypatch.setattr(subprocess, "Popen", large)
    reader = review.GitReader()
    with pytest.raises(review.InventoryError, match="OUTPUT_LIMIT"):
        reader.read(tmp_path, review.STATUS_ARGS)
    assert "PRIVATE_SECRET" not in json.dumps(reader.commands)
    def permission(command, **kwargs):
        script = "pass" if "config" in command else "import sys; sys.stderr.write('Permission denied PRIVATE'); sys.exit(128)"
        return actual([sys.executable, "-c", script], **kwargs)
    monkeypatch.setattr(subprocess, "Popen", permission)
    reader = review.GitReader()
    with pytest.raises(review.InventoryError, match="GIT_PERMISSION_DENIED"):
        reader.read(tmp_path, review.STATUS_ARGS)
    assert "PRIVATE" not in json.dumps(reader.commands)
    reader.deadline = time.monotonic() - 1
    with pytest.raises(review.InventoryError, match="TOTAL_BUDGET"):
        reader.read(tmp_path, review.STATUS_ARGS)


@pytest.mark.parametrize("args", [["checkout", "master"], ["fetch"], ["update-ref", "refs/heads/master", "0" * 40],
                                  ["worktree", "prune"], ["status", "--ignored"], ["merge-base", "--is-ancestor", "HEAD", "master"]])
def test_public_reader_rejects_mutations_remote_or_unbounded_argument_variants(tmp_path, args):
    with pytest.raises(review.InventoryError, match="REJECTED"):
        review.GitReader().read(tmp_path, args)


def test_cli_existing_output_and_wrong_root_are_rejected_without_inspection(tmp_path, monkeypatch):
    main = tmp_path / "main"
    base = tmp_path / "base"
    main.mkdir()
    base.mkdir()
    monkeypatch.setattr(cli, "SOURCE_ROOT", main)
    monkeypatch.setattr(cli, "WORKTREE_BASE", base)
    with pytest.raises(review.InventoryError, match="FIXED_MAIN"):
        cli.run(base, tmp_path / "new")
    output = tmp_path / "existing"
    output.mkdir()
    with pytest.raises(review.InventoryError, match="NEW_EXTERNAL"):
        cli.run(main, output)


def test_cli_only_aggregate_output_no_error_body_or_filenames(tmp_path, monkeypatch, capsys):
    def denied(*args):
        raise OSError("PRIVATE_CONFIG_NAME_OR_ERROR_BODY")
    monkeypatch.setattr(cli, "run", denied)
    assert cli.main(["--source-root", str(tmp_path), "--output-dir", str(tmp_path / "new")]) == 2
    output = capsys.readouterr().out
    assert "PRIVATE_CONFIG" not in output
    assert json.loads(output)["reason"] == "INVENTORY_IO_FAILED"


@pytest.mark.parametrize("scope,key", [("--local", "filter.audit.clean"), ("--local", "filter.audit.process"),
                                       ("--local", "include.path"), ("--local", "includeIf.gitdir:*.path"),
                                       ("--local", "core.attributesFile"), ("--local", "diff.audit.textconv"),
                                       ("--worktree", "filter.audit.clean")])
def test_status_refuses_local_and_worktree_external_execution_or_include_metadata(repositories, tmp_path, scope, key):
    main, base = repositories
    marker = tmp_path / "FILTER_EXECUTED"
    if scope == "--worktree":
        git(main, "config", "extensions.worktreeConfig", "true")
    # The command value must not run, or appear in any diagnostic output.
    command = f'echo PRIVATE_FILTER_COMMAND > "{marker.as_posix()}"'
    value = str(tmp_path / "unselected-missing.config") if key.casefold().startswith("include") else command
    git(main, "config", scope, key, value)
    (main / ".gitattributes").write_text("*.txt filter=audit\n", encoding="utf-8")
    (main / "payload.txt").write_text("modified synthetic file\n", encoding="utf-8")
    reader = review.GitReader()
    with pytest.raises(review.InventoryError, match="STATUS_UNSAFE_CONFIG_METADATA"):
        reader.read(main, review.STATUS_ARGS)
    assert not marker.exists()
    assert all(item["operation"] != "status" for item in reader.commands)
    assert "PRIVATE_FILTER_COMMAND" not in json.dumps(reader.commands)


def test_ambient_global_attributes_filters_and_git_overrides_are_not_inherited(repositories, tmp_path, monkeypatch):
    main, base = repositories
    marker = tmp_path / "AMBIENT_FILTER_EXECUTED"
    external = tmp_path / "global.gitconfig"
    external.write_text('[filter "audit"]\n clean = echo PRIVATE_AMBIENT > "' + marker.as_posix() + '"\n', encoding="utf-8")
    (main / ".gitattributes").write_text("*.txt filter=audit\n", encoding="utf-8")
    (main / "payload.txt").write_text("changed synthetic\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(external))
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "unselected-private-repo"))
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "filter.audit.clean")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "echo PRIVATE_AMBIENT")
    reader = review.GitReader()
    _, raw = reader.read(main, review.STATUS_ARGS)
    # Suppressed global autocrlf/attributes may conservatively expose more
    # differences than the user's ordinary configured Git status.
    assert review.parse_status(raw)["tracked_changes"] >= 1
    assert not marker.exists()
    assert "PRIVATE_AMBIENT" not in json.dumps(reader.commands)


@pytest.mark.parametrize("which", ["main", "merged"])
def test_enabled_worktree_config_without_a_file_is_an_empty_scope(repositories, which):
    main, base = repositories
    path = main if which == "main" else base / "merged"
    before = review.parse_status(review.GitReader().read(path, review.STATUS_ARGS)[1])
    git(main, "config", "extensions.worktreeConfig", "true")
    reader = review.GitReader()
    code, raw = reader.read(path, review.STATUS_ARGS)
    assert code == 0 and review.parse_status(raw) == before
    assert sum(item["exit_code"] == 1 for item in reader.commands) == 2


def test_malformed_worktree_config_remains_blocked(repositories):
    main, _ = repositories
    git(main, "config", "extensions.worktreeConfig", "true")
    (main / ".git" / "config.worktree").write_text("[invalid\n", encoding="utf-8")
    with pytest.raises(review.InventoryError, match="GIT_COMMAND_FAILED"):
        review.GitReader().read(main, review.STATUS_ARGS)


def test_explicit_additional_base_only_reviews_registered_paths(repositories, tmp_path):
    main, base = repositories
    extra = tmp_path / "additional-worktrees"
    git(main, "worktree", "add", "-b", "additional", str(extra / "one"))
    old = review.inventory(main, base)
    assert old["result"] == "PARTIAL_METADATA_REVIEW"
    assert any(item["review_state"] == "REGISTERED_PATH_OUTSIDE_ALLOWLIST" for item in old["worktrees"])
    current = review.inventory(main, base, additional_worktree_bases=(extra,))
    assert current["result"] == "COMPLETE_METADATA_REVIEW"
    assert len(current["worktrees"]) == 4
    assert current["allowed_worktree_bases"] == [str(base), str(extra)]
