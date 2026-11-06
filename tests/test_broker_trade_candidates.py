from copy import deepcopy
from datetime import datetime
from decimal import Decimal
import hashlib
import importlib
import json

import pytest

import broker_trade_candidates as module

PIN="a"*64
REVIEWED="2026-11-07T03:00:00+00:00"
OBSERVED="2026-11-07T02:00:00+00:00"
SOURCE_AT="2026-11-06T03:00:00+00:00"
SYMBOLS={"QLD.OQ":"QLD","BAC.N":"BAC"}


def row(**changes):
    return {"oder_date":"20261105","oder_no":98765432101,"orgl_oder_no":0,
        "iscd":"QLD.OQ","seln_byov_clcd":"2","oder_rctf_cncl_cls_code":"0",
        "cntg_no":12345678901,"cntg_dqty":"3.25","cntg_crnc_prc":"12.34567890",
        "cntg_camt":"40.1235","crcd":"USD","account_no":"PRIVATE_ACCOUNT_SENTINEL",**changes}


def resource(rows=(), status="COMPLETE"):
    values=deepcopy(list(rows))
    body={"rsp_cd":"5766","tr_cont":"0","data":deepcopy(values),"rsp_msg":"PRIVATE_BROKER_MESSAGE"}
    raw=json.dumps(body,ensure_ascii=False,separators=(",",":"))
    pages=[{"data":body,"raw_body_utf8":raw,"source_sha256":hashlib.sha256(raw.encode()).hexdigest(),
            "http_status":200,"headers":{},"read_at":SOURCE_AT}] if values else []
    return {"rows":values,"status":status,"raw_pages":pages}


def history(rows=None,details=(),status="COMPLETE"):
    return {"contract":"chronos.broker_meritz_history.v1","provider":"meritz",
        "scope":{"from_date":"2026-09-01","to_date":"2026-11-06","orders_date_basis":"ORDER_DATE"},
        "resources":{"orders":resource([row()] if rows is None else rows),
                     "details":resource(details),"transactions":resource()},"summary":{"status":status}}


def ledger(rows=()):
    return {"rows":list(rows),"observed_at":OBSERVED,"state_token":"PRIVATE_OWNER_STATE_TOKEN"}


def trade(**changes):
    return {"id":41,"date":"2026-11-05","ticker":"QLD","action":"BUY",
        "quantity":"3.25","price":"12.34567890","memo":"PRIVATE_LEDGER_NOTE",**changes}


def overlay(**changes):
    return {"kind":"USER_DECLARED_FEE_FREE","confirmed_at":"2026-11-06T04:00:00+00:00",
        "from_date":"2026-11-01","to_date":"2026-11-06",**changes}


def build(source=None,book=None,**kwargs):
    return module.build_candidates(source or history(),book or ledger(),reviewed_at=REVIEWED,
        source_manifest_sha256=PIN,symbols=SYMBOLS,**kwargs)


def test_observational_projection_is_deterministic_private_id_free_and_never_a_writer():
    source,book=history(),ledger()
    before=deepcopy((source,book))
    first,second=build(source,book),build(source,book)
    assert first==second and (source,book)==before
    candidate=first["candidates"][0]
    assert candidate["state"]=="REVIEW_REQUIRED" and candidate["quantity"]=="3.25"
    assert candidate["average_price"]=="12.34567890" and candidate["gross_amount"]=="40.1235"
    assert candidate["trade_date_basis"]=="ORDER_DATE_ONLY"
    assert candidate["settlement_date"] is None and candidate["fx_rate"] is None and candidate["fee_usd"] is None
    assert len(candidate["observational_candidate_id"])==64
    text=json.dumps(first)
    for hidden in ("PRIVATE_ACCOUNT_SENTINEL","PRIVATE_BROKER_MESSAGE","PRIVATE_OWNER_STATE_TOKEN",
                   "98765432101","12345678901"):
        assert hidden not in text
    for flag in ("financial_import_allowed","canonical_write","original_opening_changed","db_writes","execution_authority"):
        assert first[flag] is False


