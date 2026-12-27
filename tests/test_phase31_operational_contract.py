"""Phase 31-F — 운영 경계·문서·Windows CI 표류 방지."""

from pathlib import Path

import backup_db


ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_shared_secondary_connection_is_sqlite_read_only(
    temp_db, monkeypatch,
):
    import database

    target = database.DatabaseTarget(
        temp_db.path, "shared", "compat_override")
    monkeypatch.setattr(
        database, "require_database_target", lambda **_kwargs: target)
    monkeypatch.setenv("CHRONOS_WRITER_HOST", "NOT-THIS-HOST")

    con = database.get_connection()
    try:
        assert con.execute("PRAGMA query_only").fetchone()[0] == 1
        try:
            con.execute(
                "INSERT INTO manual_indicators(date,keyword,value) "
                "VALUES('2026-07-26','PHASE31_TEST',1)"
            )
        except Exception as exc:
            assert "readonly" in str(exc).lower()
        else:  # pragma: no cover - SQLite 계약이 깨진 경우
            raise AssertionError("secondary shared connection accepted a write")
    finally:
        con.close()


def test_shared_primary_connection_remains_writable(
    temp_db, monkeypatch,
):
    import collect_lease
    import database

    target = database.DatabaseTarget(
        temp_db.path, "shared", "compat_override")
    monkeypatch.setattr(
        database, "require_database_target", lambda **_kwargs: target)
    monkeypatch.setattr(collect_lease, "is_primary_writer", lambda: True)

    con = database.get_connection()
    try:
        assert con.execute("PRAGMA query_only").fetchone()[0] == 0
        con.execute(
            "INSERT INTO manual_indicators(date,keyword,value) "
            "VALUES('2026-07-26','PHASE31_PRIMARY_TEST',1)"
        )
        con.rollback()
    finally:
        con.close()


def test_local_dev_connection_remains_writable(temp_db):
    import database

    con = database.get_connection()
    try:
        assert con.execute("PRAGMA query_only").fetchone()[0] == 0
    finally:
        con.close()


def test_explicit_read_only_process_forces_query_only_on_local_db(
    temp_db, monkeypatch,
):
    import database

    monkeypatch.setenv("CHRONOS_FORCE_READ_ONLY", "1")
    con = database.get_connection()
    try:
        assert con.execute("PRAGMA query_only").fetchone()[0] == 1
        try:
            con.execute(
                "INSERT INTO manual_indicators(date,keyword,value) "
                "VALUES('2026-08-10','MCP_WRITE_PROBE',1)"
            )
        except Exception as exc:
            assert "readonly" in str(exc).lower()
        else:  # pragma: no cover - SQLite 계약이 깨진 경우
            raise AssertionError("forced read-only connection accepted a write")
    finally:
        con.close()


def test_backup_retention_is_user_selected_keep_all():
    assert backup_db.DEFAULT_KEEP == 0


def test_operator_docs_pin_phase31_contract():
    readme = _read("README.md")
    claude = _read("CLAUDE.md")
    emergency = _read("docs/EMERGENCY_PROTOCOL.md")
    handover = _read("chronos_handover_v2026.08.02.md")

    for text in (readme, claude, emergency, handover):
        assert "로컬 자동 폴백" in text
        assert "migrate_db.py --plan" in text
        assert "KEEP_ALL" in text

    assert "DESKTOP-M39QKF4" in readme
    assert "CHRONOS_WRITER_HOST" in readme
    assert "페이지 단순 로드" in claude
    assert "백업본 자체를 먼저 검증" in emergency
    assert "## 10. 데이터·DB 아키텍처" in handover
    assert "## 18. 구 인수인계서 전수 감사 처분" in handover


def test_ci_keeps_linux_full_suite_and_windows_314_installation_smoke():
    workflow = _read(".github/workflows/tests.yml")
    assert "runs-on: ubuntu-latest" in workflow
    assert 'python-version: "3.12"' in workflow
    assert 'pytest -m "not live_api and not windows_only" -q' in workflow
    assert "runs-on: windows-latest" in workflow
    assert 'python-version: "3.14"' in workflow
    assert "pip install -r requirements-windows.txt" in workflow
    assert 'pytest -m "windows_only and not live_api" -q' in workflow
    assert "test_installation.py" in workflow
    assert "test_windows_installation.py" in workflow
    assert "test_db_resolution.py" in workflow
    assert "test_schema_migrations.py" in workflow
    assert "test_collect_lease.py" in workflow
    assert "test_ui_write_boundary.py" in workflow
    assert "test_maintenance_safety.py" in workflow
    assert "test_platform_ui_data.py" in workflow
