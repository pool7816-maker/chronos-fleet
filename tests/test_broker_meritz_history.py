from copy import deepcopy
import importlib
import json

import pytest

import broker_meritz_history as history


START, END = "2026-10-01", "2026-11-06"


def order(**changes):
    return {"oder_date": "20261105", "oder_no": 7, "orgl_oder_no": 0,
        "iscd": "PRIVATE.OQ", "seln_byov_clcd": "2", "oder_rctf_cncl_cls_code": "0",
        "oder_dqty": "4.0000000000", "cntg_dqty": "2.0000000000", "cntg_crnc_prc": "10.125",
        "cntg_camt": "20.25", "cntg_no": 12, "crcd": "USD",
        "oder_exec_ymdh": "2026-11-05 23:30:00", "cntg_ymdh": "2026-11-05 23:30:01", **changes}


def transaction(**changes):
    return {"tr_date": "20261105", "tran_srno": 5, "rcpy_srno": 0,
        "smcd": "123456", "smcd_name": "PRIVATE_SOURCE_DESCRIPTION", "tr_type_code": "05",
        "io_cls_code": "2", "cncl_yn": "N", "iscd": "PRIVATE.OQ",
        "if_tr_qty": "2.0000000000", "byng_unpr": "10.125", "frcr_tr_amt": "20.250",
        "if_fee_excl_amt": "20.25", "ovsc_deal_fee": "0.050", "intx": 0, **changes}


def envelope(rows, *, more="0", code="5766", key=None, at="2026-11-06T03:50:00+00:00", **extra):
    body = {"data": rows, "rsp_cd": code, "rsp_msg": "PRIVATE_BROKER_MESSAGE", "tr_cont": more}
    if key is not None:
        body["tr_cont_key"] = key
    return {"http_status": 200, "headers": {}, "read_at": at, "data": body, **extra}


class Caller:
    def __init__(self, *, orders=None, transactions=None, details=None):
        self.responses = {history.PATHS["orders"]: orders or [envelope([order()])],
            history.PATHS["transactions"]: transactions or [envelope([transaction()])],
            history.PATHS["details"]: details or [envelope([order(cntg_no=88)])]}
        self.calls = []

    def __call__(self, path, params):
        assert path in history.PATHS.values()
        self.calls.append((path, deepcopy(params)))
        item = self.responses[path].pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def collect(caller, **kwargs):
    return history.collect_history(caller, from_date=START, to_date=END, **kwargs)


def test_fixed_read_paths_and_explicit_date_basis_no_financial_import():
    caller = Caller()
    result = collect(caller)
    assert result["summary"]["status"] == "COMPLETE"
    assert caller.calls == [
        (history.PATHS["orders"], {"oder_sta_date":"20261001", "oder_fin_date":"20261106",
                                 "cntg_cls_code":"0", "seln_byov_clcd":"0"}),
        (history.PATHS["transactions"], {"from":"20261001", "to":"20261106", "sort":"ASC"})]
    assert result["scope"]["orders_date_basis"] == "ORDER_DATE"
    assert result["scope"]["transactions_date_basis"] == "BROKER_TRANSACTION_DATE"
    for name in ("complete", "financial_import_allowed", "historical_coverage_certified",
                 "settled_cash_certified", "atomic_account_snapshot", "db_writes", "execution_authority"):
        assert result["summary"][name] is False
    assert "PRIVATE" not in json.dumps(result["summary"])


def test_continuation_preserves_opaque_trailing_spaces_and_initial_filters():
    caller = Caller(orders=[envelope([order()], more="1", code="5762", key="opaque-key   "),
                            envelope([order(oder_no=8)])])
    result = collect(caller)
    assert result["summary"]["status"] == "COMPLETE"
    assert caller.calls[1][1] == {**caller.calls[0][1], "tr_cont":"1", "tr_cont_key":"opaque-key   "}
    assert result["resources"]["orders"]["row_count"] == 2


def test_nonunique_transaction_serial_and_identical_rows_are_preserved():
    row = transaction()
    caller = Caller(transactions=[envelope([row, deepcopy(row), transaction(byng_unpr="10.50")])])
    result = collect(caller)
    assert result["resources"]["transactions"]["row_count"] == 3
    assert result["summary"]["status"] == "COMPLETE"


def test_detail_is_bound_cumulative_observation_not_added_as_another_fill():
    source = order(cntg_no=0)
    caller = Caller(orders=[envelope([source, deepcopy(source)])],
                    details=[envelope([order(cntg_no=88, cntg_dqty="3.0", cntg_camt="30.375")])])
    result = collect(caller)
    assert len([c for c in caller.calls if c[0] == history.PATHS["details"]]) == 1
    assert result["resources"]["orders"]["row_count"] == 2
    assert result["resources"]["details"]["row_count"] == 1
    assert result["resources"]["orders"]["rows"][0]["cntg_dqty"] == "2.0000000000"
    assert result["resources"]["details"]["rows"][0]["cntg_dqty"] == "3.0"
    assert result["summary"]["detail_target_count"] == 1
    assert not any("amount" in key or "quantity" in key for key in result["summary"])


