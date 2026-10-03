"""Read-only price/date inventory with optional explicit local artifacts, never backfills."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from annex_price_provenance import capture
from database import require_database_path


def run(database=None, artifacts=()):
    path = Path(database or require_database_path()).resolve(strict=True)
    con = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.25)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        return capture(con, datetime.now(timezone.utc).isoformat(timespec="microseconds"), artifacts)
    finally:
        con.rollback()
        con.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database")
    parser.add_argument("--artifact", action="append", default=[])
    args = parser.parse_args(argv)
    try:
        print(json.dumps(run(args.database, args.artifact), ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "UNAVAILABLE", "error": str(exc), "db_writes": False}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
