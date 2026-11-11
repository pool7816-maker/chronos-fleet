from copy import deepcopy
import hashlib
import json

import pytest

import broker_meritz_api_source as adapter
from platform_api_core import digest
from tests.test_meritz_api_settlement import history, ACCOUNT


def setup_source(monkeypatch, *, missing_order=False):
    value=history()
    if missing_order:
        resource=value["resources"]["transactions"]
        resource["rows"][-1]["iscd"]="OTHER.OQ"
        for page in resource["raw_pages"]:
            page["data"]["data"]=deepcopy(resource["rows"])
            raw=json.dumps(page["data"],ensure_ascii=False)
            page.update(raw_body_utf8=raw,source_sha256=hashlib.sha256(raw.encode()).hexdigest())
    source={"contract":"chronos.meritz_settlement_sources.v1","provider":"meritz","scope":value["scope"],
            "summary":{"status":"COMPLETE"},"resources":{
                name:[{"from_day":value["scope"]["from_date"],"to_day":value["scope"]["to_date"],
                       "resource":deepcopy(resource)} for _ in range(2)] for name,resource in value["resources"].items()}}
    identity="synthetic-account"
    files={"account_bindings.json":{"meritz":{"identity":identity}},"meritz_history.json":value,"meritz_snapshot.json":{}}
    monkeypatch.setattr(adapter,"_read_latest_sources",lambda:({"manifest_sha256":"b"*64},files))
    monkeypatch.setattr(adapter,"_with_latest_resources",lambda *_:source)
    monkeypatch.setattr(adapter,"_bound_symbols",lambda *_:{})
    monkeypatch.setattr(adapter,"_corroborate",lambda *_:"c"*64)
    monkeypatch.setattr("broker_rollforward_store.load_published",lambda:(None,{"meritz_symbols":{"QQQ.OQ":"QQQ"}},True))
    return {"account_uuid":ACCOUNT,"account_scope_sha256":"a"*64,"source_identity_sha256":digest(identity),
            "first_day":value["scope"]["from_date"]}


def test_published_master_supports_a_symbol_missing_from_the_old_holdings(monkeypatch):
    reviews,rejected=adapter.load_api_reviews(setup_source(monkeypatch))
    assert len(reviews)==1 and rejected==0
    assert next(iter(reviews.values()))[0]["ticker"]=="QQQ"


def test_an_actual_cash_debit_without_its_order_is_a_visible_exception(monkeypatch):
    reviews,rejected=adapter.load_api_reviews(setup_source(monkeypatch,missing_order=True))
    assert not reviews and rejected>=1


def test_latest_partial_cash_day_cannot_fall_back_to_an_older_complete_day(monkeypatch,tmp_path):
    import broker_collection_state as state
    window={"from_day":"2026-11-01","to_day":"2026-11-07"}
    calls=[]
    monkeypatch.setattr(state,"_root",lambda *_args,**_kwargs:tmp_path)
    monkeypatch.setattr(state,"_read_bound",lambda *_args,**_kwargs:b"seed")
    monkeypatch.setattr(state,"_load_seed",lambda *_:("a"*64,[{"scope":{"resource":"meritz.transactions","account_scope_sha256":"a"*64}}]))
    monkeypatch.setattr(state,"_read_pointer",lambda *_:b"pointer")
    monkeypatch.setattr(state,"_parse_pointer",lambda *_:{"run_folder":"current","manifest_sha256":"a"*64})
    monkeypatch.setattr(state,"_bundle",lambda *_args,**_kwargs:(calls.append(True) or {"finished_at":"2026-11-08T00:00:00Z"},b"older",{}))
    monkeypatch.setattr(adapter,"_run_windows",lambda *_:[("meritz.transactions",{"status":"PARTIAL"},{},window,"b"*64)])
    with pytest.raises(ValueError,match="LATEST_INCOMPLETE"):
        adapter._corroborate({"review":{"settlement_day":"2026-11-05"}},"a"*64)
    assert calls==[True]
