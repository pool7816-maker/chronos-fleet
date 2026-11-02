"""Synthetic receipts and offline snapshots; never fetch real market data."""
from copy import deepcopy
from importlib import metadata
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys

import pytest

import price_evidence_review as multi
import inspect_price_evidence as cli
import research_price_acquisition as legacy
import research_session_acquisition as single
from research_observations import ResearchError, digest, encode
from source_quality_review import review as stored_review
from tests.test_research_price_acquisition import offline as legacy_offline, proposal as legacy_proposal
from tests.test_research_session_acquisition import offline as session_offline, feed
from tests.test_source_quality_review import raw

SNAPSHOT_AT = "2026-11-02T00:00:00+00:00"
READ_AT = "2026-11-03T00:00:00+00:00"


@pytest.fixture
def make_single(session_offline, monkeypatch):
    _, root, calls, *_ = session_offline
    def make(day="2026-10-21", close=105., adjusted=104., dividend=0., context="a"*64):
        frame, meta = feed(day)
        frame["Close"] = close; frame["Adj Close"] = adjusted; frame["Dividends"] = dividend
        def fetch(p, callback): calls.append(1); callback(frame); return meta
        monkeypatch.setattr(single, "_fetch", fetch)
        p = single.plan(day, SNAPSHOT_AT, str(root), context_sha256=context, library_version=metadata.version("yfinance"))
        result = single.acquire(p, apply=True, expected_plan_sha256=p["sha256"])
        spec = {"kind":"SINGLE_SESSION_QQQ_V1", "directory":str(root/single.SUBDIRECTORY/p["sha256"]),
                "plan_sha256":p["sha256"], "receipt_sha256":result["receipt_sha256"]}
        return multi.load_packets({"contract":multi.SPECS_CONTRACT, "sources":[spec]})[0], spec
    return make


@pytest.fixture
def built(legacy_offline, make_single):
    p = legacy_proposal()
    result = legacy.acquire(p, apply=True, expected_plan_sha256=p["sha256"])
    old_spec = {"kind":"LEGACY_QQQ_RESEARCH_V1", "directory":result["directory"], "receipt_sha256":result["receipt_sha256"]}
    new, new_spec = make_single()
    specs = {"contract":multi.SPECS_CONTRACT, "sources":[old_spec, new_spec]}
    packets = multi.load_packets(specs)
    assert packets[1] == new
    return packets, specs


def review(packets, source=None, at=SNAPSHOT_AT, read_at=READ_AT):
    return multi.review(raw() if source is None else source, at, packets, evidence_read_at=read_at)


def test_mixed_sources_preserve_snapshot_dates_values_and_distinct_clocks(built):
    packets, _ = built; source = raw(); originals = deepcopy((source, packets))
    result = review(packets, source); p = result["payload"]
    baseline = stored_review(source, SNAPSHOT_AT)["payload"]
    assert (source, packets) == originals
    assert p["price_rows"] == baseline["price_rows"] and p["delivery"] == baseline["delivery"]
    assert p["summary"]["sources"] == 2 and p["summary"]["research_rows"] == p["summary"]["unique_research_sessions"] == 6
    assert p["summary"]["missing_stored_sessions_with_research"] == 2
    assert p["summary"]["missing_stored_sessions_without_research"] == baseline["summary"]["price_states"]["MISSING_STORED_DATE"]-2
    row = next(s for s in p["sessions"] if s["session"] == "2026-10-21")
    assert row["observations"][0]["known_after_snapshot"] is True
    assert row["observations"][0]["comparison"] == "RETROSPECTIVE_GAP_CANDIDATE"
    old = next(s for s in p["sessions"] if s["session"] == "2026-10-01")
    assert old["observations"][0]["known_after_snapshot"] is False
    assert all(m["receipt_sha256"] and m["file_sha256"] and m["recorded_request_options"] for m in p["sources"])
    assert all(p[k] is False for k in ("freshness_permission_granted", "source_authenticity_certified",
        "historical_public_availability_certified", "price_repair_authorized", "backfill_authorized", "winner_selected",
        "production_connected", "execution_authority", "db_writes", "external_network_used"))
    assert review(list(reversed(packets))) == result


@pytest.mark.parametrize("adjusted,state,fields", [(102.,"MULTIPLE_EQUAL_OBSERVATIONS",[]),
    (99.,"MULTIPLE_DIFFERING_OBSERVATIONS",["provider_adjusted_close"])])
def test_overlaps_keep_all_observations_without_choosing_even_when_close_matches(built, make_single, adjusted, state, fields):
    packets, _ = built
    extra, _ = make_single("2026-10-01", 103., adjusted, context="b"*64)
    p = review(packets+[extra])["payload"]
    row = next(s for s in p["sessions"] if s["session"] == "2026-10-01")
    assert row["evidence_state"] == state and row["differing_fields"] == fields
    assert len(row["observations"]) == 2 and not row["winner_selected"] and not row["resolution_authorized"]
    assert {o["close"] for o in row["observations"]} == {103.}
    assert len({o["source_id"] for o in row["observations"]}) == 2


def test_clocks_never_retroactively_make_later_receipt_available(built):
    packets, _ = built
    with pytest.raises(ResearchError): review(packets, read_at=SNAPSHOT_AT)
    with pytest.raises(ResearchError, match="REVERSED"): review(packets, read_at="2026-10-01T00:00:00+00:00")


def test_duplicate_source_rejected_even_if_copied_or_order_changed(built):
    packets, _ = built
    with pytest.raises(ResearchError, match="DUPLICATE_SOURCE"): review(packets+[deepcopy(packets[0])])


