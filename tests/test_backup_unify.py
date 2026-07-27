# ══════════════════════════════════════════════════════════════════════
# tests/test_backup_unify.py — G-2a 백업 통일 + 무결성 점검
#
# 불변식: 수집 첫 쓰기 전 sqlite backup API 로 백업하고, DB 무결성 실패 시 즉시
# 중단(손상 DB 위 수집 금지). backups/ 단일 경로(shutil.copy2 → backup/ 폐기).
# ══════════════════════════════════════════════════════════════════════

import os
import glob
import sqlite3

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(_ROOT, rel), encoding="utf-8") as f:
        return f.read()


# ── 배선(소스 스캔) ────────────────────────────────────────────────
def test_collect_backup_uses_sqlite_api_not_copy2():
    src = _read("collect_all.py")
    assert "import shutil" not in src, "shutil import 잔존(복사 백업 폐기 안 됨)"
    assert "shutil.copy2(DB_PATH" not in src, "shutil.copy2 복사 잔존"
    assert "_backup_api(keep" in src, "backup_db sqlite API 미호출"
    assert "integrity_check" in src, "무결성 점검 누락"
    assert "BACKUP_FAILURE_ABORT" in src, "백업 실패 정책 플래그 미배선"


def test_backup_runs_before_first_write():
    """백업이 첫 쓰기(save_indicators) 전에 호출돼야 마이그/손상 시 복구 가능."""
    src = _read("collect_all.py")
    backup_pos = src.index("_backup_db(today)")
    assert backup_pos < src.index("n = save_indicators("), \
        "백업이 첫 쓰기 이후로 밀림"
    backfill_call = src.index("_backfill_missing_days(", backup_pos)
    assert backup_pos < backfill_call, \
        "자동 백필이 백업보다 먼저 쓰기 시작함"


# ── _prune 결정적 검증 ─────────────────────────────────────────────
def test_prune_keeps_recent(tmp_path):
    import backup_db as bdb
    bdir = tmp_path / "backups"
    bdir.mkdir()
    for i in range(5):
        (bdir / f"chronos_2026010{i}_120000.db").write_text("x")
    bdb._prune(str(bdir), keep=2)
    assert len(glob.glob(str(bdir / "chronos_*.db"))) == 2


# ── backup_db sqlite API 1회 생성 ──────────────────────────────────
def test_backup_db_creates_consistent_copy(tmp_path, monkeypatch):
    import backup_db as bdb
    db_file = tmp_path / "chronos.db"
    c = sqlite3.connect(db_file)
    c.execute("CREATE TABLE t(x INTEGER)")
    c.execute("INSERT INTO t VALUES (42)")
    c.commit()
    c.close()
    monkeypatch.setattr(bdb, "require_database_path", lambda: str(db_file))
    monkeypatch.setattr(bdb, "get_connection", lambda: sqlite3.connect(db_file))

    dest = bdb.backup_db(keep=5)
    assert dest and os.path.exists(dest)
    assert os.path.dirname(dest).endswith("backups")    # 단일 경로
    # 백업본이 유효 + 데이터 보존
    b = sqlite3.connect(dest)
    assert b.execute("SELECT x FROM t").fetchone()[0] == 42
    b.close()


# ── 무결성 실패 → 즉시 중단(SystemExit) ────────────────────────────
class _FakeCon:
    def __init__(self, integrity="ok"):
        self._i = integrity

    def execute(self, sql, *a):
        outer = self

        class _Cur:
            def fetchone(self_):
                return (outer._i,)
        return _Cur()

    def close(self):
        pass


def test_integrity_failure_aborts(monkeypatch):
    import collect_all
    import backup_db
    monkeypatch.setattr(backup_db, "backup_db", lambda keep=60: None)
    monkeypatch.setattr(collect_all, "get_connection", lambda: _FakeCon("malformed"))
    # N4: SystemExit(프로세스 종료) 폐기 → CollectionFatalError(Streamlit 보호)
    with pytest.raises(collect_all.CollectionFatalError):
        collect_all._backup_db("2026-06-20")


def test_integrity_ok_passes(monkeypatch):
    import collect_all
    import backup_db
    monkeypatch.setattr(backup_db, "backup_db", lambda keep=60: "/tmp/dummy.db")
    monkeypatch.setattr(collect_all, "get_connection", lambda: _FakeCon("ok"))
    collect_all._backup_db("2026-06-20")     # 예외 없이 통과


def test_backup_folder_write_failure_continues_by_default(monkeypatch):
    """백업 폴더 쓰기 실패는 기본(BACKUP_FAILURE_ABORT=False) 계속 — 무결성 ok 시."""
    import collect_all
    import backup_db

    def _boom(keep=60):
        raise OSError("backups/ 쓰기 실패")
    monkeypatch.setattr(backup_db, "backup_db", _boom)
    monkeypatch.setattr(collect_all, "get_connection", lambda: _FakeCon("ok"))
    collect_all._backup_db("2026-06-20")     # 중단 없이 통과(기본 정책)
