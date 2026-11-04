"""Source-to-account chunking retains supplied broader gates and private output."""
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import socket
import sqlite3
from zoneinfo import ZoneInfo

import pytest

import replay_v2_source_account_stream as cli
import v2_account_replay as account
import v2_account_sources as bridge
import v2_account_stream as account_stream
import v2_replay as foundation
import v2_signal_replay as signal
import v2_source_account_stream as stream
from analyzers.execution_lineage import _is_xnys_session, _xnys_close_time
from research_observations import ResearchError, digest, encode
from tests.test_v2_signal_replay import base_records, record
from tests.test_v2_account_sources import sources
from tests.test_v2_account_replay import spec as account_spec
from tests.test_v2_account_stream import chunk, jsonl


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*a, **k):raise AssertionError("declared replay must stay offline")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)


def pair(records, count=3):
    source = sources(records);book = account_spec(count=count, war=False)
    source["decision_at"] = [f["decision_at"] for f in book["foundation"]["frames"]]
    return source, book


def test_original_bridge_results_match_pre_refactor_hashes(base_records, monkeypatch):
    baseline = json.loads((Path(__file__).parent/"fixtures/v2_signal_carry_legacy_synthetic.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(signal, "engine_identity", lambda: baseline["signal_engine_identity"])
    monkeypatch.setattr(foundation, "engine_identity", lambda: baseline["path_engine_identity"])
    source, book = pair(base_records)
    for mode in bridge.MODES:
        assert bridge.replay(source, book, mode)["sha256"] == baseline["bridge"][mode]


@pytest.mark.parametrize("mode", sorted(bridge.MODES))
def test_exact_rows_and_account_state_match_original_bridge_across_boundaries(base_records, mode):
    source, book = pair(base_records, count=4)
    book["foundation"]["frames"][1]["signals"]["data_ready"] = False
    book["events"][0]["approved_sales"] = {"CTA": 2}
    old = bridge.replay(source, book, mode)["payload"]
    expected = stream.replay(source, book, mode=mode, chunk_size=4)
    for size in (1, 2, 3):assert stream.replay(source, book, mode=mode, chunk_size=size) == expected
    assert [r["signal"] for r in expected["rows"]] == old["signal_result"]["payload"]["rows"]
    derived = old["derived_account_spec"]
    direct = account_stream.replay(derived, chunk_size=1)
    assert [r["account"] for r in expected["rows"]] == direct["rows"]
    assert expected["result"]["payload"]["account_result"] == direct["result"]
    assert old["derived_account_spec"]["foundation"]["frames"][1]["signals"]["data_ready"] is False
    assert not expected["result"]["payload"]["full_v2_control_certified"]


def test_future_record_changes_leave_past_signals_plan_fills_and_capital_unchanged(base_records):
    source, book = pair(base_records)
    a = stream.replay(source, book, chunk_size=1)
    for r in source["records"]:
        if r["series"] == "QQQ_PRICE" and r["observation_date"] == "2026-09-28":r["value"] = 999
    b = stream.replay(source, book, chunk_size=2)
    assert [r["signal"] for r in a["rows"]] == [r["signal"] for r in b["rows"]]
    # Account row chain roots bind the complete header. The economic plan and
    # all other per-row values are compared independently of that receipt root.
    for x, y in zip(a["rows"], b["rows"]):
        assert {k:v for k,v in x["account"]["payload"].items() if k!="previous_sha256"} == {k:v for k,v in y["account"]["payload"].items() if k!="previous_sha256"}


def test_direct_header_cannot_skip_exact_friday_projection(base_records):
    source, book = pair(base_records)
    header = stream.header_from_specs(source, book)
    item = next(r for r in header["source"]["source"]["records"] if r["series"] == "NFCI_LEVERAGE")
    item["observation_date"] = (date.fromisoformat(item["observation_date"])+timedelta(days=1)).isoformat()
    item["observed_at"] = item["observation_date"]+"T00:00:00+00:00"
    item["released_at"] = item["observation_date"]+"T00:01:00+00:00"
    with pytest.raises(ResearchError, match="NFCI_EXACT_FRIDAY"):stream.begin(header)


def test_ignored_indeed_records_and_unknown_core_do_not_lift_supplied_gate(base_records):
    source, book = pair(base_records)
    extra = record("INDEED_POSTINGS", "2026-09-19", 1)
    source["records"].append(extra)
    source["records"] = [r for r in source["records"] if r["series"] != "SAHM_RULE"]
    output = stream.replay(source, book, chunk_size=1)
    assert digest(extra) in output["result"]["payload"]["ignored_non_friday_indeed_record_hashes"]
    assert all(r["signal"]["payload"]["methodology_reference"]["fully_initialized"] is False for r in output["rows"])
    assert output["result"]["payload"]["source_authenticity_certified"] is False


def long_pair(count=501):
    sessions=[];on=date(2023,1,3)
    while len(sessions)<count+1:
        if _is_xnys_session(on):sessions.append(on)
        on+=timedelta(days=1)
    def close(on):return datetime.combine(on,_xnys_close_time(on),tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
    source,book=pair([],count=1)
    frames=[];records=[];template=deepcopy(book["foundation"]["frames"][0])
    for start,end in zip(sessions,sessions[1:]):
        at=close(start);f=deepcopy(template)
        f.update(decision_at=(at+timedelta(minutes=3)).isoformat(),execution_at=close(end).isoformat())
        for quote in f["decision_prices"].values():
            quote["source"]={"observed_at":at.isoformat(),"released_at":(at+timedelta(minutes=1)).isoformat(),
                "retrieved_at":(at+timedelta(minutes=2)).isoformat(),"vintage":"synthetic-long-source", "source_ref":"synthetic source"}
        frames.append(f)
        # Missing other sources deliberately stays BLOCKED_DATA; this tests a
        # long exact source/decision/book continuation, not full source coverage.
        r=record("QQQ_PRICE",start.isoformat(),100)
        r.update(observed_at=at.isoformat(),released_at=(at+timedelta(minutes=1)).isoformat(),retrieved_at=(at+timedelta(minutes=2)).isoformat())
        records.append(r)
    source.update(records=records,decision_at=[f["decision_at"] for f in frames])
    book["foundation"]["frames"]=frames;book["events"]=[{"action":"HOLD","fx_rate":1300.} for _ in frames]
    for lot in book["initial_lots"]:lot["acquired_at"]="2022-12-01T21:00:00+00:00"
    return source,book


def test_501_source_and_account_sessions_cross_old_limit_in_bounded_chunks():
    source,book=long_pair()
    with pytest.raises(ResearchError, match="DECISIONS"):signal.replay(source)
    with pytest.raises(ResearchError, match="FRAMES"):account.replay(book)
    checkpoint=stream.begin(stream.header_from_specs(source,book));processed=0;signal_head=None
    for index in range(0,501,64):
        output=stream.advance(checkpoint,chunk(book,index,index+64),expected_checkpoint_sha256=checkpoint["sha256"])
        assert len(output["rows"])<=64
        assert output["rows"][0]["signal"]["payload"]["previous_sha256"]==signal_head
        signal_head=output["rows"][-1]["signal"]["sha256"];processed+=len(output["rows"])
        checkpoint=output["checkpoint"]
    result=stream.finish(checkpoint,expected_checkpoint_sha256=checkpoint["sha256"])["payload"]
    assert result["frame_count"]==processed==501 and result["signal_result"]["payload"]["decision_count"]==501
    assert result["account_result"]["payload"]["ending_nav_usd"]==result["account_result"]["payload"]["initial_nav_usd"]
    assert not result["actual_valid_observations_or_oos_certified"] and not result["execution_authority"]


def test_jsonl_resume_requires_both_pins_and_preserves_partial_files(base_records,tmp_path):
    source,book=pair(base_records)
    header=stream.header_from_specs(source,book)
    input_path=tmp_path/"partial.jsonl";jsonl(input_path,header,[chunk(book,0,1),chunk(book,0,1)])
    output_path=tmp_path/"partial"
    with pytest.raises(ResearchError):cli.run(input_path,output_path)
    failure=json.loads((output_path/"failure.json").read_bytes());last=failure["last_complete_checkpoint"]
    assert last["count"]==1
    before={p.name:p.read_bytes() for p in output_path.iterdir()}
    tail=tmp_path/"tail.jsonl";jsonl(tail,header,[chunk(book,1,3)])
    with pytest.raises(ResearchError,match="EXACT_RESUME"):
        cli.run(tail,tmp_path/"missing-pin",resume_checkpoint=output_path/last["file"])
    result=cli.run(tail,tmp_path/"resumed",resume_checkpoint=output_path/last["file"],
        expected_checkpoint_sha256=last["sha256"],expected_prefix_sha256=last["input_prefix_sha256"])
    assert result["result_sha256"]==stream.replay(source,book)["result"]["sha256"]
    assert before=={p.name:p.read_bytes() for p in output_path.iterdir()}


def test_private_cli_rejects_cloud_output_before_any_write(base_records,tmp_path):
    source,book=pair(base_records)
    path=tmp_path/"input.jsonl";jsonl(path,stream.header_from_specs(source,book),[chunk(book,0,3)])
    with pytest.raises(ResearchError,match="PRIVATE_LOCAL_OUTPUT"):
        cli.run(path,Path(r"G:\never-create-source-account-results"))


def test_changed_input_stays_failed_and_never_writes_success_manifest(base_records,tmp_path,monkeypatch):
    source,book=pair(base_records)
    path=tmp_path/"input.jsonl";jsonl(path,stream.header_from_specs(source,book),[chunk(book,0,3)])
    original=stream.advance
    def change(*a,**k):
        output=original(*a,**k)
        with path.open("r+b") as f:f.write(b"[")
        return output
    monkeypatch.setattr(stream,"advance",change)
    with pytest.raises(ResearchError,match="INPUT_CHANGED"):cli.run(path,tmp_path/"changed")
    assert (tmp_path/"changed/failure.json").is_file() and not (tmp_path/"changed/manifest.json").exists()


def test_parent_checkpoint_requires_exact_child_counts_and_external_hash(base_records):
    source,book=pair(base_records)
    initial=stream.begin(stream.header_from_specs(source,book))
    saved=stream.advance(initial,chunk(book,0,1),expected_checkpoint_sha256=initial["sha256"])["checkpoint"]
    with pytest.raises(ResearchError,match="SEQUENCE"):
        stream.advance(saved,chunk(book,0,1),expected_checkpoint_sha256=saved["sha256"])
    bad=deepcopy(saved);bad["payload"]["mode"]="RUNTIME_CORE"
    with pytest.raises(ResearchError,match="CHANGED"):stream.validate_checkpoint(bad,saved["sha256"])
    bad=deepcopy(saved);bad["payload"]["count"]+=1;bad["sha256"]=digest(bad["payload"])
    with pytest.raises(ResearchError,match="CHILD_BINDING"):stream.validate_checkpoint(bad,bad["sha256"])
