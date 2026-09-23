"""Main-PC migration uses synthetic files only; never touches real Drive or tasks."""
import json
from pathlib import Path
import shutil
import socket
import sqlite3
import tomllib

import pytest

import host_config
import setup_chronos as setup


@pytest.fixture
def installation(tmp_path, monkeypatch):
    root = tmp_path / "한글 공백" / "chronos-fleet"
    root.mkdir(parents=True)
    shutil.copytree(setup.ROOT / "config/chronos-advisor", root / "config/chronos-advisor")
    (root / "requirements-windows.txt").write_text("test==1\n", encoding="utf-8")
    (root / "requirements.txt").write_text("test==1\n", encoding="utf-8")
    db = tmp_path / "Drive" / "chronos-fleet-db" / "chronos.db"
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE synthetic(value)")
        con.execute("INSERT INTO synthetic VALUES(42)")
    (db.parent / "secrets.json").write_text('{"FRED_API_KEY":"SYNTHETIC_NOT_A_KEY"}', encoding="utf-8")
    research = tmp_path / "Drive" / "시장 상황 분석"
    research.mkdir()
    for key in ("CHRONOS_DB_PATH", "CHRONOS_RESEARCH_ROOT", "CHRONOS_WRITER_HOST",
                "CHRONOS_FORCE_READ_ONLY", "CHRONOS_ALLOW_LOCAL_DB"):
        monkeypatch.delenv(key, raising=False)
    settings = setup.paths(str(db), str(research), str(root.parent / "chronos-advisor"), root)
    return root, settings


def test_plan_is_read_only_and_paths_are_portable(installation):
    root, settings = installation
    original = Path(settings["db_path"]).read_bytes()
    plan = setup.make_plan(root, settings)
    assert len(plan) == 4 and all(i["changed"] for i in plan)
    assert not Path(settings["advisor_root"]).exists()
    config = tomllib.loads(setup.render_advisor(root, settings)[".codex/config.toml"].decode())
    server = config["mcp_servers"]["chronos"]
    assert len(server["enabled_tools"]) == 14
    assert server["command"] == str(root / "venv/Scripts/python.exe")
    assert server["env"] == {"CHRONOS_SCOPE_MODE": "dedicated_project", "CHRONOS_FORCE_READ_ONLY": "1"}
    assert "model" not in config
    assert Path(settings["db_path"]).read_bytes() == original


def test_apply_requires_transfer_attestation(installation):
    root, settings = installation
    with pytest.raises(RuntimeError, match="Confirm old PC"):
        setup.apply_files(root, setup.make_plan(root, settings), settings, confirmed=False)
    assert not (root / "chronos.local.json").exists()


def test_apply_noop_and_private_file_preserved(installation):
    root, settings = installation
    advisor = Path(settings["advisor_root"])
    advisor.mkdir()
    private = advisor / "my-notes.md"
    private.write_text("private", encoding="utf-8")
    setup.apply_files(root, setup.make_plan(root, settings), settings, confirmed=True)
    assert host_config.load(root) == settings
    assert not any(i["changed"] for i in setup.make_plan(root, settings))
    assert private.read_text() == "private"
    assert not (root / setup.PENDING).exists()


