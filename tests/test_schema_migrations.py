"""Phase 31-D — 명시적 schema migration 계약."""

import hashlib
import sqlite3
from pathlib import Path

import pytest

from schema_migrations import (
    MIGRATIONS,
    Migration,
    SchemaMigrationError,
    apply_migrations,
    inspect_schema,
)
from bootstrap_db import bootstrap_local_database


def _hash(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_bootstrapped_test_db_is_versioned(temp_db):
    status = inspect_schema()
    assert status.compatible is True
    assert status.current_version == status.expected_version == MIGRATIONS[-1].version
    with temp_db.conn() as con:
        rows = con.execute(
            "SELECT version,name,checksum FROM schema_migrations "
            "ORDER BY version").fetchall()
    assert rows == [
        (migration.version, migration.name, migration.checksum)
        for migration in MIGRATIONS]


def test_apply_is_idempotent(temp_db):
    before = _hash(temp_db.path)
    first = apply_migrations(backup=False)
    second = apply_migrations(backup=False)
    after = _hash(temp_db.path)
    assert first.compatible and second.compatible
    assert before == after
    with temp_db.conn() as con:
        assert con.execute(
            "SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == len(MIGRATIONS)


def test_status_is_read_only(temp_db):
    before = (_hash(temp_db.path), Path(temp_db.path).stat().st_mtime_ns)
    status = inspect_schema()
    after = (_hash(temp_db.path), Path(temp_db.path).stat().st_mtime_ns)
    assert status.compatible
    assert before == after


def test_checksum_drift_is_blocked(temp_db):
    with temp_db.conn() as con:
        con.execute(
            "UPDATE schema_migrations SET checksum='tampered' WHERE version=1")
    status = inspect_schema()
    assert status.compatible is False
    assert status.issues == ("checksum mismatch: migration 1",)
    with pytest.raises(SchemaMigrationError, match="checksum mismatch"):
        apply_migrations(backup=False)


def test_failed_migration_rolls_back_ddl_and_metadata(temp_db):
    with temp_db.conn() as con:
        con.execute("DELETE FROM schema_migrations")

    def _fail(con: sqlite3.Connection) -> None:
        con.execute("CREATE TABLE migration_probe(id INTEGER)")
        raise RuntimeError("forced failure")

    broken = Migration(
        version=1,
        name="forced_failure",
        signature="test-only",
        apply=_fail,
        validate=lambda _con: [],
    )
    with pytest.raises(RuntimeError, match="forced failure"):
        apply_migrations(backup=False, migrations=(broken,))

    with temp_db.conn() as con:
        assert con.execute(
            "SELECT 1 FROM sqlite_master WHERE name='migration_probe'"
        ).fetchone() is None
        assert con.execute(
            "SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 0


def test_runtime_has_no_automatic_schema_mutation():
    root = Path(__file__).resolve().parents[1]
    for relative in ("collect_all.py", "pages/04_trades.py"):
        source = (root / relative).read_text(encoding="utf-8")
        assert "init_db()" not in source
        assert "init_new_tables()" not in source
    page = (root / "pages/04_trades.py").read_text(encoding="utf-8")
    assert "inspect_schema()" in page
    ddl = ("CREATE TABLE", "ALTER TABLE", "DROP TABLE",
           "CREATE INDEX", "CREATE TRIGGER")
    for path in (root / "pages").glob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert not any(token in source for token in ddl), path.name


def test_explicit_local_bootstrap_creates_versioned_db(tmp_path, monkeypatch):
    target = tmp_path / "new_local.db"
    monkeypatch.setenv("CHRONOS_ALLOW_LOCAL_DB", "1")

    created = bootstrap_local_database(target)

    assert created == target.resolve()
    with sqlite3.connect(target) as con:
        status = inspect_schema(con)
    assert status.compatible


def test_bootstrap_never_overwrites_existing_file(tmp_path, monkeypatch):
    target = tmp_path / "existing.db"
    target.write_bytes(b"keep-me")
    before = target.read_bytes()
    monkeypatch.setenv("CHRONOS_ALLOW_LOCAL_DB", "1")

    with pytest.raises(FileExistsError):
        bootstrap_local_database(target)

    assert target.read_bytes() == before
