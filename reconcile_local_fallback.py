r"""로컬 폴백 DB와 공용 DB의 사용자 입력 차이를 읽기 전용으로 대조한다.

사용:
    python -X utf8 reconcile_local_fallback.py
    python -X utf8 reconcile_local_fallback.py --local D:\...\chronos.db

Phase 31-A에서는 자동 병합/삭제 기능을 의도적으로 제공하지 않는다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Iterable

from database import require_database_path


_SUMMARY_TABLES = (
    "market_indicators",
    "trades",
    "manual_indicators",
    "portfolio_daily_state",
    "portfolio_snapshot_meta",
    "regime_log",
)
_USER_TABLE_COLUMNS = {
    "trades": (
        "date", "ticker", "action", "quantity", "price", "amount_krw", "memo"),
    "manual_indicators": ("date", "keyword", "value", "memo"),
}
_USER_KEY_COLUMNS = {
    "trades": ("date", "ticker", "action", "quantity"),
    "manual_indicators": ("date", "keyword"),
}


def _legacy_local_path() -> Path:
    here = Path(__file__).resolve()
    repo = next((p for p in (here.parent, *here.parents)
                 if p.name.casefold() == "chronos-fleet"), here.parent)
    return repo / "data" / "chronos.db"


def _readonly_connection(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise FileNotFoundError(path)
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _table_exists(con: sqlite3.Connection, table: str) -> bool:
    return con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone() is not None


def _columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in con.execute(f'PRAGMA table_info("{table}")')}


def _summary(con: sqlite3.Connection, table: str) -> dict:
    if not _table_exists(con, table):
        return {"exists": False, "rows": 0, "max_date": None}
    cols = _columns(con, table)
    max_date = con.execute(
        f'SELECT MAX(date) FROM "{table}"').fetchone()[0] if "date" in cols else None
    rows = con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
    return {"exists": True, "rows": rows, "max_date": max_date}


def _rows(
    con: sqlite3.Connection,
    table: str,
    columns: Iterable[str],
) -> set[tuple]:
    columns = tuple(columns)
    if not _table_exists(con, table) or not set(columns) <= _columns(con, table):
        return set()
    select = ", ".join(f'"{column}"' for column in columns)
    return {tuple(row) for row in con.execute(f'SELECT {select} FROM "{table}"')}


def compare_databases(shared_path: str | Path, local_path: str | Path) -> dict:
    """두 DB를 mode=ro로 열어 요약과 local-only 사용자 행을 반환한다."""
    shared = Path(shared_path).resolve()
    local = Path(local_path).resolve()
    if shared == local:
        raise ValueError("shared와 local 경로가 같습니다.")

    before = {
        "shared": {"size": shared.stat().st_size,
                   "mtime_ns": shared.stat().st_mtime_ns,
                   "sha256": _sha256(shared)},
        "local": {"size": local.stat().st_size,
                  "mtime_ns": local.stat().st_mtime_ns,
                  "sha256": _sha256(local)},
    }
    with closing(_readonly_connection(shared)) as shared_con, \
            closing(_readonly_connection(local)) as local_con:
        tables = {
            table: {
                "shared": _summary(shared_con, table),
                "local": _summary(local_con, table),
            }
            for table in _SUMMARY_TABLES
        }
        local_only = {}
        local_only_keys = {}
        changed_same_key = {}
        for table, columns in _USER_TABLE_COLUMNS.items():
            shared_rows = _rows(shared_con, table, columns)
            local_rows = _rows(local_con, table, columns)
            rows = sorted(
                local_rows - shared_rows,
                key=lambda row: tuple("" if value is None else str(value)
                                      for value in row),
            )
            local_only[table] = [dict(zip(columns, row)) for row in rows]
            key_indexes = tuple(columns.index(column)
                                for column in _USER_KEY_COLUMNS[table])
            shared_keys = {
                tuple(row[index] for index in key_indexes)
                for row in shared_rows
            }
            business_only = [
                row for row in rows
                if tuple(row[index] for index in key_indexes) not in shared_keys
            ]
            same_key = [row for row in rows if row not in business_only]
            local_only_keys[table] = [
                dict(zip(columns, row)) for row in business_only]
            changed_same_key[table] = [
                dict(zip(columns, row)) for row in same_key]

    after = {
        "shared": {"size": shared.stat().st_size,
                   "mtime_ns": shared.stat().st_mtime_ns,
                   "sha256": _sha256(shared)},
        "local": {"size": local.stat().st_size,
                  "mtime_ns": local.stat().st_mtime_ns,
                  "sha256": _sha256(local)},
    }
    if before != after:
        raise RuntimeError("대조 중 DB 파일이 변경되었습니다. 수집 종료 후 다시 실행하세요.")

    needs_review = any(local_only_keys.values())
    return {
        "shared_path": str(shared),
        "local_path": str(local),
        "identity": before,
        "tables": tables,
        "local_only_user_rows": local_only,
        "local_only_business_rows": local_only_keys,
        "changed_rows_with_same_key": changed_same_key,
        "conclusion": "REVIEW_REQUIRED" if needs_review else "NO_USER_DATA_TO_MERGE",
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="공용 DB와 과거 로컬 폴백 DB를 읽기 전용 대조")
    parser.add_argument("--shared", help="공용 DB 경로(기본: database resolver)")
    parser.add_argument("--local", help="로컬 폴백 DB 경로")
    args = parser.parse_args()

    shared = Path(args.shared or require_database_path())
    local = Path(args.local) if args.local else _legacy_local_path()
    report = compare_databases(shared, local)
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 2 if report["conclusion"] == "REVIEW_REQUIRED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