@pytest.mark.parametrize("code", ["5820", "5822"])
def test_explicit_empty_transactions_end_is_not_failure(code):
    result = collect(Caller(transactions=[envelope([], code=code)]))
    assert result["resources"]["transactions"]["status"] == "COMPLETE"
    assert result["resources"]["transactions"]["row_count"] == 0


@pytest.mark.parametrize("key,reason", [("x"*21,"CONTINUATION_LENGTH_CONFLICT"),
    ("x"*65,"CONTINUATION_KEY_INVALID"), ("   ","CONTINUATION_KEY_INVALID"),
    ("key\n", "CONTINUATION_KEY_INVALID"), (None,"CONTINUATION_KEY_INVALID")])
def test_contradictory_or_invalid_key_is_preserved_without_next_request(key, reason):
    response = envelope([order()], more="1", code="5762", key=key)
    caller = Caller(orders=[response])
    result = collect(caller)
    resource = result["resources"]["orders"]
    assert resource["status"] == "PARTIAL" and resource["reason_codes"] == [reason]
    assert resource["raw_pages"] == [response]
    assert len([c for c in caller.calls if c[0] == history.PATHS["orders"]]) == 1


def test_repeated_cursor_and_repeated_page_are_distinguished():
    caller = Caller(orders=[envelope([order()],more="1",code="5762",key="cursor"),
                            envelope([order(oder_no=8)],more="1",code="5762",key="cursor")])
    assert collect(caller)["resources"]["orders"]["reason_codes"] == ["CONTINUATION_LOOP"]
    caller = Caller(orders=[envelope([order()],more="1",code="5762",key="first"),
                            envelope([order()],more="1",code="5762",key="second")])
    result = collect(caller)["resources"]["orders"]
    assert result["reason_codes"] == ["REPEATED_PAGE"]
    assert len(result["raw_pages"]) == 2 and result["row_count"] == 1


def test_page_and_detail_budgets_fail_partial_without_increasing_calls():
    caller = Caller(orders=[envelope([order()],more="1",code="5762",key="next")])
    result = collect(caller, max_pages=1)
    assert result["resources"]["orders"]["reason_codes"] == ["PAGE_LIMIT"]
    caller = Caller(orders=[envelope([order(cntg_no=0)])])
    result = collect(caller, max_details=0)
    assert result["resources"]["details"]["reason_codes"] == ["DETAIL_LIMIT"]
    assert len(caller.calls) == 2 and result["summary"]["status"] == "PARTIAL"


@pytest.mark.parametrize("change", [{"oder_no":99}, {"oder_date":"20261104"},
    {"iscd":"OTHER.OQ"}, {"crcd":"KRW"}])
def test_detail_query_binding_mismatch_never_becomes_valid_row(change):
    result=collect(Caller(orders=[envelope([order(cntg_no=0)])],
                          details=[envelope([order(cntg_no=1, **change)])]))
    item=result["resources"]["details"]
    assert item["reason_codes"] == ["DETAIL_BINDING_MISMATCH"] and item["rows"] == []
    assert len(item["raw_pages"]) == 1


@pytest.mark.parametrize("response,reason", [
    (envelope([order()], code="5762"),"CONTINUATION_CODE_CONFLICT"),
    (envelope([order()],more="1"),"CONTINUATION_CODE_CONFLICT"),
    (envelope([order()],more=None),"UNKNOWN_CONTINUATION"),
    (envelope([order()],code=[]),"BROKER_REJECTED"),
    (envelope([order(oder_date="20260930")]),"OUTSIDE_REQUESTED_SCOPE"),
    (envelope([order(cntg_dqty="NaN")]),"DATA_SCHEMA"),
    (envelope([order()]*31),"PAGE_SIZE"),
    (envelope([order()],http_status=500),"HTTP_STATUS"),
    (envelope([order()],at="2026-11-06T12:50:00+09:00"),"RESPONSE_CONTRACT"),
])
def test_malformed_source_is_private_evidence_not_a_complete_resource(response, reason):
    item = collect(Caller(orders=[response]))["resources"]["orders"]
    assert item["status"] != "COMPLETE" and item["reason_codes"] == [reason]
    assert item["raw_pages"] == [response]


def test_read_time_regression_preserves_second_raw_page_but_not_valid_rows():
    caller=Caller(orders=[envelope([order()],more="1",code="5762",key="next"),
                          envelope([order(oder_no=8)],at="2026-11-06T03:49:59+00:00")])
    item=collect(caller)["resources"]["orders"]
    assert item["reason_codes"] == ["READ_TIME_REGRESSION"] and item["row_count"] == 1
    assert item["page_count"] == 2


def test_transport_failure_is_fixed_code_and_other_resource_is_still_read():
    caller=Caller(orders=[ValueError("PRIVATE_TOKEN_AND_BROKER_MESSAGE")])
    result=collect(caller)
    assert result["resources"]["orders"]["reason_codes"] == ["TRANSPORT_FAILED"]
    assert result["summary"]["status"] == "PARTIAL"
    assert "PRIVATE" not in json.dumps(result["summary"])
    assert result["resources"]["transactions"]["row_count"] == 1


