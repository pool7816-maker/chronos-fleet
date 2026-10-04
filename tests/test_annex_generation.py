from copy import deepcopy
import sqlite3
import pytest
from tests.test_annex_source_journal import seed, AT, LATER, LIMITS
import annex_generation as ag
import annex_sources
from research_observations import ResearchError, digest

@pytest.fixture
def books(tmp_path):
    source = sqlite3.connect(":memory:")
    seed(source)
    source.execute("UPDATE indicator_meta SET source_series='IHLIDXUS',observation_date=date(observation_date,'-1 day') WHERE keyword='INDEED_POSTINGS'")
    source.commit()
    journal = sqlite3.connect(tmp_path/"generation.db")
    journal.execute("BEGIN")
    ag.install_temporary(journal)
    journal.commit()
    yield source,journal
    source.close()
    journal.close()

def prepare(books, at=AT, generation=None):
    s,j = books
    s.execute("BEGIN");j.execute("BEGIN")
    try:
        return ag.prepare(s,j,at,generation or ag.descriptor(LIMITS))
    finally:
        s.rollback();j.rollback()

def publish(books,candidate):
    return ag.publish_temporary(books[1],candidate,expected_raw_sha256=candidate["batch"]["payload"]["raw_sha256"])

def read(books,g):
    j=books[1];j.execute("BEGIN")
    try:return ag.read(j,g)
    finally:j.rollback()

def test_friday_adapter_has_distinct_identity_and_v1_untouched(books):
    s,j=books
    before=annex_sources.producer_identity()
    c=prepare(books)
    assert c["batch"]["payload"]["sampling"]["payload"]["sampling_state"]=="READY"
    assert c["batch"]["payload"]["snapshot"]["quality"]["indeed"]=="VALID"
    r=publish(books,c)
    assert read(books,c["generation"])==r
    assert before==annex_sources.producer_identity()
    assert j.execute("SELECT name FROM sqlite_master WHERE name LIKE 'annex_shadow_%'").fetchall()==[]
    assert s.execute("SELECT x FROM preserved").fetchone()[0]=="original"
    assert r["publication"]["production_connected"] is False

def test_unset_freshness_and_unknown_initialization_are_not_seeded_from_v1(books):
    c=prepare(books,generation=ag.descriptor(v1_anchor={"sequence":1,"sha256":"a"*64}))
    p=publish(books,c)["checkpoint"]["payload"]
    assert p["latched"]["indeed"]=="UNKNOWN" and p["market_state"]=="BLOCKED_DATA"
    assert c["generation"]["payload"]["initialization"]=="UNKNOWN_NOT_V1_STATE_COPY"

def test_same_read_does_not_increase_observations_or_events(books):
    c=prepare(books);a=publish(books,c)
    b=publish(books,prepare(books,LATER))
    assert a==b
    assert books[1].execute("SELECT COUNT(*) FROM ag_checkpoint").fetchone()[0]==1

def test_stale_concurrent_candidate_rejected_and_nothing_partly_written(books):
    a=prepare(books)
    stale=deepcopy(a)
    publish(books,a)
    s=books[0]
    s.execute("UPDATE market_indicators SET value=value+.01 WHERE keyword='MOVE'")
    s.commit()
    newer=prepare(books,LATER)
    stale["batch"]=newer["batch"];stale["checkpoint"]=newer["checkpoint"]
    before=books[1].execute("SELECT COUNT(*) FROM ag_record").fetchone()[0]
    with pytest.raises(ResearchError,match="HEAD_CHANGED"):publish(books,stale)
    assert books[1].execute("SELECT COUNT(*) FROM ag_record").fetchone()[0]==before

def test_source_drift_and_forged_checkpoint_rejected(books):
    c=prepare(books)
    with pytest.raises(ResearchError,match="SOURCE_CHANGED"):
        ag.publish_temporary(books[1],c,expected_raw_sha256="0"*64)
    bad=deepcopy(c);bad["checkpoint"]["payload"]["market_state"]="Red"
    bad["checkpoint"]["sha256"]=digest(bad["checkpoint"]["payload"])
    with pytest.raises(ResearchError,match="CANDIDATE_MISMATCH"):publish(books,bad)
    assert books[1].execute("SELECT COUNT(*) FROM ag_head").fetchone()[0]==0

@pytest.mark.parametrize("table,key",[("ag_generation","id"),("ag_record","sha"),("ag_batch","sha"),("ag_checkpoint","sha"),("ag_publication","sha")])
def test_generation_immutable_and_replace_safe(books,table,key):
    c=prepare(books);publish(books,c);j=books[1]
    with pytest.raises(sqlite3.IntegrityError):j.execute(f"DELETE FROM {table}")
    j.rollback()
    with pytest.raises(sqlite3.IntegrityError):j.execute(f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}")
    j.rollback()

def test_missing_publication_and_policy_change_fail_closed(books):
    c=prepare(books);publish(books,c);j=books[1]
    j.execute("DROP TRIGGER ag_publication_delete")
    j.execute("DELETE FROM ag_publication");j.commit()
    with pytest.raises(ResearchError,match="SCHEMA_UNAVAILABLE"):read(books,c["generation"])

def test_operating_location_and_attached_database_cannot_install(tmp_path):
    j=sqlite3.connect(":memory:")
    j.execute("ATTACH DATABASE ':memory:' AS other");j.execute("BEGIN")
    with pytest.raises(ResearchError,match="TEMP_DATABASE_ONLY"):ag.install_temporary(j)
    j.close()
