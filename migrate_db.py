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


def main() -> int:
    parser = argparse.ArgumentParser(description="Chronos DB schema migration")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--status", action="store_true", help="현재 버전 확인(읽기 전용)")
    mode.add_argument("--plan", action="store_true", help="적용 계획 확인(읽기 전용)")
    mode.add_argument("--apply", action="store_true", help="백업 후 migration 적용")
    args = parser.parse_args()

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
            planned = [
                {"version": migration.version,
                 "name": migration.name,
                 "required_for_runtime": migration.required_for_runtime,
                 "checksum": migration.checksum}
                for migration in MIGRATIONS
                if migration.version in status.pending_versions
            ]
            print(json.dumps({
                "db": db_status.target.path,
                **_payload(status),
                "plan": planned,
                "writes": False,
            }, ensure_ascii=False, indent=2))
            return 0 if not status.issues else 1

        result = apply_migrations(backup=True)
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