def test_closed_trade_is_possible_match_never_certified_duplicate_or_imported():
    source=history([row(iscd="BAC.N",oder_date="20260917")])
    result=build(source,ledger([trade(ticker="BAC",date="2026-09-17")]),fee_confirmation=overlay())
    item=result["candidates"][0]
    assert item["state"]=="POSSIBLE_MATCH" and item["possible_existing_trade_ids"]==[41]
    assert item["fee_usd"] is None and "FEE_UNKNOWN" in item["missing_codes"]
    assert result["financial_import_allowed"] is False


def test_explicit_fee_free_overlay_is_scoped_and_does_not_change_gross():
    item=build(fee_confirmation=overlay())["candidates"][0]
    assert item["fee_usd"]=="0" and item["fee_basis"]=="USER_DECLARED_FEE_FREE"
    assert item["gross_amount"]=="40.1235" and "FEE_UNKNOWN" not in item["missing_codes"]
    assert build()["candidates"][0]["fee_usd"] is None
    assert build(history([row(crcd="KRW")]),fee_confirmation=overlay())["candidates"][0]["fee_usd"] is None


@pytest.mark.parametrize("value", [{},overlay(kind="AUTO_ESTIMATE"),overlay(provider="TOSS"),
    overlay(extra=True),overlay(confirmed_at="2026-11-08T00:00:00Z"),overlay(from_date="2026-11-07"),
    overlay(to_date="2026-11-08")])
def test_invalid_fee_confirmation_never_silently_means_zero(value):
    with pytest.raises(module.BrokerCandidateError,match="BROKER_CANDIDATE_FEE_CONFIRMATION"):
        build(fee_confirmation=value)


def test_identical_existing_trades_remain_ambiguous_no_arbitrary_dedup():
    result=build(book=ledger([trade(id=41),trade(id=42)]))
    item=result["candidates"][0]
    assert item["state"]=="AMBIGUOUS_MATCH" and item["possible_existing_trade_ids"]==[41,42]
    assert "AMBIGUOUS_EXISTING_MATCH" in item["missing_codes"]


@pytest.mark.parametrize('detail', [row(cntg_no=0), row(cntg_dqty='0')])
def test_missing_execution_id_or_unfilled_detail_does_not_confirm_execution(detail):
    result=build(history([row(cntg_no=0)], details=[detail]))
    assert 'DETAILS_UNVERIFIED' in result['candidates'][0]['missing_codes']
    assert result['candidates'][0]['state']=='BLOCKED'


def test_utf8_bom_original_response_bytes_remain_bound():
    data = history([row()])
    for resource in data['resources'].values():
        for page in resource['raw_pages']:
            page['raw_body_utf8'] = '\ufeff' + page['raw_body_utf8']
            page['source_sha256'] = hashlib.sha256(page['raw_body_utf8'].encode('utf-8')).hexdigest()
    result = build(data)
    assert len(result['candidates']) == 1 and not result['source_issues']


def test_distinct_native_orders_can_share_economic_match_only_ambiguously():
    result=build(history([row(),row(oder_no=98765432102)]),ledger([trade()]))
    assert result["counts"]["ambiguous_matches"]==2
    assert all("SHARED_EXISTING_MATCH" in c["missing_codes"] for c in result["candidates"])
    assert result["candidates"][0]["observational_candidate_id"]!=result["candidates"][1]["observational_candidate_id"]


def test_match_uses_decimal_quantity_and_price_tolerances_without_float_rounding():
    result=build(book=ledger([trade(quantity="3.250000009",price="12.345678909")]))
    assert result["candidates"][0]["state"]=="POSSIBLE_MATCH"
    result=build(book=ledger([trade(quantity="3.250000011")]))
    assert result["candidates"][0]["possible_existing_trade_ids"]==[]


