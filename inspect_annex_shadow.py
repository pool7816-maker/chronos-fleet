"""Read-only source quality/production comparison and compact v10 binding."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import sqlite3
from database import require_database_path
import annex_comparison


def run(database=None):
    path=Path(database or require_database_path()).resolve(strict=True)
    con=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.25)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        return annex_comparison.capture(con,datetime.now(timezone.utc).isoformat(timespec="microseconds"))
    finally:
        con.rollback();con.close()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database")
    parser.add_argument("--write-report",help="Explicit new local report; never overwrite")
    args=parser.parse_args(argv)
    try:
        result=run(args.database)
        if args.write_report:
            with Path(args.write_report).open("x",encoding="utf-8") as f:
                json.dump(result,f,ensure_ascii=False,indent=2)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status":"UNAVAILABLE","error":str(exc),"db_writes":False},ensure_ascii=False))
        return 1


if __name__=="__main__":
    raise SystemExit(main())
