"""Explicit public evidence file + same read-only DB; never selects policy values."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from database import require_database_path
from research_observations import read_json, ResearchError
from source_delivery_review import with_calendar
from annex_sources import capture_raw


def run(evidence_path, database=None):
    evidence_path = Path(evidence_path)
    with evidence_path.open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise ResearchError("SOURCE_EVIDENCE_SIZE_LIMIT")
    evidence = read_json(data)
    path = Path(database or require_database_path()).resolve(strict=True)
    con = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.25)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        return with_calendar(capture_raw(con, at), evidence, at)
    finally:
        con.rollback()
        con.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True, help="Explicit reviewed public schedule/page facts; no automatic trust")
    parser.add_argument("--database")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(run(args.evidence, args.database), ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "UNAVAILABLE", "error": str(exc), "db_writes": False}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