def test_zero_unfilled_order_is_counted_as_excluded_not_a_fake_zero_trade():
    source=history([row(cntg_dqty="0",cntg_crnc_prc="0",cntg_camt="0")])
    result=build(source)
    assert result["state"]=="NO_EXECUTIONS" and result["candidates"]==[]
    assert result["counts"]["unfilled_excluded"]==1


def test_detail_fills_do_not_get_added_to_cumulative_history_quantity():
    source=history([row(cntg_no=0)],details=[row(cntg_no=1,cntg_dqty="2"),row(cntg_no=2,cntg_dqty="1.25")])
    result=build(source)
    assert len(result["candidates"])==1 and result["candidates"][0]["quantity"]=="3.25"
    assert "DETAILS_UNVERIFIED" not in result["candidates"][0]["missing_codes"]


def test_foreign_symbol_detail_does_not_complete_history_binding():
    result=build(history([row(cntg_no=0)],details=[row(iscd="BAC.N")]))
    assert "DETAILS_UNVERIFIED" in result["candidates"][0]["missing_codes"]
    assert result["state"]=="BLOCKED"


def test_gross_check_uses_decimal_source_quantum_boundary():
    good=row(cntg_dqty="1",cntg_crnc_prc="10",cntg_camt="10.0001")
    bad=row(cntg_dqty="1",cntg_crnc_prc="10",cntg_camt="10.000100001")
    assert "GROSS_MISMATCH" not in build(history([good]))["candidates"][0]["missing_codes"]
    assert "GROSS_MISMATCH" in build(history([bad]))["candidates"][0]["missing_codes"]


@pytest.mark.parametrize("changes,code", [
    ({"cntg_dqty":"-1"},"EXECUTION_NUMBER_INVALID"),({"cntg_crnc_prc":"bad"},"EXECUTION_NUMBER_INVALID"),
    ({"cntg_camt":"40.13"},"GROSS_MISMATCH"),({"cntg_dqty":"0","cntg_camt":"1"},"EXECUTION_NUMBER_INVALID"),
    ({"crcd":""},"CURRENCY_UNKNOWN"),({"crcd":"JPY"},"CURRENCY_UNSUPPORTED"),
    ({"iscd":"UNKNOWN.OQ"},"UNMAPPED_SYMBOL"),({"oder_date":"20260230"},"ORDER_DAY_INVALID"),
    ({"oder_date":"20261201"},"FUTURE_ORDER_DAY"),({"seln_byov_clcd":"secret"},"ACTION_UNKNOWN"),
    ({"cntg_no":0},"DETAILS_UNVERIFIED"),({"oder_rctf_cncl_cls_code":"2"},"ORDER_CANCELLED_REVIEW")])
def test_invalid_or_uncertified_economics_are_blocked_with_fixed_codes(changes,code):
    item=build(history([row(**changes)]))["candidates"][0]
    assert item["state"]=="BLOCKED" and code in item["missing_codes"]


def test_unknown_symbol_is_not_guessed_from_an_exchange_suffix():
    result=module.build_candidates(history(),ledger(),reviewed_at=REVIEWED,source_manifest_sha256=PIN)
    assert result["candidates"][0]["symbol"] is None and result["state"]=="BLOCKED"


def test_duplicate_native_order_observations_are_blocked_without_row_deletion():
    result=build(history([row(),row()]))
    assert len(result["candidates"])==2 and result["counts"]["blocked"]==2
    assert all("DUPLICATE_ORDER_IDENTITY" in c["missing_codes"] for c in result["candidates"])
    conflict=build(history([row(),row(cntg_dqty="2",cntg_camt="24.6914")]))
    assert all("CONFLICTING_ORDER_REVISIONS" in c["missing_codes"] for c in conflict["candidates"])


def test_revision_chain_remains_a_review_observation_without_choosing_original():
    result=build(history([row(orgl_oder_no=55,oder_rctf_cncl_cls_code="1")]))
    item=result["candidates"][0]
    assert item["state"]=="REVIEW_REQUIRED" and "ORDER_REVISION_CHAIN" in item["missing_codes"]
    assert result["financial_import_allowed"] is False


