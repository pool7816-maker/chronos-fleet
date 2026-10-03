"""Explicit read-only shadow audit CLI; default prints only a compact receipt.

No collection, writer lease, migration, DB creation, private source export or
production activation. An anchor must come from a separately trusted earlier
audit; the tool never auto-trusts a pin stored alongside the journal.
"""
import argparse
import json
from pathlib import Path
import sqlite3

from research_observations import ResearchError, read_json, encode
import annex_history as history


def run(database, anchor=None):
    path = Path(database).resolve(strict=True)
    if not path.is_file():
        raise ResearchError("ANNEX_AUDIT_DATABASE_REQUIRED")
    pin = None
    if anchor is not None:
        raw = Path(anchor).read_bytes()
        if len(raw) > 4096:
            raise ResearchError("ANNEX_AUDIT_PIN_SIZE")
        pin = read_json(raw)
    con = sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        result = history.audit(con,pin)
        return {"state": "VERIFIED" if result["checkpoint"] else "EMPTY", "receipt": result["receipt"],
                "writes": False, "production_connected": False, "execution_authority": False}
    finally:
        con.rollback()
        con.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only Annex shadow full audit")
    parser.add_argument("--database", required=True)
    parser.add_argument("--anchor", help="External trusted pin JSON: sequence and sha256")
    parser.add_argument("--write-receipt", help="Explicit new compact receipt file; never overwrites")
    args = parser.parse_args(argv)
    try:
        result = run(args.database,args.anchor)
        if args.write_receipt:
            # O_EXCL semantics: existing evidence is never replaced.
            with Path(args.write_receipt).open("xb") as output:
                output.write(encode(result))
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except (ResearchError, ValueError, KeyError, TypeError, OSError, sqlite3.DatabaseError) as exc:
        print(json.dumps({"ok":False,"error":str(exc),"db_writes":False},ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
