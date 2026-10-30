"""Explicit read-only legacy cash evidence review; no migration or normalization."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from analyzers.account_ledger_review import capture, review, LedgerReviewError
from replay_usd_account import write_private_report

RETIRED = "g:/내 드라이브/chronos-fleet-db/chronos.db"


def _not_retired(path):
    if str(path).replace("\\", "/").casefold() == RETIRED:
        raise LedgerReviewError("RETIRED_DATABASE_FORBIDDEN")


def run(database=None, end=None, *, import_source=None, expected_import_sha256=None):
    if bool(import_source) != bool(expected_import_sha256):
        raise LedgerReviewError("IMPORT_SOURCE_AND_HASH_REQUIRED_TOGETHER")
    source_bytes = None
    if import_source:
        source_path = Path(import_source).resolve(strict=True)
        if source_path.suffix.lower() != ".py" or source_path.stat().st_size > 1_000_000:
            raise LedgerReviewError("IMPORT_SOURCE_FORMAT_OR_SIZE")
        with source_path.open("rb") as stream:
            source_bytes = stream.read(1_000_001)
    if database:
        _not_retired(database)
    from database import require_database_path
    path = Path(database or require_database_path()).resolve(strict=True)
    _not_retired(path)
    con = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.25)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        cutoff = end or datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
        rows = capture(con)
        result = review(rows, cutoff)
        if source_bytes is not None:
            from analyzers.historical_trade_origin import compare
            result["historical_origin"] = compare(source_bytes, expected_import_sha256, rows, cutoff)
        return result
    finally:
        con.rollback()
        con.close()


def main(argv=None):
    from database import DatabaseUnavailable
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database")
    p.add_argument("--end")
    p.add_argument("--write-review")
    p.add_argument("--import-source")
    p.add_argument("--expected-import-sha256")
    args = p.parse_args(argv)
    try:
        result = run(args.database, args.end, import_source=args.import_source,
                     expected_import_sha256=args.expected_import_sha256)
        if args.write_review:
            write_private_report(args.write_review, result)
        print(json.dumps({"status": result["state"], "rows_through_end": result["rows_through_end"],
                          "unclassified_cash_rows": result["unclassified_cash_rows"],
                          "hint_counts": result["hint_counts"], "source_sha256": result["source_sha256"],
                          "db_writes": False, "normalization_authorized": False}, ensure_ascii=False))
        return 0
    except (ValueError, OSError, sqlite3.Error, DatabaseUnavailable):
        print(json.dumps({"status": "UNAVAILABLE", "error": "LEDGER_REVIEW_UNAVAILABLE", "db_writes": False}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