def test_partial_or_unbound_rows_cannot_look_ready():
    source=history(status="PARTIAL")
    assert "SOURCE_PARTIAL" in build(source)["candidates"][0]["missing_codes"]
    source=history();source["resources"]["orders"]["raw_pages"]=[]
    item=build(source)["candidates"][0]
    assert item["state"]=="BLOCKED" and "SOURCE_BYTES_UNAVAILABLE" in item["missing_codes"]
    source=history();source["resources"]["orders"]["rows"][0]["cntg_dqty"]="1"
    assert "SOURCE_ROWS_UNBOUND" in build(source)["candidates"][0]["missing_codes"]


def test_source_body_or_original_byte_hash_tamper_fails_with_no_raw_leak():
    source=history();source["resources"]["orders"]["raw_pages"][0]["data"]["rsp_msg"]="PRIVATE_TAMPER"
    with pytest.raises(module.BrokerCandidateError,match="BROKER_CANDIDATE_SOURCE_HASH") as exc:
        build(source)
    assert "PRIVATE" not in str(exc.value)
    source=history();source["resources"]["orders"]["raw_pages"][0]["source_sha256"]="b"*64
    with pytest.raises(module.BrokerCandidateError,match="BROKER_CANDIDATE_SOURCE_HASH"):
        build(source)


def test_external_pin_is_bound_to_observation_but_not_claimed_independently_certified():
    first=build()
    second=module.build_candidates(history(),ledger(),reviewed_at=REVIEWED,source_manifest_sha256="b"*64,symbols=SYMBOLS)
    assert first["candidates"][0]["observational_candidate_id"]!=second["candidates"][0]["observational_candidate_id"]
    assert first["source_manifest_binding_certified"] is False
    source=history();source["source_manifest_sha256"]="b"*64
    with pytest.raises(module.BrokerCandidateError,match="BROKER_CANDIDATE_SOURCE_PIN"):
        build(source)


def test_unusable_ledger_rows_block_rather_than_imply_a_new_trade():
    item=build(book=ledger([trade(quantity=None)]))["candidates"][0]
    assert item["state"]=="BLOCKED" and "LEDGER_ROWS_UNUSABLE" in item["missing_codes"]


def test_match_references_are_bounded_with_explicit_full_count():
    result=build(book=ledger([trade(id=n+1) for n in range(101)]))
    item=result["candidates"][0]
    assert len(item["possible_existing_trade_ids"])==100 and item["possible_existing_trade_count"]==101
    assert item["state"]=="BLOCKED" and "MATCH_REFERENCES_TRUNCATED" in item["missing_codes"]


@pytest.mark.parametrize("kind",["history","ledger"])
def test_future_observation_is_not_accepted(kind):
    source,book=history(),ledger()
    if kind=="history":source["resources"]["orders"]["raw_pages"][0]["read_at"]="2026-11-08T00:00:00Z"
    else:book["observed_at"]="2026-11-08T00:00:00Z"
    with pytest.raises(module.BrokerCandidateError,match="BROKER_CANDIDATE_FUTURE_SOURCE"):
        build(source,book)


def test_missing_resource_and_bounded_ledger_fail_safe():
    source=history();del source["resources"]["details"]
    with pytest.raises(module.BrokerCandidateError,match="BROKER_CANDIDATE_HISTORY"):
        build(source)
    with pytest.raises(module.BrokerCandidateError,match="BROKER_CANDIDATE_LEDGER"):
        build(book=ledger([trade()]*10001))


def test_import_has_no_explicit_file_or_network_operations(monkeypatch):
    import builtins,socket
    def blocked(*args,**kwargs):raise AssertionError("Unexpected IO")
    monkeypatch.setattr(builtins,"open",blocked)
    monkeypatch.setattr(socket,"create_connection",blocked)
    assert importlib.reload(module).CONTRACT=="chronos.broker_trade_candidates.v1"
