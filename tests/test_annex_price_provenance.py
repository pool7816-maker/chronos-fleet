from datetime import date, datetime
from pathlib import Path
import json

import pytest
import annex_price_provenance as provenance
import inspect_annex_price_provenance as cli
from research_observations import ResearchError, digest
from tests.test_annex_history_writer import db
from tests.test_annex_source_journal import AT


@pytest.mark.parametrize("observed,value,state", [
    (None,100,"UNKNOWN_OR_INVALID_PRICE_ASOF"),("bad",100,"UNKNOWN_OR_INVALID_PRICE_ASOF"),
    ("2026-10-03",100,"NON_TRADING_SESSION"),("2026-10-05",100,"FUTURE_PRICE_ASOF"),
    ("2026-10-01",0,"INVALID_PRICE_VALUE"),("2026-10-01",float("nan"),"INVALID_PRICE_VALUE"),
    ("2026-10-01",100,"KNOWN_DATE_ORIGINAL_LINEAGE_UNVERIFIED")])
def test_classification_never_estimates_original_dates(observed,value,state):
    row=[1,"2026-10-02","QQQ",value,observed]
    assert provenance.classify_price(row,date(2026,10,1))[0]==state
    assert row[4]==observed


def test_inventory_same_snapshot_dates_only_artifact_does_not_certify_repair(db,tmp_path):
    artifact=tmp_path/"prices.json";artifact.write_text('{"price_asof":"2026-10-01","price":100}',encoding="utf-8")
    db.execute("UPDATE portfolio_etf SET price_asof=NULL WHERE ticker='QQQ' AND price_asof=(SELECT MAX(price_asof) FROM portfolio_etf WHERE ticker='QQQ')")
    db.commit()
    with pytest.raises(ResearchError,match="OWNER_TRANSACTION"): provenance.capture(db,AT)
    db.execute("BEGIN");changes=db.total_changes
    result=provenance.capture(db,AT,[artifact])
    db.rollback();p=result["payload"]
    assert db.total_changes==changes and result["sha256"]==digest(p)
    assert p["artifacts"][0]["review_state"]=="UNREVIEWED_ARTIFACT_ONLY"
    assert p["artifacts"][0]["price_semantics"]=="UNKNOWN"
    assert p["repair_candidates_certified"] is p["execution_authority"] is p["db_writes"] is False
    assert p["expected_price_semantics_certified_for_stored_rows"] is False
    assert p["missing_stored_date_sessions"] and all("price" not in row for row in p["rows"])
    assert all(row["original_row_lineage_certified"] is False for row in p["rows"])


def test_cli_missing_db_and_existing_file_hash_are_preserved(db,tmp_path,monkeypatch):
    class Clock:
        @staticmethod
        def now(zone): return datetime.fromisoformat(AT)
    monkeypatch.setattr(cli,"datetime",Clock)
    path=Path(db.execute("PRAGMA database_list").fetchone()[2]);before=path.read_bytes()
    assert cli.run(path)["payload"]["db_writes"] is False and path.read_bytes()==before
    missing=tmp_path/"absent.db"
    with pytest.raises(FileNotFoundError): cli.run(missing)
    assert not missing.exists()


def test_artifact_bounds_duplicate_and_wrong_type(tmp_path):
    file=tmp_path/"sample.csv";file.write_bytes(b"session,close\n2026-10-01,100\n")
    with pytest.raises(ResearchError,match="PATH"): provenance.artifact_inventory([file,file])
    with pytest.raises(ResearchError,match="COUNT"): provenance.artifact_inventory([file]*17)
    with pytest.raises(ResearchError,match="PATH"): provenance.artifact_inventory([tmp_path])
    file=tmp_path/"secret.env";file.write_bytes(b"not-a-price-artifact")
    with pytest.raises(ResearchError,match="PATH"): provenance.artifact_inventory([file])
