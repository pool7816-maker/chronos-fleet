from copy import deepcopy
import hashlib
import io
import sqlite3
import zipfile
from datetime import datetime,timezone
from pathlib import Path
import pytest
from research_observations import ResearchError,digest,encode
import annex_generation_reference as reference
import annex_generation_history as history
import annex_generation_schema as schema
import annex_generation_runtime as runtime
import v2_account_replay as account
import v2_research_robustness as robust
import research_account_artifacts as examples
import research_bundle_artifacts as bundles
import research_artifacts
from tests.test_annex_source_journal import seed,AT,LIMITS
from tests.test_annex_history_writer import lease_db


def generation_db():
    c=sqlite3.connect(":memory:");seed(c);c.commit();c.execute("BEGIN");schema.apply_temporary(c);c.commit()
    return c


def publish(c,g,at=AT):
    rt=runtime.manifest(g)[0]["sha256"]
    c.execute("BEGIN")
    try:p=history.prepare(c,at,g,rt)
    finally:c.rollback()
    return history.publish_temporary(c,p),rt


def test_new_generation_same_owner_reference_has_whole_audit_and_compact_readset():
    from decision_snapshot import capture_reads
    c=generation_db();g=history.descriptor(LIMITS);r,rt=publish(c,g)
    c.execute("PRAGMA query_only=ON");c.execute("BEGIN")
    with capture_reads(c) as scope:
        ref=reference.capture_reference(scope.connection,AT,generation=g,runtime_sha256=rt,budget_seconds=8)
        assert ref["state"] in ("MATCH","BLOCKED_DATA"),ref
        assert ref["audit_sha256"]==r["receipt"]["sha256"]
        assert any(q.get("kind")=="VERIFIED_GENERATION_REPLAY_DIGEST" for q in scope.queries)
        assert not any("agop_event" in q["sql"] for q in scope.queries)
    assert ref["history_authenticated"] is False and ref["production_connected"] is False
    c.rollback();c.close()


def test_new_generation_source_change_wrong_pin_and_ambiguous_selection():
    c=generation_db();g=history.descriptor(LIMITS);r,rt=publish(c,g)
    c.execute("UPDATE market_indicators SET value=value+1 WHERE keyword='MOVE'");c.commit();c.execute("BEGIN")
    ref=reference.capture_reference(c,AT,generation=g,runtime_sha256=rt,budget_seconds=8)
    assert ref["state"]=="SOURCE_CHANGED",ref
    bad=reference.capture_reference(c,AT,generation=g,pin={"sequence":1,"sha256":"f"*64},budget_seconds=8)
    assert bad["state"]=="UNAVAILABLE" and "PIN_MISMATCH" in bad["reason_code"]
    c.rollback();publish(c,history.descriptor())
    c.execute("BEGIN");ref=reference.capture_reference(c,AT,budget_seconds=8)
    assert ref["reason_code"]=="EXPLICIT_GENERATION_SELECTION_REQUIRED"
    c.rollback();c.close()


def test_missing_v11_no_file_or_schema_write_and_strict_ref():
    c=sqlite3.connect(":memory:");c.execute("BEGIN")
    ref=reference.capture_reference(c,AT)
    assert ref["reason_code"]=="OPTIONAL_V11_NOT_INSTALLED"
    assert not c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    bad={**ref,"execution_authority":True}
    with pytest.raises(ResearchError):reference.validate_reference(bad)
    c.rollback();c.close()


def test_delay_preserves_original_order_fixed_quantity_and_real_settlement():
    s=examples.example();s["contract"]=account.DELAY_CONTRACT;s["execution_delay_sessions"]=1
    r=account.replay(s);rows=[r["payload"] for r in r["payload"]["rows"]]
    delayed=[f for f in rows[0]["fills"] if f["status"]=="DELAY_PENDING"]
    assert delayed
    f=next(f for f in rows[1]["fills"] if f["status"]=="FILLED")
    original=next(o for o in delayed if o["ticker"]==f["ticker"])
    assert f["quantity"]==original["quantity"] and f["limit"]==original["limit"]
    assert f["created_at"]==s["foundation"]["frames"][0]["decision_at"]
    assert f["executed_on"]=="2026-09-23"
    assert all(row["cash_usd"]>=0 for row in rows)
    end=examples.example();end.update(contract=account.DELAY_CONTRACT,execution_delay_sessions=2,strategy_mode="BENCHMARK_BUY_AND_HOLD",target_weights={"QQQ":1.})
    assert account.replay(end)["payload"]["rows"][-1]["payload"]["deferred_orders"]  # Never fabricate a later fill.


