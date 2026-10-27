# ══════════════════════════════════════════════
# 크로노스 함대 — DB 백업 도구 (Phase 14-⓪)
# ──────────────────────────────────────────────
# G드라이브 단일 SQLite 를 마이그/수집 전 안전하게 백업한다.
# - sqlite3 backup API 사용 → 동시 쓰기 중에도 일관된 스냅샷 보장
# - backups/ 에 새 이름으로 저장, 기본 KEEP_ALL(삭제 없이 보관)
#
# 사용:
#   python -X utf8 backup_db.py            # 삭제 없이 모두 보관
#   from backup_db import backup_db; backup_db()
#   양수 keep는 과거 정비 호환용이며 삭제 범위의 별도 승인 때만 사용한다.
# ══════════════════════════════════════════════

import os
import sys
import glob
import sqlite3
from datetime import datetime
from pathlib import Path
import uuid

from database import get_connection, require_database_path

DEFAULT_KEEP = 0  # 사용자 선택 KEEP_ALL; 수집/이관/정비가 공유하는 기본값


def _backup_dir() -> str:
    return os.path.join(os.path.dirname(require_database_path()), "backups")


def _prune(backup_dir: str, keep: int) -> None:
    """오래된 백업을 삭제하고 최근 keep 개만 남긴다."""
    if keep <= 0:
        return
    files = sorted(glob.glob(os.path.join(backup_dir, "chronos_*.db")))
    for old in files[:-keep]:
        try:
            os.remove(old)
            print(f"  오래된 백업 삭제: {os.path.basename(old)}")
        except OSError as e:
            print(f"  [경고] 삭제 실패 {os.path.basename(old)}: {e}")


def backup_db(keep: int = DEFAULT_KEEP) -> str:
    """현재 DB 를 backups/ 로 백업하고 백업 파일 경로를 반환한다.

    DB 경로가 확정되지 않으면 fail-closed. sqlite3 backup API 로 일관성 보장.
    keep=0은 삭제 없음이다. 양수 keep는 삭제를 포함하는 명시 정비 호출이다.
    실패한 새 파일은 증거로 남기며 기존 백업을 교체하지 않는다.
    """
    db_path = require_database_path()

    backup_dir = _backup_dir()
    os.makedirs(backup_dir, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    dest = os.path.join(backup_dir, f"chronos_{ts}_{uuid.uuid4().hex}.db")

    src = get_connection()
    try:
        # Even a forced name collision must never open an existing backup for write.
        with open(dest, "xb"):
            pass
        dst = sqlite3.connect(Path(dest).as_uri() + "?mode=rw", uri=True)
        try:
            with dst:
                src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()

    size_mb = os.path.getsize(dest) / (1024 * 1024)
    print(f"[backup_db] 백업 생성: {dest} ({size_mb:.1f} MB)")
    _prune(backup_dir, keep)
    return dest


if __name__ == "__main__":
    keep = DEFAULT_KEEP
    if len(sys.argv) > 1:
        try:
            keep = int(sys.argv[1])
        except ValueError:
            print(f"[backup_db] keep 인자 무시 (정수 아님): {sys.argv[1]}")
    backup_db(keep=keep)