@pytest.mark.parametrize("filename", list(single.ARTIFACT_FILES))
def test_single_file_tamper_never_joins_bundle(built, filename):
    packets, _ = built; changed = deepcopy(packets)
    changed[1]["files"][filename] += " "
    with pytest.raises(ValueError): review(changed)


def test_legacy_plan_json_boolean_types_and_external_receipt_pin_bound(built):
    packets, _ = built; changed = deepcopy(packets)
    receipt = json.loads(changed[0]["files"]["acquisition.json"])
    receipt["plan"]["payload"]["auto_adjust"] = 0
    changed[0]["files"]["acquisition.json"] = json.dumps(receipt)
    changed[0]["receipt_sha256"] = digest(receipt)
    with pytest.raises(ResearchError, match="LEGACY_PLAN_TYPES"): review(changed)
    changed = deepcopy(packets); changed[1]["receipt_sha256"] = "0"*64
    with pytest.raises(ResearchError): review(changed)


def test_pure_byte_inspector_parity_and_no_filesystem_db_or_network(built, monkeypatch):
    packets, specs = built
    expected = single.inspect_artifact(specs["sources"][1]["directory"], packets[1]["plan_sha256"],
        expected_receipt_sha256=packets[1]["receipt_sha256"], read_at=READ_AT)
    def deny(*a, **k): pytest.fail("Pure review cannot read files, fetch or use DB")
    monkeypatch.setattr(socket, "socket", deny); monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(single, "_read", deny); monkeypatch.setattr(single, "_path", deny)
    monkeypatch.setattr(single, "_fetch", deny); monkeypatch.setattr(legacy, "_fetch", deny)
    assert single.inspect_files({k:v.encode() for k,v in packets[1]["files"].items()}, packets[1]["plan_sha256"],
        expected_receipt_sha256=packets[1]["receipt_sha256"], read_at=READ_AT) == expected
    assert review(packets)["payload"]["summary"]["sources"] == 2


def test_unavailable_schema_and_outside_window_are_not_invented_gaps(built):
    packets, _ = built; source=raw(); source["schemas"]["portfolio_etf"]=[]; source["rows"]["portfolio_etf"]=[]
    p = review(packets, source)["payload"]
    assert p["state"] == "UNAVAILABLE_PRICE_SCHEMA" and p["sessions"] == []
    assert p["summary"]["missing_stored_sessions_without_research"] is None
    # Replaying the old snapshot keeps its calendar despite a later evidence read.
    p=review(packets, at="2026-10-04T15:30:00+00:00")["payload"]
    assert p["latest_completed_session"] == "2026-10-02"
    assert p["summary"]["research_sessions_outside_snapshot_window"] == 1


def test_cli_snapshot_pin_safe_summary_private_write_and_failure(built, tmp_path, capsys):
    packets, specs = built; source=raw()
    snapshot=tmp_path/"snapshot.json"; snapshot.write_bytes(encode(source))
    choices=tmp_path/"sources.json"; choices.write_bytes(encode(specs))
    output=tmp_path/"review.json"
    args=["--snapshot",str(snapshot),"--expected-snapshot-sha256",digest(source),"--snapshot-at",SNAPSHOT_AT,
          "--source-specs",str(choices),"--evidence-read-at",READ_AT,"--write-review",str(output)]
    assert cli.main(args) == 0
    shown=json.loads(capsys.readouterr().out)
    assert shown["summary"]["sources"] == 2 and str(tmp_path) not in json.dumps(shown)
    assert "observations" not in shown and "sources" not in shown
    assert json.loads(output.read_bytes()) == review(packets)
    assert cli.main(args) == 1  # Never overwrite a previous private result.
    assert "PRICE_EVIDENCE_REVIEW_UNAVAILABLE" in capsys.readouterr().out
    with pytest.raises(ValueError): cli.run(snapshot,"0"*64,SNAPSHOT_AT,choices,evidence_read_at=READ_AT)


def test_packet_limits_and_explicit_source_specs(built, tmp_path, monkeypatch):
    packets, specs=built
    for value in ([], packets*5):
        with pytest.raises(ResearchError): review(value)
    bad=deepcopy(specs); bad["sources"][1].pop("plan_sha256")
    with pytest.raises(ResearchError): multi.load_packets(bad)
    bad=deepcopy(specs); bad["sources"][1]["directory"]="relative-path"
    with pytest.raises(ResearchError): multi.load_packets(bad)
    path=Path(specs["sources"][1]["directory"])
    original=Path.is_symlink
    monkeypatch.setattr(Path,"is_symlink",lambda p:p==path or original(p))
    with pytest.raises(ResearchError,match="REDIRECTED"): multi.load_packets(specs)


def test_independent_cli_replay_without_provider_import_sockets_or_db(built, tmp_path):
    _, specs=built; source=raw()
    snapshot=tmp_path/"snapshot.json"; snapshot.write_bytes(encode(source))
    choices=tmp_path/"sources.json"; choices.write_bytes(encode(specs))
    code="import sys,ssl,socket,sqlite3;sys.path.insert(0,sys.argv[1]);sys.modules['yfinance']=None\n"+\
        "def deny(*a,**k):raise AssertionError('IO forbidden')\n"+\
        "socket.socket=deny;sqlite3.connect=deny\nfrom inspect_price_evidence import run\n"+\
        "r=run(sys.argv[2],sys.argv[3],sys.argv[4],sys.argv[5],evidence_read_at=sys.argv[6]);assert r['payload']['summary']['sources']==2\n"
    child=subprocess.run([sys.executable,"-I","-B","-X","utf8","-c",code,str(Path.cwd()),str(snapshot),digest(source),SNAPSHOT_AT,str(choices),READ_AT],
                         capture_output=True,timeout=10)
    assert child.returncode==0, child.stderr.decode()
