# ══════════════════════════════════════════════
# 크로노스 함대 — DB 백업 도구 (Phase 14-⓪)
# ──────────────────────────────────────────────
# G드라이브 단일 SQLite 를 마이그/수집 전 안전하게 백업한다.
# - sqlite3 backup API 사용 → 동시 쓰기 중에도 일관된 스냅샷 보장
# - backups/chronos_YYYYMMDD_HHMMSS.db 로 저장, 최근 KEEP 개만 유지
#
# 사용:
#   python -X utf8 backup_db.py            # 기본 10개 유지
#   python -X utf8 backup_db.py 20         # 20개 유지
#   from backup_db import backup_db; backup_db(keep=10)
# ══════════════════════════════════════════════

import os
import sys
import glob
import sqlite3
from datetime import datetime

from database import DB_PATH

DEFAULT_KEEP = 10


def _backup_dir() -> str:
    return os.path.join(os.path.dirname(DB_PATH), "backups")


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


def backup_db(keep: int = DEFAULT_KEEP) -> str | None:
    """현재 DB 를 backups/ 로 백업하고 백업 파일 경로를 반환한다.

    DB 가 없으면 None 반환. sqlite3 backup API 로 일관성 보장.
    """
    if not os.path.exists(DB_PATH):
        print(f"[backup_db] DB 파일 없음 — 백업 생략: {DB_PATH}")
        return None

    backup_dir = _backup_dir()
    os.makedirs(backup_dir, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = os.path.join(backup_dir, f"chronos_{ts}.db")

    src = sqlite3.connect(DB_PATH)
    try:
        dst = sqlite3.connect(dest)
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
