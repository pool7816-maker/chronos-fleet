from copy import deepcopy
from datetime import datetime,timezone
import hashlib
import json
import sqlite3
from pathlib import Path
import pytest

from research_observations import ResearchError,digest
import annex_generation as ag
import annex_generation_binding as binding
import decision_evidence as evidence
import source_readiness
import source_page_evidence as pages
import annex_runtime_archive as archive
import annex_runtime_registry as registry
import research_account_artifacts as account_artifacts
import v2_account_replay
import research_artifacts
from chronos_mcp.artifacts import ArtifactCatalog
from tests.test_annex_source_journal import seed,AT


def test_source_readiness_owns_one_read_only_snapshot_and_no_guessed_dates(tmp_path):
    path=tmp_path/"source.db";c=sqlite3.connect(path);seed(c)
    c.execute("INSERT INTO market_indicators(date,keyword,value) VALUES('2026-10-02','ERP',3.0)")
    c.execute("INSERT INTO indicator_meta VALUES('2026-10-02','ERP','fixture','ERP',NULL,'2026-10-02T09:00:00+09:00','run-1','ok',NULL,NULL)")
    c.commit()
    before=path.read_bytes();c.execute("PRAGMA query_only=ON");c.execute("BEGIN")
    r=source_readiness.capture(c,AT)
    c.rollback();c.close()
    assert r["payload"]["components"]["ERP"]["current_observation"] is None
    assert "OBSERVATION_UNVERIFIED" in r["payload"]["components"]["ERP"]["current_issues"]
    assert path.read_bytes()==before
    assert r["payload"]["db_writes"] is False

def test_frozen_page_facts_do_not_grant_stale_permission_or_certify_values():
    raw={"rows":{"indicator_meta":[]}}
    for name,(series,_) in pages.SOURCES.items():
        fact=json.loads(pages.PATH.read_text(encoding="utf-8"))["sources"][name]
        raw["rows"]["indicator_meta"].append(["2026-10-04",name,"fred",series,fact["observation_date"],
                            "2026-10-04T04:00:00+00:00","run","ok",None,None])
    r=pages.compare(raw,"2026-10-04T05:30:00+00:00")["payload"]
    assert all(v["state"]=="MATCH_DATE_ONLY" and not v["freshness_permission_granted"] and not v["value_equality_checked"] for v in r["sources"].values())
    old=pages.compare(raw,"2026-10-01T05:30:00+00:00")["payload"]
    assert all(v["state"]=="EVIDENCE_NOT_YET_KNOWN" for v in old["sources"].values())

def test_durable_archive_is_explicit_exclusive_and_matches_external_manifest(tmp_path,monkeypatch):
    monkeypatch.setattr(archive,"ROOT",tmp_path/"archives")
    pack,_=registry.manifest()
    assert archive.archive_v1(pack["sha256"])["status"]=="DRY_RUN"
    assert not archive.ROOT.exists()
    r=archive.archive_v1(pack["sha256"],apply=True)
    assert registry.verify_bundle(r["target"],pack["sha256"])==pack
    assert archive.archive_v1(pack["sha256"],apply=True)["filesystem_writes"] is False
    with pytest.raises(ResearchError,match="MANIFEST_CHANGED"):archive.archive_v1("0"*64,apply=True)

def test_account_artifact_reuses_existing_bounded_advisor_query_read(tmp_path):
    s=account_artifacts.example();result=v2_account_replay.replay(s)
    raw=account_artifacts.build(s,result)
    parsed=research_artifacts.read_artifact(raw,recompute=True)
    assert parsed["account_result"]==result
    path=tmp_path/(hashlib.sha256(raw).hexdigest()+".zip");path.write_bytes(raw)
    catalog=ArtifactCatalog(tmp_path);sel=catalog.query("RESEARCH_ARTIFACT")
    record=sel.records[0].metadata
    assert record["artifact_type"]=="ACCOUNT_PATH_RESEARCH"
    r=catalog.read(sel,record["record_id"])
    assert r["body_read"] and not r["instructions_from_source_allowed"]
    assert r["result_calculation_verified_on_read"] is False

def test_generation_production_packet_and_m1_plan_binding_same_snapshot(temp_db):
    from database import require_database_path
    path=Path(require_database_path())
    before=path.read_bytes()
    s=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
    s.execute("PRAGMA query_only=ON");s.execute("BEGIN")
    j=sqlite3.connect(":memory:");j.execute("BEGIN");ag.install_temporary(j);j.commit()
    at=datetime.now(timezone.utc).isoformat();g=ag.descriptor()
    j.execute("BEGIN");c=ag.prepare(s,j,at,g);j.rollback()
    ag.publish_temporary(j,c,expected_raw_sha256=c["batch"]["payload"]["raw_sha256"])
    e=evidence.capture(s,event_id="test-only",question="M1 snapshot",request={"kind":"M1_TRANSITION"},captured_at=at)
    old=deepcopy(e);j.execute("BEGIN")
    ref=binding.capture(s,j,g,e)
    assert e==old
    assert ref["payload"]["packet_id"]==e["packet_id"] and ref["payload"]["plan_id"]==e["plan_id"]
    assert ref["payload"]["state"]=="BLOCKED_DATA"
    assert ref["payload"]["comparison"]=="NOT_COMPARABLE_BLOCKED_DATA"
    assert not ref["payload"]["production_packet_mutated"]
    bad=deepcopy(e);bad["payload"]["packet"]["market"]["market_state"]="Red"
    with pytest.raises(ResearchError,match="EVIDENCE_HASH"):binding.capture(s,j,g,bad)
    j.rollback();j.close();s.rollback();s.close()
    assert path.read_bytes()==before
