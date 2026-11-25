from copy import deepcopy
from datetime import date, timedelta
import hashlib
import json

import pytest

import broker_meritz_settlement as source
from database import kst_today
from tests.test_broker_meritz_history import Caller, collect, order, transaction, envelope

ACCOUNT = "055e1eb7-d3bb-40d1-9235-22664a84fd26"


def history():
    trade = kst_today() - timedelta(days=4)
    settle = trade + timedelta(days=1)
    day = trade.strftime("%Y%m%d")
    filled = order(oder_date=day, oder_no=7, cntg_no=99, cntg_dqty="2", cntg_crnc_prc="10", cntg_camt="20",
                   iscd="QQQ.OQ", oder_exec_ymdh=trade.isoformat()+" 23:00:00", cntg_ymdh=trade.isoformat()+" 23:00:01")
    cash = transaction(tr_date=settle.strftime("%Y%m%d"), smcd="255070", smcd_name="해외주식 매수", iscd="QQQ.OQ",
                       if_tr_qty="2", byng_unpr="10", frcr_tr_amt="20", if_fee_excl_amt="26000",
                       frcr_tfam_nwrm="80", ovsc_deal_fee="0", deal_fee=0, fee=0, intx=0, rstx=0, srtx=0, trtx=0)
    prior = {**cash, "smcd": "112040", "smcd_name": "슈퍼365-USDRP매도", "kor_isnm": "슈퍼365-USDRP", "iscd": "", "if_tr_qty": "",
             "byng_unpr": "", "io_cls_code": "1", "frcr_tfam_nwrm": "100", "frcr_tr_amt": "100"}
    # Fixed source helpers use a known range; construct the actual collector
    # response on these relative fixture dates, never a live broker call.
    from broker_meritz_history import collect_history
    caller = Caller(orders=[envelope([filled])], transactions=[envelope([prior, cash])])
    value = collect_history(caller, from_date=trade.isoformat(), to_date=settle.isoformat())
    for resource in value["resources"].values():
        for page in resource["raw_pages"]:
            page["read_at"] = (kst_today() - timedelta(days=1)).isoformat()+"T03:00:00+00:00"
            raw = json.dumps(page["data"], ensure_ascii=False)
            page.update(raw_body_utf8=raw, source_sha256=hashlib.sha256(raw.encode()).hexdigest())
    return value


def build(value):
    return source.api_bundle(value, account_uuid=ACCOUNT, account_scope_sha256="a"*64, source_manifest_sha256="b"*64,
                             order_day=value["scope"]["from_date"], order_no=7, symbols={"QQQ.OQ":"QQQ"})


def test_api_cash_debit_is_settlement_and_reporting_amount_is_not_invented_usd():
    bundle = build(history())
    value = source.verify(bundle, today=kst_today().isoformat())
    assert value["settlement_basis"] == source.API_BASIS
    assert value["net_cash_usd"] == "20" and value["statement_sha256"] is None
    assert value["amount_krw"] is None
    altered = deepcopy(bundle)
    altered["review"]["cash_before_usd"] = "99"
    with pytest.raises(ValueError, match="API_BINDING"):
        source.verify(altered, today=kst_today().isoformat())


@pytest.mark.parametrize('action',['BUY','SELL'])
def test_reported_costs_use_the_exact_usd_balance_change_not_mixed_currency_fields(action):
    value=history();orders=value['resources']['orders']['rows'];rows=value['resources']['transactions']['rows']
    rows[-1].update(ovsc_deal_fee='650',frcr_tfam_nwrm='79.5' if action=='BUY' else '119.5')
    if action=='SELL':
        orders[0]['seln_byov_clcd']='1';rows[-1].update(smcd='255040',io_cls_code='1')
    for name in ('orders','transactions'):
        resource=value['resources'][name]
        resource['raw_pages'][0]['data']['data']=deepcopy(resource['rows'])
        raw=json.dumps(resource['raw_pages'][0]['data'],ensure_ascii=False)
        resource['raw_pages'][0].update(raw_body_utf8=raw,source_sha256=hashlib.sha256(raw.encode()).hexdigest())
    verified=source.verify(build(value),today=kst_today().isoformat())
    assert verified['fees_usd']=='0.5' and verified['net_cash_usd']==('20.5' if action=='BUY' else '19.5')
    assert verified['amount_krw'] is None


@pytest.mark.parametrize("mutation", ["estimated_only", "raw_changed", "partial", "unknown_previous_currency", "non_usd_rp", "ambiguous_cash"])
def test_estimates_incomplete_raw_changed_or_ambiguous_sources_do_not_certify_settlement(mutation):
    value = history()
    resource = value["resources"]["transactions"]
    if mutation == "partial":
        resource["status"] = "PARTIAL"
    elif mutation == "raw_changed":
        resource["raw_pages"][0]["raw_body_utf8"] += " "
    else:
        rows = resource["rows"]
        if mutation == "estimated_only": rows.pop()
        elif mutation == "unknown_previous_currency": rows[0]["smcd"] = "000000"
        elif mutation == "non_usd_rp": rows[0]["kor_isnm"] = "원화RP"
        else: rows.append(deepcopy(rows[-1]))
        resource["raw_pages"][0]["data"]["data"] = deepcopy(rows)
        raw = json.dumps(resource["raw_pages"][0]["data"], ensure_ascii=False)
        resource["raw_pages"][0].update(raw_body_utf8=raw, source_sha256=hashlib.sha256(raw.encode()).hexdigest())
    with pytest.raises(ValueError):
        build(value)


