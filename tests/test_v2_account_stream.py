"""Synthetic path continuation; no production facts, database or networking."""
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import json
from pathlib import Path
import socket
import sqlite3

import pytest

import v2_account_replay as account
import v2_account_stream as stream
import v2_replay as foundation
import replay_v2_account_stream as cli
from research_observations import ResearchError, digest, encode
from tests.test_v2_account_replay import spec


@pytest.fixture(autouse=True)
def no_db_network(monkeypatch):
    def deny(*a,**k):raise AssertionError("research replay must stay offline")
    monkeypatch.setattr(sqlite3,"connect",deny);monkeypatch.setattr(socket.socket,"connect",deny)


def chunk(value,start,end):
    return {"start_index":start,"frames":value["foundation"]["frames"][start:end],"events":value["events"][start:end]}


def test_original_v1_v2_arithmetic_and_result_hashes_match_pre_refactor_synthetic_baselines(monkeypatch):
    # The fixed source identity is mocked solely to compare legacy arithmetic.
    # It is never an operational compatibility bypass or source-authenticity claim.
    values=json.loads((Path(__file__).parent/"fixtures/v2_account_carry_legacy_synthetic.json").read_text(encoding="utf-8"))
    for case in values:
        identity=case["input"]["foundation"]["engine_identity"]
        monkeypatch.setattr(foundation,"engine_identity",lambda:identity)
        assert account.replay(case["input"])==case["result"],case["case"]


@pytest.mark.parametrize("mode", ["ammo","unsettled","delayed","split-dividend"])
def test_every_chunk_boundary_preserves_identical_rows_state_and_final_hash(mode):
    value=spec(count=4)
    if mode=="ammo":
        value["events"]=[{"action":"DEEP_BUY"} for _ in value["events"]]
        value["events"][0]["cycle_start"]="stream-fixed-ammo"
        value["foundation"]["frames"][1]["contribution_usd"]=1000.
    elif mode in {"unsettled","delayed"}:
        value["events"][0]["approved_sales"]={"CTA":2}
        if mode=="delayed":
            value.update(contract=account.DELAY_CONTRACT,execution_delay_sessions=1,slippage_bps=1.)
    else:
        value["events"][1]["corporate_actions"]=[{"id":"split-one","kind":"SPLIT","ticker":"QQQM","date":"2026-09-22",
            "known_at":"2026-09-22T20:01:00+00:00","source_ref":"synthetic split evidence","numerator":2,"denominator":1,"cash_in_lieu_price":None}]
        value["events"][2]["corporate_actions"]=[{"id":"dividend-one","kind":"DIVIDEND","ticker":"QQQM","date":"2026-09-23",
            "known_at":"2026-09-23T20:01:00+00:00","source_ref":"synthetic dividend evidence","amount_per_share_usd":1.,
            "withholding_fraction":.15,"payment_date":"2026-09-25"}]
    original=deepcopy(value)
    single=stream.replay(value,chunk_size=4)
    for size in (1,2,3):
        assert stream.replay(value,chunk_size=size)==single
    assert value==original
    legacy=account.replay(value)["payload"]
    assert single["result"]["payload"]["final_lots"]==legacy["final_lots"]
    for old,new in zip(legacy["rows"],single["rows"]):
        assert {k:v for k,v in old["payload"].items() if k != "previous_sha256"}=={k:v for k,v in new["payload"].items() if k != "previous_sha256"}
    p=single["result"]["payload"]
    assert not p["full_v2_control_certified"] and p["acceptance_criteria"]=="UNSET" and not p["execution_authority"]
    if mode=="ammo":
        assert p["ending_ammo"]["initial_ammo_usd"]==3500. and p["completed_tranches"]==["SCOUT","MAIN1","MAIN2"]