def test_delay_buy_rechecks_later_risk_restriction_and_zero_is_legacy_parity():
    s=examples.example();legacy=account.replay(s)
    d=deepcopy(s);d.update(contract=account.DELAY_CONTRACT,execution_delay_sessions=0)
    z=account.replay(d)
    assert [r["payload"]["nav_usd"] for r in legacy["payload"]["rows"]]==[r["payload"]["nav_usd"] for r in z["payload"]["rows"]]
    d["execution_delay_sessions"]=1;d["foundation"]["frames"][1]["signals"]["data_ready"]=False
    r=account.replay(d)
    assert any(f["status"]=="BLOCKED_CURRENT_INPUT" for f in r["payload"]["rows"][1]["payload"]["fills"])
    with pytest.raises(ResearchError,match="DELAY_CONTRACT"):
        account.replay({**s,"execution_delay_sessions":1})


def test_robustness_insufficient_long_windows_and_ablations_preserve_data_block():
    s=examples.example();s["foundation"]["frames"][1]["signals"]["data_ready"]=False
    assert robust.ablate(s,"BUY_RESTRICTIONS")["foundation"]["frames"][1]["signals"]["data_ready"] is False
    r=robust.run(s,ablations=["BUY_RESTRICTIONS"],cost_bps=[15.],delay_sessions=[0,1])
    assert all(v["state"]=="INSUFFICIENT_CALENDAR_HISTORY" for v in r["payload"]["rolling"].values())
    assert r["payload"]["full_v2_control_certified"] is False
    raw=bundles.build("ROBUSTNESS",s,r,{"ablations":["BUY_RESTRICTIONS"],"cost_bps":[15.],"delay_sessions":[0,1]})
    assert research_artifacts.read_artifact(raw,recompute=True)["bundle_result"]==r


def test_rolling_uses_full_path_history_without_resetting_positions():
    s=examples.example();r=account.replay(s)
    m=robust.window_metrics(r,"2026-09-24","2026-09-25")
    assert m["observations"]==2 and m["money_weighted_irr_pct"] is None
    assert m["terminal_nav_usd"]==r["payload"]["rows"][-1]["payload"]["nav_usd"]


def test_qqq_receipt_retro_known_time_unchanged_and_no_prospective_claim(tmp_path):
    import qqq_retrospective_research as q
    from research_price_acquisition import plan
    proposal=plan("2026-09-21","2026-09-25","2026-09-26T00:00:00+00:00")
    rows=[{"session":d,"ticker":"QQQ","close":100.,"provider_adjusted_close":100.+i,"dividend_usd":0.,"stock_split":0.} for i,d in enumerate(proposal["payload"]["expected_sessions"])]
    normalized=encode({"rows":rows,"currency":"USD","symbol":"QQQ","instrumentType":"ETF"}).decode()
    csv="session,ticker,close\n"+"".join(r["session"]+",QQQ,100.0\n" for r in rows)
    known="2026-09-26T01:00:00+00:00"
    receipt={"contract":"chronos.qqq_research_acquisition_receipt.v1","plan":proposal,"retrieved_at":known,
             "csv_sha256":hashlib.sha256(csv.encode()).hexdigest(),"normalized_provider_sha256":hashlib.sha256(normalized.encode()).hexdigest(),"rows":len(rows),
             "source_authenticity_certified":False,"original_row_repair_certified":False,"historical_public_availability_certified":False,"production_connected":False,"execution_authority":False}
    m={"csv_sha256":receipt["csv_sha256"],"retrieved_at":known,"data_model":"RETROSPECTIVE_RESEARCH","price_semantics":"USD_UNADJUSTED_CLOSE"}
    value={"receipt_sha256":digest(receipt),"files":{"acquisition.json":encode(receipt).decode(),"manifest.json":encode(m).decode(),"provider_normalized.json":normalized,"prices.csv":csv}}
    r=q.run(value)
    assert r["payload"]["known_at"]==known and r["payload"]["historical_decision_inputs_available"] is False
    raw=bundles.build("QQQ_RETROSPECTIVE",value,r)
    from chronos_mcp.artifacts import ArtifactCatalog
    path=tmp_path/(hashlib.sha256(raw).hexdigest()+".zip");path.write_bytes(raw)
    catalog=ArtifactCatalog(tmp_path);selection=catalog.query("RESEARCH_ARTIFACT")
    assert selection.records[0].metadata["artifact_type"]=="QQQ_RETROSPECTIVE_RESEARCH"
    assert catalog.read(selection,selection.records[0].metadata["record_id"])["body_read"]
    with pytest.raises(ResearchError,match="RECEIPT"):q.run(value,read_at="2026-09-25T00:00:00+00:00")
    bad=deepcopy(value);bad["files"]["prices.csv"]+="bad"
    with pytest.raises(ResearchError,match="BYTES"):q.run(bad)