def test_new_symbol_and_current_details_work_after_the_original_archive_window_has_expired():
    recent = history()
    old = deepcopy(recent)
    for resource in old["resources"].values():
        for row in resource["rows"]:
            field = "tr_date" if "tr_date" in row else "oder_date"
            from datetime import date
            row[field] = (date.fromisoformat(source.day(row[field],compact=True))-timedelta(days=60)).strftime("%Y%m%d")
    for key in ("from_date","to_date"):
        from datetime import date
        old["scope"][key]=(date.fromisoformat(old["scope"][key])-timedelta(days=60)).isoformat()
    # Update raw pages to the exact supplied rows, preserving complete-day
    # sources. This fixture is synthetic; no stored private broker data is used.
    for value in (old,recent):
        for name,resource in value["resources"].items():
            for page in resource["raw_pages"]:
                page["data"]["data"] = deepcopy(resource["rows"])
                raw=json.dumps(page["data"],ensure_ascii=False)
                page.update(raw_body_utf8=raw,source_sha256=hashlib.sha256(raw.encode()).hexdigest())
    filled = recent["resources"]["orders"]["rows"][0].copy()
    filled["iscd"]="NEW.OQ"
    detail = deepcopy(recent["resources"]["orders"])
    detail["rows"]=[filled.copy()]
    detail["path"]="/trading/v1/overseas/orders/detail"
    recent["resources"]["details"]=detail
    recent["resources"]["orders"]["rows"][0].update(iscd="NEW.OQ",cntg_no=0)
    recent["resources"]["transactions"]["rows"][-1]["iscd"]="NEW.OQ"
    for resource in recent["resources"].values():
        for page in resource["raw_pages"]:
            page["data"]["data"]=deepcopy(resource["rows"])
            raw=json.dumps(page["data"],ensure_ascii=False)
            page.update(raw_body_utf8=raw,source_sha256=hashlib.sha256(raw.encode()).hexdigest())
    combined={"contract":"chronos.meritz_settlement_sources.v1","provider":"meritz","summary":{"status":"COMPLETE"},
              "scope":{"from_date":old["scope"]["from_date"],"to_date":recent["scope"]["to_date"]},
              "resources":{name:[{"from_day":value["scope"]["from_date"],"to_day":value["scope"]["to_date"],
                                    "resource":value["resources"][name]} for value in (old,recent)]
                           for name in ("orders","details","transactions")}}
    result=source.api_bundle(combined,account_uuid=ACCOUNT,account_scope_sha256="a"*64,source_manifest_sha256="b"*64,
                             order_day=recent["scope"]["from_date"],order_no=7,symbols={"NEW.OQ":"NEW"})
    verified=source.verify(result,today=kst_today().isoformat())
    assert verified["ticker"]=="NEW" and verified["fill_ids"]==[99]


def test_many_closed_collection_parts_preserve_settlement_and_raw_validation():
    value = history()
    order_day = value["scope"]["from_date"]
    start = date.fromisoformat(order_day) - timedelta(days=17)
    through = value["scope"]["to_date"]
    resources = {}
    for name, resource in value["resources"].items():
        parts = []
        if name in ("orders", "transactions"):
            for offset in range(17):
                previous_day = (start + timedelta(days=offset)).isoformat()
                empty = deepcopy(resource)
                empty["rows"].clear()
                page = empty["raw_pages"][0]
                page["data"]["data"] = []
                raw = json.dumps(page["data"], ensure_ascii=False)
                page.update(raw_body_utf8=raw, source_sha256=hashlib.sha256(raw.encode()).hexdigest())
                parts.append({"from_day": previous_day, "to_day": previous_day, "resource": empty})
        resources[name] = parts + [{"from_day": order_day, "to_day": through, "resource": resource}]
    combined = {"contract": "chronos.meritz_settlement_sources.v1", "provider": "meritz",
                "summary": {"status": "COMPLETE"}, "scope": {"from_date": start.isoformat(), "to_date": through},
                "resources": resources}

    bundle = source.api_bundle(combined, account_uuid=ACCOUNT, account_scope_sha256="a" * 64,
                               source_manifest_sha256="b" * 64, order_day=order_day, order_no=7,
                               symbols={"QQQ.OQ": "QQQ"})
    verified = source.verify(bundle, today=kst_today().isoformat())
    assert verified == source.verify(build(value), today=kst_today().isoformat())

    damaged = deepcopy(bundle)
    damaged["api_history"]["resources"]["orders"][0]["resource"]["raw_pages"][0]["raw_body_utf8"] += " "
    with pytest.raises(ValueError, match="SOURCE_HASH"):
        source.verify(damaged, today=kst_today().isoformat())

    oversized = deepcopy(bundle)
    orders = oversized["api_history"]["resources"]["orders"]
    orders.extend([orders[0]] * (source.MAX_SOURCE_PARTS + 1 - len(orders)))
    with pytest.raises(ValueError, match="API_SOURCE"):
        source.verify(oversized, today=kst_today().isoformat())
