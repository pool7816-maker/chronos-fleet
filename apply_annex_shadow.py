"""One initial BLOCKED_DATA diagnostic; default preview, no collection/API."""
import argparse
import json
import uuid

from research_observations import ResearchError
import annex_shadow_runtime as runtime
import collect_lease
from database import require_database_target
from schema_migrations import require_schema_compatible
from backup_db import backup_db


def apply_initial(expected_source_sha256):
    require_database_target(write=True)
    collect_lease.assert_primary_writer()
    require_schema_compatible()
    before = runtime.preview()
    if before["source_sha256"] != expected_source_sha256:
        raise ResearchError("ANNEX_SOURCE_CHANGED")
    if before["sequence"] != 1 or before["market_state"] != "BLOCKED_DATA":
        raise ResearchError("ANNEX_DIAGNOSTIC_INITIAL_BLOCKED_ONLY")
    # Backup preflight precedes the diagnostic write; never auto-migrate here.
    backup = backup_db(keep=60)
    if not backup:
        raise ResearchError("ANNEX_SHADOW_BACKUP_FAILED")
    source = "test" if require_database_target().mode == "local_dev" else "cli_manual"
    event_id = "shadow-diagnostic-" + uuid.uuid4().hex
    with collect_lease.collection_lease(source=source, run_id=event_id) as token:
        result = runtime.publish_existing(token, diagnostic=True, expected_source_sha256=expected_source_sha256)
    return {**result, "backup": backup, "diagnostic_event_id": event_id}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--expected-source-sha256")
    args = parser.parse_args(argv)
    if args.apply and (not args.expected_source_sha256 or len(args.expected_source_sha256) != 64
                       or any(c not in "0123456789abcdef" for c in args.expected_source_sha256)):
        parser.error("--apply requires preview --expected-source-sha256")
    try:
        result = apply_initial(args.expected_source_sha256) if args.apply else runtime.preview()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "REJECTED", "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
