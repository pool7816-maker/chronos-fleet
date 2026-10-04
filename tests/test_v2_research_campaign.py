from copy import deepcopy
import io
import zipfile
import pytest
import research_account_artifacts as artifacts
import v2_research_campaign as campaign
import v2_account_replay as account
from research_observations import ResearchError,digest
import v2_replay

def spec():
    v=artifacts.example()
    v["foundation"]["engine_identity"]=v2_replay.engine_identity()
    return v

def test_equal_capital_flows_prices_costs_and_all_controls_no_promotion():
    s=spec();before=deepcopy(s)
    r=campaign.run(s,oos_start="2026-09-24",preregistered_at="2026-09-20T20:00:00+00:00",cost_bps=(0,14))
    p=r["payload"]
    assert s==before
    assert set(p["results"])=={"QQQ","SPY","NTSX","RPAR","STATIC_V2","BAND_V2","FULL_TACTICAL_DECLARED"}
    assert p["acceptance_criteria"]=="UNSET" and p["promotion_eligible"] is False
    assert p["oos_qualification"]=="DECLARED_UNVERIFIED_PREREGISTRATION"
    flows=[v["ledger"]["payload"]["total_flow_usd"] for v in p["results"].values()]
    assert set(flows)=={4000.}
    for name in ("QQQ","SPY","NTSX","RPAR"):
        ledger=p["results"][name]["ledger"]["payload"]
        assert ledger["rows"][-1]["payload"]["positions"][name]>0
        assert all(v==0 for k,v in ledger["rows"][-1]["payload"]["positions"].items() if k!=name)
    assert campaign.verify_result(s,r,oos_start="2026-09-24",preregistered_at="2026-09-20T20:00:00+00:00",cost_bps=(0,14))

def test_benchmark_future_fill_cannot_increase_quantity_or_limit():
    s=spec();s["strategy_mode"]="BENCHMARK_BUY_AND_HOLD";s["target_weights"]={"QQQ":1.}
    a=account.replay(s)["payload"]["rows"][0]["payload"]
    s["foundation"]["frames"][0]["execution_prices"]["QQQ"]=10.
    b=account.replay(s)["payload"]["rows"][0]["payload"]
    assert a["plan"]==b["plan"]
    assert a["fills"][0]["quantity"]==b["fills"][0]["quantity"]

def test_no_primary_qqq_proxy_and_no_unequal_initial_portfolio():
    s=spec()
    for f in s["foundation"]["frames"]:
        del f["decision_prices"]["QQQ"];del f["execution_prices"]["QQQ"]
    s["foundation"]["initial"]["positions"].pop("QQQ")
    with pytest.raises(ResearchError,match="PRIMARY_QQQ"):campaign.run(s)
    s=spec();s["foundation"]["initial"]["positions"]["CTA"]=1
    with pytest.raises(ResearchError,match="COMMON_START"):campaign.run(s)

def test_retrospective_and_overlap_are_not_qualified_oos():
    s=spec()
    r=campaign.run(s,preregistered_at="2026-10-01T20:00:00+00:00")
    assert r["payload"]["oos_qualification"]=="RETROSPECTIVE_NOT_OOS"
    episodes=[{"id":"a","start":"2026-09-22","end":"2026-09-24","evidence_sha256":"a"*64},
              {"id":"b","start":"2026-09-23","end":"2026-09-25","evidence_sha256":"b"*64}]
    with pytest.raises(ResearchError,match="OVERLAPPING"):campaign.run(s,episodes=episodes)

def test_portable_zip_recomputes_and_rejects_duplicate_entries_or_forgery():
    s=spec();r=account.replay(s);z=artifacts.build(s,r)
    assert artifacts.read(z)["result"]==r
    out=io.BytesIO(z)
    with zipfile.ZipFile(out,"a") as f:
        f.writestr("input.json",b"{}")
    with pytest.raises(ResearchError,match="ENTRIES"):artifacts.read(out.getvalue())
    forged=deepcopy(r);forged["payload"]["rows"][0]["payload"]["cash_usd"]=1
    forged["sha256"]=digest(forged["payload"])
    with pytest.raises(ResearchError,match="RESULT_MISMATCH"):artifacts.build(s,forged)


def test_twr_and_money_weighted_irr_exclude_deposits_and_sparse_mdd_is_labeled():
    from tests.test_v2_replay_foundation import source
    s=spec();base=s["foundation"]
    base["frames"]=base["frames"][:2];s["events"]=s["events"][:2]
    for f,d,x in zip(base["frames"],("2025-09-19","2026-09-21"),("2025-09-22","2026-09-22")):
        f["decision_at"]=d+"T20:03:00+00:00";f["execution_at"]=x+"T20:00:00+00:00"
        for quote in f["decision_prices"].values():quote["source"]=source(d)
        f["signal_source"]=source(d)
    base["costs"]["commission_bps"]=0
    base["engine_identity"]=v2_replay.engine_identity()
    s["strategy_mode"]="BENCHMARK_BUY_AND_HOLD";s["target_weights"]={"QQQ":1.}
    result=account.replay(s)
    metrics=campaign._metrics_account(result)
    assert metrics["twr_pct"]==pytest.approx(0)
    assert metrics["money_weighted_irr_pct"]==pytest.approx(0,abs=1e-8)
    assert metrics["sampling"]=="SPARSE_DECISIONS_ONLY"


def test_zip_and_campaign_replay_across_fresh_hash_seeds(tmp_path):
    import os
    from pathlib import Path
    import subprocess
    import sys
    child = """import hashlib,socket,sqlite3,sys
from pathlib import Path
def deny(*a,**k):raise AssertionError("Offline research cannot access DB/network")
socket.socket.connect=deny;sqlite3.connect=deny
import research_account_artifacts as a
import v2_account_replay as b
import v2_research_campaign as c
s=a.example()
r=b.replay(s)
z=a.build(s,r)
Path(sys.argv[1]).write_bytes(z)
print(hashlib.sha256(z).hexdigest())
print(c.run(s,oos_start="2026-09-24",cost_bps=(0,7,30))["sha256"])
"""
    outputs = []
    for seed in ("1","43"):
        path=tmp_path/(seed+".zip")
        env=dict(os.environ,PYTHONHASHSEED=seed,PYTHONDONTWRITEBYTECODE="1")
        run=subprocess.run([sys.executable,"-B","-c",child,str(path)],env=env,
            cwd=Path(__file__).resolve().parents[1],capture_output=True,text=True,
            timeout=30,check=True)
        outputs.append(run.stdout.strip())
        parsed=artifacts.read(path.read_bytes(),recompute=True)
        assert parsed["result"]["sha256"]
    assert outputs[0]==outputs[1]
