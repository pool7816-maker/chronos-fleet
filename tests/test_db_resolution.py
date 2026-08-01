"""Phase 31-A — 공용 DB 단일 권위와 fail-closed 경로 해상."""

import hashlib
import sqlite3
from pathlib import Path

import pytest

import database
from reconcile_local_fallback import compare_databases


def _shared_db(root: Path, drive: str) -> Path:
    path = root / drive / "chronos-fleet-db" / "chronos.db"
    path.parent.mkdir(parents=True)
    path.touch()
    return path


def test_zero_candidates_does_not_fall_back_local():
    with pytest.raises(database.DatabaseUnavailable, match="로컬 자동 폴백"):
        database.resolve_database_target(
            candidate_paths=[],
            allow_local=False,
        )


def test_one_shared_candidate_is_selected(tmp_path):
    shared = _shared_db(tmp_path, "G")
    target = database.resolve_database_target(
        candidate_paths=[str(shared)],
        allow_local=False,
    )
    assert target.path == str(shared)
    assert target.mode == "shared"
    assert target.source == "drive_scan"


def test_two_shared_candidates_are_ambiguous(tmp_path):
    first = _shared_db(tmp_path, "G")
    second = _shared_db(tmp_path, "H")
    with pytest.raises(database.AmbiguousDatabasePath) as exc:
        database.resolve_database_target(
            candidate_paths=[str(first), str(second)],
            allow_local=False,
        )
    assert set(exc.value.candidates) == {str(first), str(second)}


def test_parent_directory_without_db_file_is_not_candidate(tmp_path):
    empty = tmp_path / "G" / "chronos-fleet-db" / "chronos.db"
    empty.parent.mkdir(parents=True)
    with pytest.raises(database.DatabaseUnavailable):
        database.resolve_database_target(
            candidate_paths=[str(empty)],
            allow_local=False,
        )
    assert not empty.exists()


def test_explicit_local_requires_opt_in(tmp_path):
    local = tmp_path / "chronos.db"
    local.touch()
    with pytest.raises(database.DatabaseUnavailable, match="CHRONOS_ALLOW_LOCAL_DB"):
        database.resolve_database_target(
            explicit_path=str(local),
            allow_local=False,
        )

    target = database.resolve_database_target(
        explicit_path=str(local),
        allow_local=True,
    )
    assert target.mode == "local_dev"
    assert target.path == str(local)


def test_missing_shared_override_never_creates_empty_db(tmp_path, monkeypatch):
    missing = tmp_path / "chronos-fleet-db" / "chronos.db"
    missing.parent.mkdir()
    monkeypatch.setattr(database, "DB_PATH", str(missing))

    with pytest.raises(database.DatabaseUnavailable, match="새 DB를 만들지 않고"):
        database.get_connection()

    assert not missing.exists()


def test_missing_db_writer_stamp_does_not_mask_primary_failure(tmp_path, monkeypatch):
    missing = tmp_path / "chronos-fleet-db" / "chronos.db"
    missing.parent.mkdir()
    monkeypatch.setattr(database, "DB_PATH", str(missing))

    database.record_writer_stamp()

    assert not missing.exists()
    assert not Path(str(missing) + ".writer.json").exists()


def test_status_reports_ambiguity_without_connecting(tmp_path):
    first = _shared_db(tmp_path, "G")
    second = _shared_db(tmp_path, "H")
    status = database.get_database_status(
        candidate_paths=[str(first), str(second)],
        allow_local=False,
    )
    assert status.target is None
    assert status.error_code == "ambiguous"
    assert len(status.candidates) == 2


def test_config_has_no_second_db_authority():
    import config

    assert not hasattr(config, "DB_PATH")


def test_operational_code_has_no_direct_db_path_connection():
    root = Path(__file__).resolve().parents[1]
    offenders = []
    for path in root.rglob("*.py"):
        relative_parts = path.relative_to(root).parts
        if {"venv", ".venv", "tests", "logs", ".git", ".claude"}.intersection(
                relative_parts):
            continue
        source = path.read_text(encoding="utf-8")
        if ("sqlite3.connect(DB_PATH" in source
                or "from config import DB_PATH" in source
                or "os.makedirs(os.path.dirname(DB_PATH)" in source):
            offenders.append(str(path.relative_to(root)))
    assert offenders == []


def _make_reconcile_db(path: Path, trades: list[tuple]) -> None:
    with sqlite3.connect(path) as con:
        con.execute(
            "CREATE TABLE trades("
            "date TEXT, ticker TEXT, action TEXT, quantity REAL, price REAL, "
            "amount_krw REAL, memo TEXT)")
        con.execute(
            "CREATE TABLE manual_indicators("
            "date TEXT, keyword TEXT, value REAL, memo TEXT)")
        con.executemany("INSERT INTO trades VALUES(?,?,?,?,?,?,?)", trades)


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_reconcile_is_read_only_and_detects_local_only_trade(tmp_path):
    shared = tmp_path / "shared.db"
    local = tmp_path / "local.db"
    common = ("2026-01-01", "QLD", "BUY", 1.0, 10.0, 10000.0, "common")
    local_only = ("2026-01-02", "RSSB", "BUY", 2.0, 20.0, 40000.0, "local")
    _make_reconcile_db(shared, [common])
    _make_reconcile_db(local, [common, local_only])
    before = (_hash(shared), _hash(local))

    report = compare_databases(shared, local)

    assert report["conclusion"] == "REVIEW_REQUIRED"
    assert report["local_only_user_rows"]["trades"] == [{
        "date": "2026-01-02",
        "ticker": "RSSB",
        "action": "BUY",
        "quantity": 2.0,
        "price": 20.0,
        "amount_krw": 40000.0,
        "memo": "local",
    }]
    assert (_hash(shared), _hash(local)) == before


def test_reconcile_separates_corrected_same_key_from_missing_trade(tmp_path):
    shared = tmp_path / "shared.db"
    local = tmp_path / "local.db"
    shared_row = (
        "2026-03-11", "DBMF", "SELL", 86.0, 30.94, 3860346.67, "corrected")
    stale_row = (
        "2026-03-11", "DBMF", "SELL", 86.0, 30.9393, 3860259.33, "old")
    _make_reconcile_db(shared, [shared_row])
    _make_reconcile_db(local, [stale_row])

    report = compare_databases(shared, local)

    assert report["conclusion"] == "NO_USER_DATA_TO_MERGE"
    assert report["local_only_business_rows"]["trades"] == []
    assert len(report["changed_rows_with_same_key"]["trades"]) == 1