def test_grouped_price_is_validated_without_mutating_source_or_guessing_currency():
    row=transaction(byng_unpr="1,234.125",frcr_tr_amt="-12.50",intx=123)
    result=collect(Caller(transactions=[envelope([row])]))
    saved=result["resources"]["transactions"]["rows"][0]
    assert saved == row and "crcd" not in saved and "settlement_date" not in saved
    bad=collect(Caller(transactions=[envelope([transaction(byng_unpr="12,34")])]))
    assert bad["resources"]["transactions"]["reason_codes"] == ["DATA_SCHEMA"]


def test_cash_transaction_exact_blank_quantity_and_price_remain_unreported():
    row = transaction(iscd="", if_tr_qty="", byng_unpr="", smcd_name="입금")
    result = collect(Caller(transactions=[envelope([row])]))
    item = result["resources"]["transactions"]
    assert item["status"] == "COMPLETE" and item["rows"] == [row]
    assert item["rows"][0]["if_tr_qty"] == "" and item["rows"][0]["byng_unpr"] == ""
    assert result["summary"]["financial_import_allowed"] is False


@pytest.mark.parametrize("name,value", [("if_tr_qty",None), ("byng_unpr",None),
    ("if_tr_qty"," "), ("byng_unpr","not-reported"), ("frcr_tr_amt", "")])
def test_only_exact_blanks_in_the_two_observed_transaction_fields_are_allowed(name,value):
    item = collect(Caller(transactions=[envelope([transaction(**{name:value})])]))["resources"]["transactions"]
    assert item["reason_codes"] == ["DATA_SCHEMA"] and item["rows"] == []


def test_detail_multiple_execution_rows_are_preserved_without_summing_history():
    first = order(cntg_no=88, cntg_dqty="2", cntg_camt="20.25")
    second = order(cntg_no=89, cntg_dqty="1", cntg_camt="10.125")
    result = collect(Caller(orders=[envelope([order(cntg_no=0, cntg_dqty="3", cntg_camt="30.375")])],
        details=[envelope([first,second])]))
    item = result["resources"]["details"]
    assert item["status"] == "COMPLETE" and item["row_count"] == 2
    assert item["rows"] == [first,second]
    assert result["resources"]["orders"]["rows"][0]["cntg_dqty"] == "3"
    assert result["summary"]["financial_import_allowed"] is False


def test_detail_second_row_foreign_binding_rejects_whole_validated_page():
    response = envelope([order(cntg_no=88), order(cntg_no=89, oder_no=999)])
    result = collect(Caller(orders=[envelope([order(cntg_no=0)])], details=[response]))
    item = result["resources"]["details"]
    assert item["reason_codes"] == ["DETAIL_BINDING_MISMATCH"]
    assert item["rows"] == [] and item["raw_pages"] == [response]


def test_detail_duplicate_execution_id_is_partial_but_rows_are_not_deleted():
    first, second = order(cntg_no=88), order(cntg_no=88, cntg_dqty="1")
    result = collect(Caller(orders=[envelope([order(cntg_no=0)])], details=[envelope([first,second])]))
    item = result["resources"]["details"]
    assert item["status"] == "PARTIAL" and item["reason_codes"] == ["DETAIL_DUPLICATE_EXECUTION"]
    assert item["rows"] == [first,second] and item["row_count"] == 2


def test_detail_oversized_array_preserves_raw_without_accepting_financial_rows():
    response = envelope([order(cntg_no=index+1) for index in range(1001)])
    result = collect(Caller(orders=[envelope([order(cntg_no=0)])], details=[response]))
    item = result["resources"]["details"]
    assert item["reason_codes"] == ["DETAIL_ROW_LIMIT"] and item["rows"] == []
    assert item["raw_pages"] == [response]


@pytest.mark.parametrize("kwargs", [{"from_date":"00000000"}, {"to_date":"2026-02-30"},
    {"from_date":"2026-11-07"}, {"max_pages":True}, {"max_pages":0}, {"max_details":21}])
def test_invalid_parameters_fail_before_any_callback(kwargs):
    caller=Caller()
    params={"from_date":START,"to_date":END,**kwargs}
    with pytest.raises(history.MeritzHistoryError) as error:
        history.collect_history(caller,**params)
    assert str(error.value) in {"MERITZ_HISTORY_RANGE","MERITZ_HISTORY_LIMITS"}
    assert caller.calls == []


def test_reload_does_not_make_network_or_file_access(monkeypatch):
    import builtins
    import socket
    def blocked(*a,**k):raise AssertionError("unexpected IO")
    monkeypatch.setattr(builtins,"open",blocked)
    monkeypatch.setattr(socket,"create_connection",blocked)
    assert importlib.reload(history).CONTRACT == "chronos.broker_meritz_history.v1"
