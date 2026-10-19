"""Protect a canary before imports/connections, not only after a failed write."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

import pytest

from development_safety import IsolationError, SQLiteSandbox, preflight
import validate_development as validation

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("version,role", [(1, None), (2, "PRODUCTION"), (3, "DEVELOPMENT")])
def test_every_installed_profile_blocks_validation_before_compile_or_pytest(tmp_path, monkeypatch, version, role):
    (tmp_path / "chronos.local.json").write_text(json.dumps({"schema_version": version, "database_role": role}))
    monkeypatch.setattr(validation, "workspace_snapshot", lambda *_: pytest.fail("must reject before snapshot/compile"))
    with pytest.raises(IsolationError, match="INSTALLED_PROFILE"):
        validation.run_validation(tmp_path, "full")
    assert not (tmp_path / "logs").exists()


@pytest.mark.parametrize("key", ["CHRONOS_DB_PATH", "CHRONOS_RESEARCH_ROOT", "CHRONOS_WRITER_HOST",
                                 "CHRONOS_ALLOW_LOCAL_DB", "CHRONOS_FORCE_READ_ONLY", "CHRONOS_FUTURE_FLAG"])
def test_ambient_authority_rejected_without_disclosing_values(tmp_path, key):
    with pytest.raises(IsolationError) as exc:
        preflight(tmp_path, {key: "private-value"})
    assert "AMBIENT_CHRONOS_ENV" in str(exc.value) and "private-value" not in str(exc.value)


def test_sqlite_plain_uri_symlink_and_attach_cannot_touch_canary(tmp_path):
    # Deliberately outside the suite's allowed temp root. No real DB is used.
    with tempfile.TemporaryDirectory(prefix="chronos-canary-", dir=ROOT.parent) as directory:
        canary = Path(directory) / "production-canary.db"
        canary.write_bytes(b"production-canary-do-not-open")
        before = hashlib.sha256(canary.read_bytes()).hexdigest()
        for target in (str(canary), canary.as_uri() + "?mode=ro"):
            with pytest.raises(IsolationError, match="OUTSIDE_TEST_STORAGE"):
                sqlite3.connect(target, uri=target.startswith("file:"))
        with sqlite3.connect(":memory:") as con:
            for target in (str(canary), canary.as_uri() + "?mode=ro"):
                literal = target.replace("'", "''")
                with pytest.raises(sqlite3.DatabaseError, match="authorized"):
                    con.execute(f"ATTACH DATABASE '{literal}' AS outside")
            with pytest.raises(sqlite3.DatabaseError, match="authorized"):
                con.execute("ATTACH DATABASE ? AS outside", (str(canary),))
            # Application callbacks cannot accidentally remove the test guard.
            con.set_authorizer(None)
            with pytest.raises(sqlite3.DatabaseError, match="authorized"):
                con.execute("ATTACH DATABASE ? AS outside", (canary.as_uri(),))
        link = tmp_path / "linked.db"
        try:
            link.symlink_to(canary)
        except OSError:
            pass  # Windows may not grant symlink creation to this test account.
        else:
            with pytest.raises(IsolationError):
                sqlite3.connect(link)
        assert hashlib.sha256(canary.read_bytes()).hexdigest() == before


def test_sandbox_allows_disposable_uri_and_scoped_external_fixture(tmp_path, external_test_storage):
    with sqlite3.connect((external_test_storage / "fixture.db").as_uri() + "?mode=rwc", uri=True) as con:
        con.execute("CREATE TABLE fixture(value)")
    con.close()  # SQLite's transaction context does not close its Windows handle.
    with sqlite3.connect(":memory:") as memory:
        attached = str(tmp_path / "attached.db").replace("'", "''")
        memory.execute(f"ATTACH DATABASE '{attached}' AS fixture")
        memory.execute("DETACH DATABASE fixture")
    memory.close()
    sandbox = SQLiteSandbox(tmp_path)
    with pytest.raises(IsolationError):
        sandbox.check(external_test_storage / "fixture.db")
    empty = tmp_path / "empty"; empty.mkdir()
    with pytest.raises(IsolationError, match="NEW_AND_EMPTY"):
        with sandbox.allow_created_directory(external_test_storage):
            pass
    with sandbox.allow_created_directory(empty):
        sandbox.check(empty / "new.db")


def test_direct_pytest_rejects_installed_profile_before_test_import(tmp_path):
    root = tmp_path / "installation"; root.mkdir()
    tests = root / "tests"; tests.mkdir()
    shutil.copyfile(ROOT / "development_safety.py", root / "development_safety.py")
    shutil.copyfile(ROOT / "tests/conftest.py", tests / "conftest.py")
    canary = root / "canary.db"; canary.write_bytes(b"unchanged")
    (root / "chronos.local.json").write_text(json.dumps({"schema_version": 3,
        "database_role": "PRODUCTION", "db_path": str(canary)}))
    (tests / "test_probe.py").write_text("raise RuntimeError('TEST_MODULE_IMPORTED')\n")
    env = {key: value for key, value in os.environ.items() if not key.startswith("CHRONOS_")}
    result = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q"], cwd=root, env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode != 0 and "INSTALLED_PROFILE" in result.stderr
    assert "TEST_MODULE_IMPORTED" not in result.stdout + result.stderr
    assert canary.read_bytes() == b"unchanged"


@pytest.mark.parametrize("package,version", [("chronos-missing-fixture-package", "1"), ("pytest", "0")])
def test_dependency_failure_stops_before_source_compile(tmp_path, monkeypatch, package, version):
    (tmp_path / "requirements.txt").write_text(f"{package}=={version}\n")
    monkeypatch.setattr(validation, "workspace_snapshot", lambda *_: pytest.fail("dependency check must run first"))
    with pytest.raises(validation.ValidationEnvironmentError, match="DEPENDENCIES"):
        validation.run_validation(tmp_path, "full")
    assert not (tmp_path / "logs").exists()
