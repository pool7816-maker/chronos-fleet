"""Declared opening candidates only. No real balances or operating records."""
from copy import deepcopy
import json
import socket
import sqlite3

import pytest

import account_startpoint as start
from analyzers.usd_account_replay import replay, CONTRACT as REPLAY_CONTRACT
from research_observations import ResearchError, digest, encode
import review_account_startpoint as cli

AT = "2026-11-03T00:00:00+00:00"


def candidate():
    return {"contract":start.CONTRACT,"scope":"ONE_USD_LONG_ONLY_ACCOUNT","currency":"USD","price_basis":start.PRICE_BASIS,
        "as_of_date":"2026-10-30","cash_usd":50.,
        "holdings":{"state":"ITEMIZED","items":[{"ticker":"QQQ","quantity":2.,"close_usd":100.}]},
        "pending":{"state":"ITEMIZED","items":[
            {"id":"opening-receivable","kind":"RECEIVABLE","amount_usd":30.,"settlement_date":"2026-11-02"},
            {"id":"opening-payable","kind":"PAYABLE","amount_usd":10.,"settlement_date":"2026-11-02"}]},
        "evidence":{"kind":"USER_DECLARED","document_sha256":None},
        "confirmations":{key:True for key in start.CONFIRMATIONS}}


def test_reviewed_opening_is_valuation_only_and_input_is_immutable():
    value=candidate(); original=deepcopy(value)
    result=start.review(value,AT); p=result["payload"]
    assert value==original and result["sha256"]==digest(p)
    assert p["state"]=="REVIEWED_DECLARED_STARTPOINT" and p["issues"]==[]
    assert p["opening_valuation"]["nav_usd"]==270 and p["opening_valuation"]["available_cash_usd"]==40
    assert p["earliest_next_session"]=="2026-11-02" and "linked_return_pct" not in p and "sessions" not in p
    expected=digest({"candidate":value,"reviewed_at":AT})
    assert p["initial"]["source_sha256"]==expected
    assert all(item["source_sha256"]==expected for item in p["initial"]["pending"])
    assert all(p[k] is False for k in ("historical_initial_capital_reconstructed","historical_public_availability_certified",
        "source_authenticity_certified","account_return_certified","tax_cost_basis_changed","operating_checkpoint_written",
        "performance_tracking_started","db_writes","production_connected","external_network_used"))


def test_unknown_never_becomes_empty_book_or_zero_cash():
    value=candidate(); value.update(as_of_date=None,cash_usd=None)
    value["holdings"]={"state":"UNCONFIRMED","items":[]}; value["pending"]={"state":"UNCONFIRMED","items":[]}
    value["evidence"]={"kind":"UNCONFIRMED","document_sha256":None}
    value["confirmations"]={key:False for key in start.CONFIRMATIONS}
    p=start.review(value,AT)["payload"]
    assert [i["code"] for i in p["issues"]]==list(start.ISSUES)
    assert p["initial"] is p["opening_valuation"] is p["earliest_next_session"] is None
    value=candidate(); value["cash_usd"]=0; value["pending"]={"state":"NONE","items":[]}
    assert start.review(value,AT)["payload"]["opening_valuation"]["nav_usd"]==200


@pytest.mark.parametrize("field", list(start.CONFIRMATIONS))
def test_every_confirmation_required_and_json_boolean_types_strict(field):
    value=candidate(); value["confirmations"][field]=False
    assert start.review(value,AT)["payload"]["initial"] is None
    value["confirmations"][field]=1
    with pytest.raises(ResearchError,match="CONFIRMATION_TYPE"): start.review(value,AT)


@pytest.mark.parametrize("change", ["duplicate","cash-ticker","negative-qty","zero-price","nan","future","weekend",
    "pending-date","pending-duplicate","pending-shortfall","currency","price-basis","empty-nav","state-items","oversize"])
