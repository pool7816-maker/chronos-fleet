from copy import deepcopy
from datetime import datetime
import pandas as pd
import pytest
import research_price_acquisition as acquisition
from research_observations import ResearchError, digest
from source_recovery import read_price_artifact

AT="2026-10-04T12:19:09+00:00"


def proposal(): return acquisition.plan("2026-09-28","2026-10-02",AT)


def feed():
    index=pd.date_range("2026-09-28", "2026-10-02",tz="America/New_York",freq="B")
    frame=pd.DataFrame({"Close":[100.,101.,102.,103.,104.],"Adj Close":[99.,100.,101.,102.,104.],
                        "Dividends":[0.,0.,.5,0.,0.],"Stock Splits":[0.]*5},index=index)
    return frame,{"currency":"USD","instrumentType":"ETF","symbol":"QQQ"}


@pytest.fixture
def offline(tmp_path,monkeypatch):
    calls=[]
    monkeypatch.setattr(acquisition,"ROOT",tmp_path/"logs"/"sources")
    monkeypatch.setattr(acquisition,"_now",lambda:datetime.fromisoformat(AT))
    def fetch(p): calls.append(deepcopy(p));return feed()
    monkeypatch.setattr(acquisition,"_fetch",fetch)
    return calls


def test_dry_run_has_no_network_files_or_db_side_effects(offline):
    p=proposal();result=acquisition.acquire(p)
    assert result["status"]=="DRY_RUN" and result["plan"]==p
    assert offline==[] and not acquisition.ROOT.exists()


def test_wrong_or_mutated_approval_never_fetches(offline):
    p=proposal()
    with pytest.raises(ResearchError,match="EXACT_PLAN"): acquisition.acquire(p,apply=True)
    bad=deepcopy(p);bad["payload"]["tickers"]=["QQQ","SPY"];bad["sha256"]=digest(bad["payload"])
    with pytest.raises(ResearchError,match="PLAN_CHANGED"): acquisition.acquire(bad,apply=True,expected_plan_sha256=bad["sha256"])
    assert offline==[] and not acquisition.ROOT.exists()


def test_separate_files_preserve_close_and_dividend_without_adjusted_price_replacement(offline):
    p=proposal();r=acquisition.acquire(p,apply=True,expected_plan_sha256=p["sha256"])
    artifact=read_price_artifact(__import__("pathlib").Path(r["directory"])/"manifest.json",AT)
    assert artifact["payload"]["points"][0]["close"]==100
    assert not artifact["payload"]["original_row_repair_certified"]
    assert not r["db_writes"] and not r["production_connected"] and len(offline)==1
    import json
    rows=json.loads((__import__("pathlib").Path(r["directory"])/"provider_normalized.json").read_bytes())["rows"]
    assert rows[2]["dividend_usd"]==.5 and rows[0]["provider_adjusted_close"]==99.


@pytest.mark.parametrize("change",["missing","duplicate","naive","split","nan","currency","symbol","outside"])
def test_ambiguous_or_incomplete_provider_data_never_becomes_price_evidence(change):
    frame,metadata=feed()
    if change=="missing":frame=frame.iloc[1:]
    elif change=="duplicate":frame=pd.concat([frame,frame.iloc[:1]])
    elif change=="naive":frame.index=frame.index.tz_localize(None)
    elif change=="split":frame.iloc[2,3]=2.
    elif change=="nan":frame.iloc[2,0]=float("nan")
    elif change=="currency":metadata["currency"]="CAD"
    elif change=="symbol":metadata["symbol"]="SPY"
    else:frame.index=pd.date_range("2026-10-05",periods=5,tz="America/New_York",freq="B")
    with pytest.raises(ResearchError): acquisition.normalize(frame,metadata,proposal())


def test_incomplete_network_response_does_not_create_research_output(offline,monkeypatch):
    def bad(p):
        frame,m=feed();return frame.iloc[:2],m
    monkeypatch.setattr(acquisition,"_fetch",bad)
    p=proposal()
    with pytest.raises(ResearchError,match="INCOMPLETE"): acquisition.acquire(p,apply=True,expected_plan_sha256=p["sha256"])
    assert not acquisition.ROOT.exists()


def test_new_completed_session_invalidates_old_plan_before_network(offline,monkeypatch):
    monkeypatch.setattr(acquisition,"_now",lambda:datetime.fromisoformat("2026-10-06T06:00:00+09:00"))
    p=proposal()
    with pytest.raises(ResearchError,match="REVIEW_EXPIRED"): acquisition.acquire(p,apply=True,expected_plan_sha256=p["sha256"])
    assert offline==[]


def test_latest_market_close_and_boundaries_are_explicit():
    p=acquisition.plan("2025-08-01","2026-10-02",AT)
    assert p["payload"]["expected_sessions"][-1]=="2026-10-02"
    assert len(p["payload"]["expected_sessions"])<=acquisition.MAX_ROWS
    for a,b in (("2026-10-02","2026-10-01"),("2024-01-01","2026-10-02"),("2026-10-01","2026-10-05")):
        with pytest.raises(ResearchError):acquisition.plan(a,b,AT)
