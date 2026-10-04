"""Read-only operational readiness; optional generation publication is TEMP only."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile

from database import require_database_path
from research_observations import digest
import annex_generation as generation
import source_readiness
import annex_sources
import annex_weekly_sampling


def run(database=None, *, publish_temp=False):
    path=Path(database or require_database_path()).resolve(strict=True)
    source=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.25)
    journal=None
    try:
        source.execute("PRAGMA query_only=ON")
        source.execute("BEGIN")
        at=datetime.now(timezone.utc).isoformat(timespec="microseconds")
        readiness=source_readiness.capture(source,at)
        raw=annex_sources.capture_raw(source,at)
        descriptor=generation.descriptor(v1_anchor={"sequence":1,"sha256":"87d31aee7f84ee5567f7cad154ee85cd0935721ab33253d3c6dcc2c360bf6511"})
        journal=sqlite3.connect(":memory:")
        journal.execute("BEGIN");generation.install_temporary(journal);journal.commit()
        journal.execute("BEGIN")
        c=generation.prepare(source,journal,at,descriptor)
        journal.rollback()
        temp_path=None
        proof=None
        if publish_temp:
            # Explicit fresh OS-temporary file. Never copies the operating DB.
            directory=Path(tempfile.mkdtemp(prefix="chronos_generation_"))
            temp_path=directory/"history.db"
            journal.close();journal=sqlite3.connect(temp_path)
            journal.execute("BEGIN");generation.install_temporary(journal);journal.commit()
            proof=generation.publish_temporary(journal,c,expected_raw_sha256=digest(raw))
            journal.execute("PRAGMA query_only=ON");journal.execute("BEGIN")
            assert generation.read(journal,descriptor)==proof
            journal.rollback()
        body={"read_at":at,"source_readiness":readiness,
              "weekly_sampling":annex_weekly_sampling.project(raw,at),
              "generation":descriptor,"candidate_market_state":c["checkpoint"]["payload"]["market_state"],
              "candidate_quality":c["checkpoint"]["payload"]["quality"],
              "temp_history":str(temp_path) if temp_path else None,
              "temporary_full_replay_verified":bool(proof),"operating_db_writes":False,
              "production_connected":False,"execution_authority":False}
        return {"payload":body,"sha256":digest(body)}
    finally:
        if journal:journal.rollback();journal.close()
        source.rollback();source.close()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database")
    p.add_argument("--publish-temp",action="store_true")
    p.add_argument("--write-report",help="Explicit new local JSON; exclusive creation")
    a=p.parse_args(argv)
    try:
        result=run(a.database,publish_temp=a.publish_temp)
        if a.write_report:
            with Path(a.write_report).open("x",encoding="utf-8") as f:
                json.dump(result,f,ensure_ascii=False,indent=2)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except Exception as e:
        print(json.dumps({"status":"UNAVAILABLE","error":str(e),"operating_db_writes":False},ensure_ascii=False))
        return 1

if __name__=="__main__":
    raise SystemExit(main())