def test_packet_plan_new_reference_frozen_hash_roundtrip(temp_db):
    from database import require_database_path
    from decision_evidence import capture,replay
    c=sqlite3.connect(Path(require_database_path()).as_uri()+"?mode=ro",uri=True)
    c.execute("PRAGMA query_only=ON");c.execute("BEGIN")
    at=datetime.now(timezone.utc).isoformat()
    e=capture(c,event_id="test",question="M1",request={"kind":"M1_TRANSITION"},captured_at=at)
    ref=e["payload"]["packet"]["annex_generation"]
    assert ref["state"]=="UNAVAILABLE"
    assert replay(e)["state"]=="MATCH"
    c.rollback();c.close()


@pytest.mark.parametrize("status,accepted",[("degraded",True),("failed",False),("partial",False),("running",False)])
def test_new_writer_matches_real_run_status_contract(lease_db,tmp_path,status,accepted):
    from tests.test_annex_generation_history import candidate
    import annex_generation_writer as writer
    c,token=lease_db
    if status in ("partial","running"):
        with pytest.raises(sqlite3.IntegrityError):c.execute("UPDATE collection_run SET status=?",(status,))
        c.rollback()
        assert c.execute("SELECT COUNT(*) FROM agop_head").fetchone()[0]==0
        return
    c.execute("UPDATE collection_run SET status=?",(status,));c.commit()
    g=history.descriptor(LIMITS);pack=runtime.create_temporary_bundle(tmp_path/"capsule",g)
    v=candidate(c,g,manifest=pack["sha256"])
    if accepted:
        # Test completed-run eligibility independently of Windows capsule I/O speed.
        # Production WRITE_SECONDS remains 3; this explicit deadline is fixture-only.
        import time
        r=writer.publish_shadow(c,v,token,tmp_path/"capsule",deadline=time.monotonic()+30)
        assert r["receipt"]["payload"]["sequence"]==1
    else:
        with pytest.raises(ResearchError,match="COMPLETED_RUN_REQUIRED"):
            writer.publish_shadow(c,v,token,tmp_path/"capsule")
        assert c.execute("SELECT COUNT(*) FROM agop_head").fetchone()[0]==0


def test_slippage_respects_limit_and_accounts_for_actual_mark_loss():
    s=examples.example();s.update(contract=account.DELAY_CONTRACT,execution_delay_sessions=0,slippage_bps=50.)
    for frame in s["foundation"]["frames"]:
        frame["execution_prices"]={t:90. for t in frame["execution_prices"]}
    r=account.replay(s)
    rows=[row["payload"] for row in r["payload"]["rows"]]
    filled=[f for row in rows for f in row["fills"] if f["status"]=="FILLED"]
    assert filled and sum(f["slippage_usd"] for f in filled)>0
    assert all(f["fill_price"]<=f["limit"] for f in filled if f["side"]=="BUY")
    assert all(row["cash_usd"]>=0 for row in rows)
    for row in rows:
        proof=row["conservation"]
        assert abs(proof["pre_fill_nav"]-proof["post_fill_nav"]-proof["fill_fees"])<1e-6
    s=examples.example();s.update(contract=account.DELAY_CONTRACT,execution_delay_sessions=0,slippage_bps=50.)
    assert all(f["status"]!="FILLED" for row in account.replay(s)["payload"]["rows"] for f in row["payload"]["fills"])


