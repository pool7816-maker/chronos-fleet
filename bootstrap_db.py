r"""빈 local-dev DB를 명시적으로 생성하는 전용 도구.

운영 공용 DB 생성/복구에는 사용하지 않는다.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
from pathlib import Path

import database
from schema_migrations import apply_migrations


def bootstrap_local_database(path: str | Path) -> Path:
    target = Path(path).resolve()
    if "chronos-fleet-db" in {part.casefold() for part in target.parts}:
        raise RuntimeError("공용 DB bootstrap은 금지됩니다. 백업 복원을 사용하세요.")
    if os.environ.get("CHRONOS_ALLOW_LOCAL_DB", "").strip().lower() \
            not in {"1", "true", "yes", "on"}:
        raise RuntimeError("CHRONOS_ALLOW_LOCAL_DB=1이 필요합니다.")
    if target.exists():
        raise FileExistsError(f"기존 파일을 덮어쓰지 않습니다: {target}")
    if not target.parent.is_dir():
        raise FileNotFoundError(f"부모 디렉터리가 없습니다: {target.parent}")

    created = False
    previous = database.DB_PATH
    try:
        sqlite3.connect(target).close()
        created = True
        database.DB_PATH = str(target)
        database.init_db()
        apply_migrations(backup=False)
        return target
    except Exception:
        if created and target.exists():
            target.unlink()
        raise
    finally:
        database.DB_PATH = previous


def main() -> int:
    parser = argparse.ArgumentParser(description="빈 local-dev Chronos DB 생성")
    parser.add_argument("--path", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.apply:
        print(f"DRY-RUN: 생성 예정 {Path(args.path).resolve()}")
        print("실제 생성: --apply와 CHRONOS_ALLOW_LOCAL_DB=1 필요")
        return 0
    target = bootstrap_local_database(args.path)
    print(f"생성 완료: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