def test_invalid_or_ambiguous_inputs_refused(change):
    value=candidate()
    if change=="duplicate":value["holdings"]["items"]*=2
    elif change=="cash-ticker":value["holdings"]["items"][0]["ticker"]="CASH"
    elif change=="negative-qty":value["holdings"]["items"][0]["quantity"]=-1
    elif change=="zero-price":value["holdings"]["items"][0]["close_usd"]=0
    elif change=="nan":value["cash_usd"]=float("nan")
    elif change=="future":value["as_of_date"]="2026-11-03"
    elif change=="weekend":value["as_of_date"]="2026-10-31"
    elif change=="pending-date":value["pending"]["items"][0]["settlement_date"]="2026-10-30"
    elif change=="pending-duplicate":value["pending"]["items"]*=2
    elif change=="pending-shortfall":value["cash_usd"]=1
    elif change=="currency":value["currency"]="KRW"
    elif change=="price-basis":value["price_basis"]="ADJUSTED_CLOSE"
    elif change=="empty-nav":value.update(cash_usd=0.,holdings={"state":"CASH_ONLY","items":[]},pending={"state":"NONE","items":[]})
    elif change=="state-items":value["holdings"]["state"]="CASH_ONLY"
    else:value["holdings"]["items"]*=101
    with pytest.raises(ValueError): start.review(value,AT)


def test_document_hash_is_reference_and_never_authentication():
    value=candidate(); value["evidence"]={"kind":"DOCUMENT_HASH","document_sha256":None}
    assert [i["code"] for i in start.review(value,AT)["payload"]["issues"]]==["EVIDENCE"]
    value["evidence"]["document_sha256"]="c"*64
    p=start.review(value,AT)["payload"]
    assert p["evidence"]==value["evidence"] and p["source_authenticity_certified"] is False
    value["evidence"]["document_sha256"]="not-a-hash"
    with pytest.raises(ResearchError): start.review(value,AT)


def test_opening_reuses_replay_math_without_fabricating_future_frames():
    p=start.review(candidate(),AT)["payload"]
    spec={"contract":REPLAY_CONTRACT,"currency":"USD","price_basis":start.PRICE_BASIS,
          "flow_timing":"END_OF_DAY_AFTER_INTERNAL_EVENTS","initial":p["initial"],
          "sessions":[{"date":"2026-11-02","prices":{"QQQ":100.},"price_source_sha256":"d"*64,"events":[]}]}
    r=replay(spec)["payload"]
    assert r["opening"]["nav_usd"]==p["opening_valuation"]["nav_usd"]==r["rows"][0]["nav_usd"]
    assert r["rows"][0]["cash_usd"]==70 and r["linked_return_pct"]==0
    spec["sessions"][0]["events"]=[{"id":"opening-receivable","kind":"DEPOSIT","amount_usd":1.,"source_sha256":"d"*64}]
    with pytest.raises(ResearchError,match="DUPLICATE"):replay(spec)


def test_pure_review_and_cli_no_db_network_or_raw_values(tmp_path,monkeypatch,capsys):
    def deny(*a,**k):pytest.fail("DB/network forbidden")
    monkeypatch.setattr(socket,"socket",deny); monkeypatch.setattr(sqlite3,"connect",deny)
    value=candidate(); assert start.review(value,AT)["payload"]["initial"]
    path=tmp_path/"candidate.json"; path.write_bytes(encode(value))
    out=tmp_path/"review.json"
    args=[str(path),"--reviewed-at",AT,"--write-review",str(out)]
    assert cli.main(args)==0
    shown=json.loads(capsys.readouterr().out)
    assert "cash_usd" not in shown and "initial" not in shown and str(tmp_path) not in json.dumps(shown)
    assert json.loads(out.read_bytes())["review"]==start.review(value,AT)
    assert cli.main(args)==1 and "STARTPOINT_REVIEW_UNAVAILABLE" in capsys.readouterr().out
