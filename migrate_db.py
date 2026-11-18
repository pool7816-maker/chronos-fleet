"""명시적 DB schema migration CLI.

status/plan은 읽기 전용이며, DDL은 ``--apply``에서만 수행한다.
"""

from __future__ import annotations

import argparse
import json

from database import get_database_status
from schema_migrations import (
    MIGRATIONS,
    SchemaMigrationError,
    apply_migrations,
    inspect_schema,
)


def _payload(status) -> dict:
    return {
        "compatible": status.compatible,
        "current_version": status.current_version,
        "expected_version": status.expected_version,
        "pending_versions": list(status.pending_versions),
        "required_pending_versions": [m.version for m in MIGRATIONS
                                      if m.required_for_runtime and m.version in status.pending_versions],
        "optional_pending_versions": [m.version for m in MIGRATIONS
                                      if not m.required_for_runtime and m.version in status.pending_versions],
        "issues": list(status.issues),
        "reason": status.reason,
    }


def selected_migrations(status, only=None):
    """Select one independent broker extension on a verified financial schema."""
    if only is None:
        return MIGRATIONS
    if only not in (15, 16, 17, 18) or not status.compatible or any(version <= 14 for version in status.pending_versions):
        raise SchemaMigrationError("Single broker migration requires verified complete v14 financial schema")
    return tuple(migration for migration in MIGRATIONS
                 if migration.version not in status.pending_versions or migration.version == only)


def main() -> int:
    parser = argparse.ArgumentParser(description="Chronos DB schema migration")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--status", action="store_true", help="현재 버전 확인(읽기 전용)")
    mode.add_argument("--plan", action="store_true", help="적용 계획 확인(읽기 전용)")
    mode.add_argument("--apply", action="store_true", help="백업 후 migration 적용")
    parser.add_argument("--only", type=int, help="검증된 v14 이상에서 독립 선택 이관 15~18 중 하나만 계획·적용")
    args = parser.parse_args()
    if args.status and args.only is not None:
        parser.error("--only is used with --plan or --apply")

    db_status = get_database_status()
    if not db_status.target:
        print(json.dumps({
            "ok": False,
            "error": db_status.message,
            "candidates": list(db_status.candidates),
        }, ensure_ascii=False, indent=2))
        return 1

    try:
        status = inspect_schema()
        if args.status:
            print(json.dumps({
                "db": db_status.target.path,
                **_payload(status),
            }, ensure_ascii=False, indent=2))
            return 0 if status.compatible else 2

        if args.plan:
            selected = selected_migrations(status, args.only)
            planned = [
                {"version": migration.version,
                 "name": migration.name,
                 "required_for_runtime": migration.required_for_runtime,
                 "checksum": migration.checksum}
                for migration in selected
                if migration.version in status.pending_versions
            ]
            print(json.dumps({
                "db": db_status.target.path,
                **_payload(status),
                "plan": planned,
                "writes": False,
            }, ensure_ascii=False, indent=2))
            return 0 if not status.issues else 1

        apply_migrations(migrations=selected_migrations(status, args.only), backup=True)
        result = inspect_schema()
        print(json.dumps({
            "db": db_status.target.path,
            **_payload(result),
            "applied": True,
        }, ensure_ascii=False, indent=2))
        return 0
    except SchemaMigrationError as exc:
        print(json.dumps({"ok": False, "error": str(exc)},
                         ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
