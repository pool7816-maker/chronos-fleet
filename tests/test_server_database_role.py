"""Installed production authority is independent of folder names; temp files only."""
import json
from pathlib import Path
import socket
import sqlite3

import pytest

import database
import host_config


@pytest.fixture
def installed(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    root.mkdir()
    path = tmp_path / "server storage" / "운영.db"
    path.parent.mkdir()
    con = sqlite3.connect(path)
    try:
        with con:
            con.execute("CREATE TABLE preserved(value)")
            con.execute("INSERT INTO preserved VALUES(42)")
    finally:
        con.close()
    settings = {"schema_version": 2, "database_role": "PRODUCTION", "db_path": str(path),
                "advisor_root": str(tmp_path / "advisor"), "research_root": str(tmp_path / "research"),
                "writer_host": socket.gethostname(), "host_role": "PRIMARY"}
    for name in ("CHRONOS_DB_PATH", "CHRONOS_ALLOW_LOCAL_DB", "CHRONOS_WRITER_HOST",
                 "CHRONOS_RESEARCH_ROOT", "CHRONOS_FORCE_READ_ONLY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(host_config, "ROOT", root)
    monkeypatch.setattr(database, "DB_PATH", "obsolete-alias")
    def save(**changes):
        settings.update(changes)
        (root / "chronos.local.json").write_text(json.dumps(settings), encoding="utf-8")
    save()
    return path, save


def test_local_production_is_managed_without_development_opt_in(installed):
    path, _ = installed
    target = database.require_database_target()
    assert (target.path, target.mode, target.source) == (str(path), "shared", "installed")
    with database.db_session(write=True) as con:
        con.execute("INSERT INTO preserved VALUES(99)")
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT value FROM preserved").fetchall() == [(42,), (99,)]


@pytest.mark.parametrize("change", [{"host_role": "READ_ONLY"}, {"writer_host": "OTHER-HOST"}])
def test_secondary_production_cannot_gain_writes_by_disabling_query_only(installed, change):
    path, save = installed
    save(**change)
    before = path.read_bytes()
    con = database.get_connection()
    try:
        assert con.execute("PRAGMA query_only").fetchone()[0] == 1
        con.execute("PRAGMA query_only=OFF")
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            con.execute("INSERT INTO preserved VALUES(99)")
    finally:
        con.close()
    assert path.read_bytes() == before


def test_forced_readonly_beats_primary_role(installed, monkeypatch):
    _, _ = installed
    monkeypatch.setenv("CHRONOS_FORCE_READ_ONLY", "1")
    with database.get_connection() as con:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            con.execute("INSERT INTO preserved VALUES(99)")


def test_installed_development_requires_opt_in_and_respects_readonly(installed, monkeypatch):
    _, save = installed
    save(database_role="DEVELOPMENT", host_role="READ_ONLY")
    with pytest.raises(database.DatabaseUnavailable, match="CHRONOS_ALLOW_LOCAL_DB"):
        database.require_database_target()
    monkeypatch.setenv("CHRONOS_ALLOW_LOCAL_DB", "1")
    assert database.require_database_target().mode == "local_dev"
    with database.get_connection() as con:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            con.execute("INSERT INTO preserved VALUES(99)")


def test_missing_installed_production_has_no_drive_fallback_or_creation(installed):
    path, _ = installed
    path.unlink()
    with pytest.raises(database.DatabaseUnavailable, match="no fallback/creation"):
        database.get_connection()
    assert not path.exists()


def test_deletion_between_resolution_and_connection_does_not_create_db(installed, monkeypatch):
    path, _ = installed
    original = database.require_database_target
    def removed(**kwargs):
        target = original(**kwargs)
        path.unlink()
        return target
    monkeypatch.setattr(database, "require_database_target", removed)
    with pytest.raises(sqlite3.OperationalError, match="unable to open"):
        database.get_connection()
    assert not path.exists()


def test_explicit_path_cannot_override_installed_authority(installed, tmp_path):
    with pytest.raises(host_config.HostConfigurationError, match="conflicts"):
        database.resolve_database_target(str(tmp_path / "other.db"))


@pytest.mark.parametrize("change", [{"database_role": "UNKNOWN"}, {"database_role": []},
                                    {"host_role": []}, {"schema_version": True}])
def test_invalid_installed_role_schema_fails_closed(installed, change):
    _, save = installed
    save(**change)
    with pytest.raises(host_config.HostConfigurationError):
        database.require_database_target()


def test_v1_does_not_silently_gain_local_production_authority(installed):
    path, _ = installed
    config = host_config.ROOT / "chronos.local.json"
    value = json.loads(config.read_text())
    value["schema_version"] = 1
    value.pop("database_role")
    config.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(database.DatabaseUnavailable, match="CHRONOS_ALLOW_LOCAL_DB"):
        database.get_connection()
    assert path.exists()


def test_legacy_installer_preserves_server_role_and_refuses_path_transfer(installed, tmp_path):
    import setup_chronos
    _, save = installed
    save(host_role="READ_ONLY")
    original = (host_config.ROOT / "chronos.local.json").read_bytes()
    settings = setup_chronos.choose_paths(host_config.ROOT, None, None, False)
    assert settings["schema_version"] == 2 and settings["host_role"] == "READ_ONLY"
    with pytest.raises(RuntimeError, match="reviewed transfer"):
        setup_chronos.choose_paths(host_config.ROOT, str(tmp_path / "other.db"), None, False)
    assert (host_config.ROOT / "chronos.local.json").read_bytes() == original