def test_prefix_duplicates_reordering_tamper_and_engine_drift_fail_before_progress(monkeypatch):
    value=spec(count=4); first=stream.begin(stream.header_from_spec(value))
    second=stream.advance(first,chunk(value,0,2),expected_checkpoint_sha256=first["sha256"])["checkpoint"]
    original=deepcopy(second)
    for bad in (chunk(value,0,2),chunk(value,3,4)):
        with pytest.raises(ResearchError,match="SEQUENCE"):
            stream.advance(second,bad,expected_checkpoint_sha256=second["sha256"])
    tampered=deepcopy(second);tampered["payload"]["carry"]["cash"]+=1
    with pytest.raises(ResearchError,match="CHANGED"):
        stream.advance(tampered,chunk(value,2,4),expected_checkpoint_sha256=second["sha256"])
    identity=deepcopy(foundation.engine_identity());identity["source_sha256"]="a"*64
    monkeypatch.setattr(foundation,"engine_identity",lambda:identity)
    with pytest.raises(ResearchError,match="ENGINE_CHANGED"):
        stream.advance(second,chunk(value,2,4),expected_checkpoint_sha256=second["sha256"])
    assert second==original


def test_same_index_but_overlapping_timeline_or_changed_price_grid_is_not_resumed():
    value=spec(count=4); start=stream.begin(stream.header_from_spec(value))
    checkpoint=stream.advance(start,chunk(value,0,2),expected_checkpoint_sha256=start["sha256"])["checkpoint"]
    bad=chunk(value,2,3);bad["frames"][0]["decision_at"]=value["foundation"]["frames"][1]["decision_at"]
    with pytest.raises(ResearchError,match="TIMELINE"):stream.advance(checkpoint,bad,expected_checkpoint_sha256=checkpoint["sha256"])
    value=spec(count=4);bad=chunk(value,2,3);bad["frames"][0]["execution_prices"]["SPY"]=100.
    with pytest.raises(ResearchError,match="GRID_CHANGED"):stream.advance(checkpoint,bad,expected_checkpoint_sha256=checkpoint["sha256"])


def test_checkpoint_is_bound_to_python_dependencies_and_environment(monkeypatch):
    value=spec(count=2); checkpoint=stream.begin(stream.header_from_spec(value))
    changed=deepcopy(stream.environment_identity());changed["python"]="different reviewed interpreter"
    monkeypatch.setattr(stream,"environment_identity",lambda:changed)
    with pytest.raises(ResearchError,match="ENVIRONMENT_CHANGED"):
        stream.advance(checkpoint,chunk(value,0,2),expected_checkpoint_sha256=checkpoint["sha256"])


def test_data_end_keeps_unfilled_delayed_order_and_never_creates_future_frame():
    value=spec(count=1);value.update(contract=account.DELAY_CONTRACT,execution_delay_sessions=2)
    value["events"][0]["approved_sales"]={"CTA":2}
    out=stream.replay(value,chunk_size=1)["result"]["payload"]
    assert out["frame_count"]==1 and out["ending_deferred_orders"] and out["metrics"]["last_execution_at"]==value["foundation"]["frames"][0]["execution_at"]


def jsonl(path,header,chunks):
    with path.open("xb") as output:
        for value in [header,*chunks]:output.write(encode(value)+b"\n")


def test_interrupted_jsonl_preserves_prefix_and_resume_in_new_directory_matches_full(tmp_path):
    value=spec(count=4);header=stream.header_from_spec(value)
    source=tmp_path/"interrupted.jsonl";directory=tmp_path/"partial"
    jsonl(source,header,[chunk(value,0,2),chunk(value,0,1)])
    with pytest.raises(ResearchError):cli.run(source,directory)
    failure=json.loads((directory/"failure.json").read_bytes())
    last=failure["last_complete_checkpoint"]
    assert not failure["completed"] and last["count"]==2
    before={p.name:p.read_bytes() for p in directory.iterdir()}
    tail=tmp_path/"tail.jsonl";jsonl(tail,header,[chunk(value,2,4)])
    result=cli.run(tail,tmp_path/"resumed",resume_checkpoint=directory/last["file"],
        expected_checkpoint_sha256=last["sha256"],expected_prefix_sha256=last["input_prefix_sha256"])
    assert result["result_sha256"]==stream.replay(value)["result"]["sha256"]
    assert before=={p.name:p.read_bytes() for p in directory.iterdir()}
    for item in result["files"]:
        import hashlib
        raw=(tmp_path/"resumed"/item["file"]).read_bytes()
        assert len(raw)==item["bytes"] and hashlib.sha256(raw).hexdigest()==item["sha256"]


