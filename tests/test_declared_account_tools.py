import json
from pathlib import Path
import socket
import sqlite3

import pytest

import review_declared_account as cli
from research_observations import ResearchError, encode
from tests.test_declared_account_report import opening, followup, NOW


def test_offline_report_and_template_are_new_private_outputs_and_summary_has_no_values(tmp_path, capsys, monkeypatch):
    def deny(*args, **kwargs): pytest.fail("offline tool attempted DB/network")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    source, facts, target, blank = (tmp_path / name for name in ("opening.json", "facts.json", "report.json", "template.json"))
    source.write_bytes(encode(opening()))
    facts.write_bytes(encode(followup()))
    arguments = ["--opening", str(source), "--reviewed-at", NOW, "--followup", str(facts), "--output", str(target)]
    assert cli.main(arguments) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["state"] == "CALCULATED_DECLARED_PERIOD_REPORT" and "nav" not in str(summary)
    original = target.read_bytes()
    assert cli.main(arguments) == 1 and target.read_bytes() == original
    capsys.readouterr()
    assert cli.main(["--opening", str(source), "--reviewed-at", NOW, "--template", "--output", str(blank)]) == 0
    assert json.loads(blank.read_bytes())["through_date"] is None
    assert json.loads(capsys.readouterr().out)["state"] == "INCOMPLETE_TEMPLATE"


def test_invalid_json_or_path_does_not_echo_content_and_git_workspace_output_is_rejected(tmp_path, capsys):
    source, target = tmp_path / "private-secret-input.json", tmp_path / "output.json"
    source.write_bytes(b'{"secret-token":"do-not-print","secret-token":2}')
    assert cli.main(["--opening", str(source), "--reviewed-at", NOW, "--template", "--output", str(target)]) == 1
    output = capsys.readouterr().out
    assert "secret" not in output and "do-not-print" not in output and not target.exists()
    with pytest.raises(ResearchError, match="PRIVATE"):
        cli.write_new_private(Path(__file__).resolve().parents[1] / "forbidden-report.json", {})
    with pytest.raises(ResearchError, match="ABSOLUTE"):
        cli.write_new_private("relative-report.json", {})


def test_junction_or_link_into_a_git_workspace_cannot_receive_private_report(tmp_path):
    workspace = tmp_path / "other-repository"
    workspace.mkdir()
    (workspace / ".git").mkdir()
    with pytest.raises(ResearchError, match="PRIVATE"):
        cli.write_new_private(workspace / "private.json", {})
