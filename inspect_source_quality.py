"""Explicit RO source review; optional pinned existing research, never acquisition."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from source_quality_review import capture, load_candidate
from research_observations import ResearchError
from replay_usd_account import write_private_report


def _check_database(path):
    if str(path).replace("\\", "/").casefold() == "g:/내 드라이브/chronos-fleet-db/chronos.db":
        raise ResearchError("QUALITY_RETIRED_DATABASE_FORBIDDEN")


def run(database=None, *, candidate_directory=None, expected_receipt_sha256=None, read_at=None):
    if bool(candidate_directory) != bool(expected_receipt_sha256):
        raise ResearchError("QUALITY_CANDIDATE_AND_HASH_REQUIRED")
    candidate = load_candidate(candidate_directory, expected_receipt_sha256) if candidate_directory else None
    if database:
        _check_database(database)
    from database import require_database_path
    path = Path(database or require_database_path()).resolve(strict=True)
    _check_database(path)
    con = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.25)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        return capture(con, read_at or datetime.now(timezone.utc).isoformat(timespec="microseconds"), candidate)
    finally:
        con.rollback()
        con.close()


def main(argv=None):
    from database import DatabaseUnavailable
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database")
    p.add_argument("--candidate-directory")
    p.add_argument("--expected-receipt-sha256")
    p.add_argument("--write-review")
    args = p.parse_args(argv)
    try:
        result = run(args.database, candidate_directory=args.candidate_directory,
                     expected_receipt_sha256=args.expected_receipt_sha256)
        if args.write_review:
            write_private_report(args.write_review, result)
        payload = result["payload"]
        print(json.dumps({"status": payload["state"], "read_at": payload["read_at"],
            "source_sha256": payload["source_sha256"], "result_sha256": result["sha256"],
            "summary": payload["summary"], "source_states": {k: v["state"] for k, v in payload["delivery"]["payload"]["sources"].items()},
            "freshness_policy_status": "UNSET", "price_repair_authorized": False,
            "db_writes": False, "external_network_used": False}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, DatabaseUnavailable):
        print(json.dumps({"status": "UNAVAILABLE", "error": "SOURCE_QUALITY_REVIEW_UNAVAILABLE",
                          "db_writes": False, "external_network_used": False}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