def test_resume_requires_external_checkpoint_and_prefix_bindings(tmp_path):
    value=spec(count=2); header=stream.header_from_spec(value);checkpoint=stream.begin(header)
    source=tmp_path/"source.jsonl";jsonl(source,header,[chunk(value,0,2)])
    saved=tmp_path/"checkpoint.json";saved.write_bytes(encode(checkpoint))
    with pytest.raises(ResearchError,match="EXACT_RESUME"):cli.run(source,tmp_path/"without-pin",resume_checkpoint=saved)
    with pytest.raises(ResearchError,match="PREFIX_OR_HEADER"):
        cli.run(source,tmp_path/"wrong-prefix",resume_checkpoint=saved,expected_checkpoint_sha256=checkpoint["sha256"],expected_prefix_sha256="0"*64)


def test_501_consecutive_sessions_are_processed_in_bounded_chunks_without_relaxing_old_limit():
    from analyzers.execution_lineage import _is_xnys_session, _xnys_close_time
    sessions=[];current=date(2024,1,2)
    while len(sessions)<502:
        if _is_xnys_session(current):sessions.append(current)
        current+=timedelta(days=1)
    def session_close(on):
        return datetime.combine(on,_xnys_close_time(on),tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
    value=spec(count=1,war=False)
    template=deepcopy(value["foundation"]["frames"][0]); frames=[]
    for start,end in zip(sessions,sessions[1:]):
        closed=session_close(start)
        f=deepcopy(template)
        f.update(decision_at=(closed+timedelta(minutes=3)).isoformat(),execution_at=session_close(end).isoformat())
        source={"observed_at":closed.isoformat(),"released_at":(closed+timedelta(minutes=1)).isoformat(),
                "retrieved_at":(closed+timedelta(minutes=2)).isoformat(),"vintage":"synthetic-stream-long-path", "source_ref":"synthetic no source authentication"}
        f["signal_source"]=deepcopy(source)
        for quote in f["decision_prices"].values():quote["source"]=deepcopy(source)
        frames.append(f)
    value["foundation"]["frames"]=frames
    value["events"]=[{"action":"HOLD","fx_rate":1300.} for _ in frames]
    for lot in value["initial_lots"]:lot["acquired_at"]="2023-12-01T21:00:00+00:00"
    with pytest.raises(ResearchError,match="FRAMES"):account.replay(value)
    checkpoint=stream.begin(stream.header_from_spec(value)); processed=0; head=None
    for index in range(0,len(frames),64):
        output=stream.advance(checkpoint,chunk(value,index,index+64),expected_checkpoint_sha256=checkpoint["sha256"])
        assert len(output["rows"])<=64
        assert output["rows"][0]["payload"]["index"]==index
        if head is not None:assert output["rows"][0]["payload"]["previous_sha256"]==head
        head=output["rows"][-1]["sha256"];processed+=len(output["rows"])
        checkpoint=output["checkpoint"]
    p=stream.finish(checkpoint,expected_checkpoint_sha256=checkpoint["sha256"])["payload"]
    assert processed==501 and p["frame_count"]==501 and p["row_head_sha256"]==head
    assert p["ending_nav_usd"]==p["initial_nav_usd"] and p["total_cost_usd"]==0
    assert p["daily_path_coverage"]=="CONSECUTIVE_PROVIDED_SESSIONS"
    assert p["signal_latch_reconstruction"]=="NOT_IMPLEMENTED_SUPPLIED_FEATURES" and not p["full_v2_control_certified"]


def test_sparse_session_input_is_reported_as_sparse_instead_of_daily_history():
    value=spec(count=4)
    del value["foundation"]["frames"][1];del value["events"][1]
    p=stream.replay(value,chunk_size=1)["result"]["payload"]
    assert p["frame_count"]==3 and p["daily_path_coverage"]=="SPARSE_PROVIDED_SESSIONS"
