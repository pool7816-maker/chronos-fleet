"""Validation receipts bind final source/environment, not merely the last exit code."""
import json
import hashlib
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

import validate_development as validation


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
    (root / ".gitignore").write_text("logs/\nchronos.local.json\nchronos.server.local.json\n", encoding="utf-8")
    (root / "sample.py").write_text("VALUE=1\n", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests/test_sample.py").write_text("def test_sample(): assert True\n", encoding="utf-8")
    def fake_pytest(_root, _command, log):
        temporary = Path(_command[_command.index("--basetemp") + 1])
        assert temporary.name == "pytest" and temporary.parent.is_dir()
        assert temporary.parent.name.startswith("chronos-validation-") and not temporary.is_relative_to(_root)
        log.write_text("1 passed\n", encoding="utf-8")
        return {"exit_code": 0, "counts": {"passed": 1},
                "log_sha256": hashlib.sha256(log.read_bytes()).hexdigest()}
    monkeypatch.setattr(validation, "_run_pytest", fake_pytest)
    return root


def test_full_receipt_reused_only_for_same_source_environment_and_settings(workspace, monkeypatch):
    _, receipt = validation.run_validation(workspace, "full")
    assert validation.check_receipt(receipt, workspace)["valid_full_receipt"]
    (workspace / "chronos.local.json").write_text('{"fixture":true}', encoding="utf-8")
    assert not validation.check_receipt(receipt, workspace)["valid_full_receipt"]
    (workspace / "chronos.local.json").unlink()
    monkeypatch.setenv("CHRONOS_SCOPE_MODE", "changed")
    result = validation.check_receipt(receipt, workspace)
    assert result["source_matches"] and not result["environment_matches"]


def test_source_edit_during_validation_invalidates_success(workspace, monkeypatch):
    def changed(root, command, log):
        (root / "sample.py").write_text("VALUE=2\n", encoding="utf-8")
        return {"exit_code": 0, "counts": {"passed": 1}}
    monkeypatch.setattr(validation, "_run_pytest", changed)
    value, receipt = validation.run_validation(workspace, "full")
    assert value["passed"] is False and value["changed_files"] == ["sample.py"]
    assert not validation.check_receipt(receipt, workspace)["valid_full_receipt"]


def test_private_server_settings_bind_hash_without_disclosing_login(workspace):
    private = workspace / "chronos.server.local.json"
    private.write_text('{"owner_login":"private@example.com"}', encoding="utf-8")
    _, receipt = validation.run_validation(workspace, "full")
    assert validation.check_receipt(receipt, workspace)["valid_full_receipt"]
    assert 'private@example.com' not in receipt.read_text(encoding="utf-8")
    private.write_text('{"owner_login":"changed@example.com"}', encoding="utf-8")
    checked = validation.check_receipt(receipt, workspace)
    assert not checked["valid_full_receipt"] and not checked["installation_settings_match"]
    assert checked["valid_source_receipt"]  # Never copy operating settings to make a test receipt match.


def test_failed_compile_never_starts_pytest(workspace, monkeypatch):
    (workspace / "sample.py").write_text("def broken(\n", encoding="utf-8")
    monkeypatch.setattr(validation, "_run_pytest", lambda *_: pytest.fail("compile failed"))
    value, _ = validation.run_validation(workspace, "full")
    assert not value["passed"] and value["pytest"] is None


def test_focused_receipt_cannot_replace_full_validation(workspace):
    _, receipt = validation.run_validation(workspace, "focused", ["tests/test_sample.py"])
    assert not validation.check_receipt(receipt, workspace)["valid_full_receipt"]
    with pytest.raises(ValueError):
        validation.run_validation(workspace, "focused", ["../escape.py"])
    with pytest.raises(ValueError):
        validation.run_validation(workspace, "full", ["tests/test_sample.py"])


def test_failed_pytest_cannot_issue_passing_receipt(workspace, monkeypatch):
    monkeypatch.setattr(validation, "_run_pytest", lambda *_: {"exit_code": 1, "counts": {"failed": 1}})
    value, receipt = validation.run_validation(workspace, "full")
    assert not value["passed"] and not validation.check_receipt(receipt, workspace)["valid_full_receipt"]


def test_changed_test_log_invalidates_receipt(workspace):
    _, receipt = validation.run_validation(workspace, "full")
    (receipt.parent / "pytest.log").write_text("changed", encoding="utf-8")
    result = validation.check_receipt(receipt, workspace)
    assert not result["valid_full_receipt"] and not result["test_log_matches"]


def test_git_checkout_line_endings_do_not_trigger_retesting(workspace):
    _, receipt = validation.run_validation(workspace, "full")
    (workspace / "sample.py").write_bytes(b"VALUE=1\r\n")
    assert validation.check_receipt(receipt, workspace)["valid_full_receipt"]
    (workspace / "sample.py").write_bytes(b"VALUE=2\r\n")
    assert not validation.check_receipt(receipt, workspace)["valid_full_receipt"]


@pytest.mark.parametrize("name",["component.tsx","client.mjs","worker.js","style.css","manifest.webmanifest"])
def test_web_checkout_line_endings_reuse_receipt_but_content_change_does_not(workspace,name):
    (workspace/name).write_bytes(b"source\n")
    _,receipt=validation.run_validation(workspace,"full")
    (workspace/name).write_bytes(b"source\r\n")
    assert validation.check_receipt(receipt,workspace)["valid_full_receipt"]
    (workspace/name).write_bytes(b"changed\r\n")
    assert not validation.check_receipt(receipt,workspace)["valid_full_receipt"]


def test_binary_assets_remain_byte_exact(workspace):
    (workspace/'icon.png').write_bytes(b"\x89PNG\r\n")
    _,receipt=validation.run_validation(workspace,"full")
    (workspace/'icon.png').write_bytes(b"\x89PNG\n")
    assert not validation.check_receipt(receipt,workspace)["valid_full_receipt"]


def test_personal_pytest_selection_does_not_narrow_child_run(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "--lf --last-failed-no-failures=none")
    def fake_run(command, **kwargs):
        assert "PYTEST_ADDOPTS" not in kwargs["env"]
        assert kwargs["env"]["TMP"] == kwargs["env"]["TEMP"] == str(tmp_path / "child-temp")
        assert (tmp_path / "child-temp").is_dir()
        kwargs["stdout"].write("7 passed\n")
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(validation.subprocess, "run", fake_run)
    result = validation._run_pytest(tmp_path, ["python", "-m", "pytest", "--basetemp",
        str(tmp_path / "child-temp" / "pytest")], tmp_path / "pytest.log")
    assert result["counts"] == {"passed": 7} and result["exit_code"] == 0


def test_committing_a_validated_deletion_does_not_trigger_retesting(workspace):
    command = ["git", "-C", str(workspace)]
    subprocess.run([*command, "add", "."], check=True, capture_output=True)
    commit = [*command, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm"]
    subprocess.run([*commit, "baseline"], check=True, capture_output=True)
    (workspace / "sample.py").unlink()
    _, receipt = validation.run_validation(workspace, "full")
    subprocess.run([*command, "add", "-u"], check=True, capture_output=True)
    subprocess.run([*commit, "remove synthetic source"], check=True, capture_output=True)
    assert validation.check_receipt(receipt, workspace)["valid_full_receipt"]