def test_user_change_and_plan_race_are_blocked(installation):
    root, settings = installation
    plan = setup.make_plan(root, settings)
    advisor = Path(settings["advisor_root"])
    advisor.mkdir()
    (advisor / "AGENTS.md").write_text("user instructions", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Files changed"):
        setup.apply_files(root, plan, settings, confirmed=True)
    with pytest.raises(RuntimeError, match="not overwritten"):
        setup.make_plan(root, settings)
    assert (advisor / "AGENTS.md").read_text() == "user instructions"


def test_partial_failure_restores_exact_files(installation, monkeypatch):
    root, settings = installation
    original_write = setup.atomic_write
    def broken_write(path, data):
        if path == root / "chronos.local.json":
            raise OSError("synthetic failure")
        original_write(path, data)
    monkeypatch.setattr(setup, "atomic_write", broken_write)
    with pytest.raises(OSError, match="synthetic failure"):
        setup.apply_files(root, setup.make_plan(root, settings), settings, confirmed=True)
    assert not (root / "chronos.local.json").exists()
    assert not (Path(settings["advisor_root"]) / "AGENTS.md").exists()
    assert not (root / setup.PENDING).exists()


def test_local_config_controls_db_and_writer_without_launcher(installation, monkeypatch):
    import database
    import collect_lease
    root, settings = installation
    setup.apply_files(root, setup.make_plan(root, settings), settings, confirmed=True)
    monkeypatch.setattr(host_config, "ROOT", root)
    monkeypatch.setattr(database, "DB_PATH", "deliberately-obsolete-alias")
    assert database.require_database_path() == settings["db_path"]
    assert collect_lease.is_primary_writer()
    assert not collect_lease.is_primary_writer("ANOTHER-PC")
    monkeypatch.setenv("CHRONOS_FORCE_READ_ONLY", "1")
    assert not collect_lease.is_primary_writer()
    with database.get_connection() as con:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            con.execute("INSERT INTO synthetic VALUES(99)")


def test_readonly_role_beats_same_hostname(installation, monkeypatch):
    import collect_lease
    root, settings = installation
    settings["host_role"] = "READ_ONLY"
    (root / "chronos.local.json").write_bytes(setup.json_bytes(settings))
    monkeypatch.setattr(host_config, "ROOT", root)
    assert not collect_lease.is_primary_writer(socket.gethostname())


@pytest.mark.parametrize("env,field", [("CHRONOS_DB_PATH", "db_path"),
                                     ("CHRONOS_RESEARCH_ROOT", "research_root"),
                                     ("CHRONOS_WRITER_HOST", "writer_host")])
def test_environment_conflicts_fail_closed(installation, monkeypatch, env, field):
    root, settings = installation
    (root / "chronos.local.json").write_bytes(setup.json_bytes(settings))
    monkeypatch.setenv(env, "wrong-value")
    with pytest.raises(host_config.HostConfigurationError, match="Conflicting"):
        host_config.load(root)


def test_no_missing_db_creation_or_advisor_in_repo(installation):
    root, settings = installation
    with pytest.raises(RuntimeError, match="Existing"):
        setup.paths(str(root / "missing.db"), settings["research_root"], settings["advisor_root"], root)
    with pytest.raises(RuntimeError, match="sibling"):
        setup.paths(settings["db_path"], settings["research_root"], str(root / "chronos-advisor"), root)
    assert not (root / "missing.db").exists()


def test_preflight_does_not_expose_keys_or_write_db(installation):
    _, settings = installation
    before = Path(settings["db_path"]).read_bytes()
    status = setup.inspect_sources(settings)
    assert status["fred_key_present"]
    assert not status["fred_authentication_tested"]
    assert "SYNTHETIC_NOT_A_KEY" not in json.dumps(status)
    assert Path(settings["db_path"]).read_bytes() == before


def test_unknown_host_config_fails(installation):
    root, settings = installation
    settings["FRED_API_KEY"] = "must-not-be-here"
    (root / "chronos.local.json").write_bytes(setup.json_bytes(settings))
    with pytest.raises(host_config.HostConfigurationError):
        host_config.load(root)


def test_research_uses_same_setting(installation, monkeypatch):
    from chronos_mcp.research import ResearchCatalog
    root, settings = installation
    (root / "chronos.local.json").write_bytes(setup.json_bytes(settings))
    monkeypatch.setattr(host_config, "ROOT", root)
    assert ResearchCatalog().root() == Path(settings["research_root"])
    from analyzers.market_review_reader import _find_market_review_root
    assert _find_market_review_root() == settings["research_root"]


def test_generated_scope_with_no_user_config(installation):
    from check_chronos_mcp_scope import check_scope
    root, settings = installation
    setup.apply_files(root, setup.make_plan(root, settings), settings, confirmed=True)
    result = check_scope(Path(settings["advisor_root"]), root / "absent-user-config.toml")
    assert result["ok"], result


def test_receipt_failure_rolls_back_and_retry_succeeds(installation, monkeypatch):
    root, settings = installation
    original_write = setup.atomic_write
    def fail_receipt(path, data):
        if path == root / setup.RECEIPT:
            raise OSError("receipt failure")
        original_write(path, data)
    monkeypatch.setattr(setup, "atomic_write", fail_receipt)
    with pytest.raises(OSError):
        setup.apply_files(root, setup.make_plan(root, settings), settings, confirmed=True)
    assert not (root / "chronos.local.json").exists()
    assert not (root / setup.PENDING).exists()
    monkeypatch.setattr(setup, "atomic_write", original_write)
    setup.apply_files(root, setup.make_plan(root, settings), settings, confirmed=True)
    assert host_config.load(root) == settings


def test_windows_task_script_is_scoped_and_does_not_start_collection():
    text = (setup.ROOT / "setup_windows.ps1").read_text(encoding="utf-8")
    assert "-LogonType Interactive" in text and "-RunLevel Limited" in text
    assert "Korea Standard Time" in text
    assert "Start-ScheduledTask" not in text
    assert "sameAction" in text and "Export-ScheduledTask" in text
    assert "--source scheduler" in text


def test_pinned_windows_extra_requirements_cover_installed_manifest():
    text = (setup.ROOT / "requirements-windows.txt").read_text(encoding="utf-8")
    assert "-r requirements.txt" in text and "mcp-types==" in text
    assert "httpx2==" in text