def test_delay_sale_receivable_starts_at_late_fill_and_not_at_decision():
    s=examples.example();s.update(contract=account.DELAY_CONTRACT,execution_delay_sessions=1)
    s["initial_lots"]=[{"id":"lot","ticker":"SGOV","quantity":10,"unit_usd":100.,"unit_krw":130000.,"acquired_at":"2026-09-18T20:00:00+00:00"}]
    s["foundation"]["initial"]["positions"]["SGOV"]=10
    s["events"][0].update(action="HOLD",approved_sales={"SGOV":5})
    rows=[r["payload"] for r in account.replay(s)["payload"]["rows"]]
    assert not rows[0]["unsettled"]
    sale=next(f for f in rows[1]["fills"] if f["side"]=="SELL" and f["status"]=="FILLED")
    assert sale["executed_on"]=="2026-09-23"
    assert next(r for r in rows[1]["unsettled"] if r["kind"]=="SALE")["due"]=="2026-09-24"



def test_new_mcp_initial_inputs_and_packet_share_readonly_snapshot(temp_db,monkeypatch):
    import socket
    monkeypatch.setattr(socket.socket,"connect",lambda *_a,**_k:(_ for _ in ()).throw(AssertionError("network forbidden")))
    from chronos_mcp.service import LivePacketLoader
    from database import require_database_path
    path=Path(require_database_path());before=path.read_bytes()
    packet,frozen=LivePacketLoader().start_session("새 판단 이력 읽기 검토")
    assert packet["annex_generation"]==frozen.planning["annex_generation"]
    assert packet["annex_generation"]["execution_authority"] is False
    assert path.read_bytes()==before


def test_bundle_hash_consistent_result_forgery_is_rejected_on_recompute():
    s=examples.example();options={"cost_bps":[],"delay_sessions":[]}
    r=robust.run(s,**options);raw=bundles.build("ROBUSTNESS",s,r,options)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:files={n:z.read(n) for n in z.namelist()}
    from research_observations import read_json
    forged=read_json(files["bundle_result.json"]);forged["payload"]["rolling"]["1"]["state"]="CALCULATED";forged["sha256"]=digest(forged["payload"])
    files["bundle_result.json"]=encode(forged);m=read_json(files["manifest.json"])
    m["files"]["bundle_result.json"]=hashlib.sha256(files["bundle_result.json"]).hexdigest();m["result_sha256"]=forged["sha256"];files["manifest.json"]=encode(m)
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w") as z:
        for n,v in files.items():z.writestr(n,v)
    with pytest.raises(ResearchError,match="RESULT_REPLAY"):bundles.read(out.getvalue(),recompute=True)



def test_large_valid_bundle_roundtrip_and_size_boundary(monkeypatch):
    value={"synthetic":True};options={}
    body={"contract":robust.CONTRACT,"input_sha256":digest(value),"full_v2_control_certified":False,
          "source_authenticity_certified":False,"production_connected":False,"execution_authority":False,
          "acceptance_criteria":"UNSET","fixture_large_ledger":"x"*4_100_000}
    r={"payload":body,"sha256":digest(body)}
    monkeypatch.setattr(bundles,"calculate",lambda *_a:r)
    raw=bundles.build("ROBUSTNESS",value,r,options)
    assert len(encode(r))>4_000_000
    assert bundles.read(raw,recompute=True)["bundle_result"]==r
    body["fixture_large_ledger"]="x"*24_000_000;r["sha256"]=digest(body)
    with pytest.raises(ResearchError,match="BUNDLE_SIZE"):bundles.build("ROBUSTNESS",value,r,options)
