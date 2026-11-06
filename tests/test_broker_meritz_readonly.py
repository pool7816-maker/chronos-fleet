from copy import deepcopy
import json

import pytest

import broker_meritz_readonly as meritz


AT = "2026-11-06T07:00:00Z"


def response(data, *, code="5766", more="0", key=None, http=200, at=AT):
    body = {"rsp_cd": code, "rsp_msg": "private-broker-message", "data": data}
    if more is not None:
        body["tr_cont"] = more
    if key is not None:
        body["tr_cont_key"] = key
    return {"data": body, "headers": {}, "http_status": http, "read_at": at}


def holding(symbol="AAPL.OQ", kind="1"):
    return {"iscd": symbol, "ovrs_stck_symb_iscd": symbol.split(".")[0],
            "ovrs_exch_vndr_idno": "0537", "crcd": "USD", "rmnd_clcd": kind,
            "rmnd_dqty": "0.1234567890", "seln_able_dqty": "0.0000000000",
            "avrg_unpr": "123.456789", "frcr_vltn_amt": "15.123", "exrt": "1400.1234"}


def currency():
    return {"crcd": "USD", "frcr_amt": "100.000", "estm_frcr_amt": "200.000",
            "vltn_exrt": "1400.1234"}


def transport(holdings=None, currencies=None, valuation=None):
    scripts = {
        "valuation": [valuation or response({"aset_vltn_amt": 123456})],
        "holdings": holdings if holdings is not None else [response([holding()])],
        "currencies": currencies if currencies is not None else [response([currency()])],
    }
    calls = []

    def call(path, params, *, headers=None):
        assert path in meritz.ALLOWED_GET_PATHS
        assert headers is None
        calls.append((path, deepcopy(params)))
        name = dict((path, name) for name, path in meritz.RESOURCE_PATHS)[path]
        result = scripts[name].pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    return call, calls


def test_complete_snapshot_preserves_private_evidence_but_public_summary_is_counts_only(capsys):
    call, calls = transport()
    result = meritz.collect_snapshot(call)
    assert len(calls) == 3 and result["status"] == "COMPLETE"
    safe = result["summary"]
    assert safe["resources"]["holdings"]["row_count"] == 1
    assert safe["read_access_observed"]
    assert safe["broker_read_only_entitlement"] == "UNVERIFIED"
    assert not safe["db_writes"] and not safe["execution_authority"]
    assert not safe["settled_cash_certified"] and not safe["atomic_account_snapshot"]
    assert safe["historical_coverage"] == "NOT_REQUESTED"
    assert result["resources"]["holdings"]["raw_pages"][0]["data"]["data"][0] == holding()
    public = json.dumps(safe)
    assert all(secret not in public for secret in ("AAPL", "123456", "1400.1234", "private-broker-message"))
    assert capsys.readouterr().out == "" and capsys.readouterr().err == ""


def test_pagination_preserves_exact_spaces_in_query_and_never_uses_headers():
    key = "opaque-key" + " " * 150
    call, calls = transport(holdings=[response([holding()], code="5762", more="1", key=key),
                                        response([holding("MSFT.OQ")])])
    result = meritz.collect_snapshot(call)
    holding_calls = [params for path, params in calls if path.endswith("holdings")]
    assert holding_calls == [{}, {"tr_cont": "1", "tr_cont_key": key}]
    assert result["resources"]["holdings"]["status"] == "COMPLETE"
    assert result["resources"]["holdings"]["row_count"] == 2


@pytest.mark.parametrize("more,code,key,reason", [
    (None, "5766", None, "UNKNOWN_CONTINUATION"),
    ("9", "5766", None, "UNKNOWN_CONTINUATION"),
    ("0", "5762", None, "CONTINUATION_CODE_CONFLICT"),
    ("1", "5766", "next", "CONTINUATION_CODE_CONFLICT"),
    ("1", "5762", None, "CONTINUATION_KEY_INVALID"),
    ("1", "5762", " " * 10, "CONTINUATION_KEY_INVALID"),
    ("1", "5762", "next\r\nheader", "CONTINUATION_KEY_INVALID"),
    ("1", "5762", "x" * 201, "CONTINUATION_KEY_INVALID"),
])
def test_unknown_or_contradictory_paging_stops_without_guessing(more, code, key, reason):
    call, calls = transport(holdings=[response([holding()], more=more, code=code, key=key)])
    result = meritz.collect_snapshot(call)
    item = result["resources"]["holdings"]
    assert item["status"] == "PARTIAL" and item["reason_codes"] == [reason]
    assert len(calls) == 3


def test_page_and_row_budgets_stop_with_partial_evidence():
    first = response([holding()], code="5762", more="1", key="first")
    call, calls = transport(holdings=[first])
    result = meritz.collect_snapshot(call, max_pages=1)
    assert result["resources"]["holdings"]["reason_codes"] == ["PAGE_LIMIT"]
    assert len(calls) == 3
    call, calls = transport(holdings=[first, response([holding("MSFT.OQ")])])
    item = meritz.collect_snapshot(call, max_rows=1)["resources"]["holdings"]
    assert item["status"] == "PARTIAL" and item["reason_codes"] == ["ROW_LIMIT"]
    assert item["row_count"] == 1 and len(item["raw_pages"]) == 2


def test_repeated_key_and_rows_are_not_silently_counted_twice():
    first = response([holding()], code="5762", more="1", key="same-key")
    second = response([holding("MSFT.OQ")], code="5762", more="1", key="same-key")
    call, _ = transport(holdings=[first, second])
    assert meritz.collect_snapshot(call)["resources"]["holdings"]["reason_codes"] == ["CONTINUATION_LOOP"]
    call, _ = transport(holdings=[first, response([holding()])])
    item = meritz.collect_snapshot(call)["resources"]["holdings"]
    assert item["reason_codes"] == ["DUPLICATE_ROW"] and item["row_count"] == 1


def test_same_security_in_general_and_fractional_buckets_remains_separate():
    call, _ = transport(holdings=[response([holding(), holding(kind="2")])])
    assert meritz.collect_snapshot(call)["resources"]["holdings"]["row_count"] == 2


def test_loan_identity_is_explicit_and_other_buckets_do_not_use_optional_loan_fields():
    general = holding(); general["loan_date"] = []
    loan = holding(kind="3")
    loan.update(loan_date="20261105", loan_dtl_type_code="0251", loan_srno=1)
    other_loan = deepcopy(loan); other_loan["loan_srno"] = 2
    call, _ = transport(holdings=[response([general, loan, other_loan])])
    item = meritz.collect_snapshot(call)["resources"]["holdings"]
    assert item["status"] == "COMPLETE" and item["row_count"] == 3


@pytest.mark.parametrize("field,value", [("loan_date", []), ("loan_date", "20260231"),
                                          ("loan_dtl_type_code", {}), ("loan_srno", True),
                                          ("loan_srno", "private-value")])
def test_ambiguous_loan_rows_fail_without_echoing_values(field, value):
    loan = holding(kind="3")
    loan.update(loan_date="20261105", loan_dtl_type_code="0251", loan_srno=1)
    loan[field] = value
    verdict = meritz.validate_response("holdings", response([loan]))
    assert not verdict["valid"] and verdict["reason_codes"] == ["DATA_SCHEMA"]


def test_duplicate_currency_and_unsupported_currency_paging_block_completeness():
    row = currency()
    call, _ = transport(currencies=[response([row, deepcopy(row)])])
    assert meritz.collect_snapshot(call)["resources"]["currencies"]["reason_codes"] == ["DUPLICATE_ROW"]
    call, _ = transport(currencies=[response([row], code="5762", more="1", key="private-key")])
    assert meritz.collect_snapshot(call)["resources"]["currencies"]["reason_codes"] == ["UNSUPPORTED_CONTINUATION"]


@pytest.mark.parametrize("field,value", [
    ("rmnd_dqty", None), ("rmnd_dqty", ""), ("rmnd_dqty", "NaN"),
    ("avrg_unpr", float("inf")), ("frcr_vltn_amt", True),
    ("exrt", "1,400"), ("crcd", "usd"), ("iscd", ""),
    ("rmnd_clcd", "unknown"), ("ovrs_exch_vndr_idno", "NASDAQ"),
    ("ovrs_stck_symb_iscd", "AAPL\nprivate"),
])
def test_missing_invalid_or_nonfinite_values_never_become_zero(field, value):
    row = holding(); row[field] = value
    before = deepcopy(row)
    verdict = meritz.validate_response("holdings", response([row]))
    assert not verdict["valid"] and verdict["reason_codes"] == ["DATA_SCHEMA"]
    assert row == before


def test_known_empty_response_and_present_rows_with_5820_remain_distinct():
    call, _ = transport(holdings=[response([], code="5820")], currencies=[response([], code="5820")])
    result = meritz.collect_snapshot(call)
    assert result["status"] == "COMPLETE"
    assert result["summary"]["resources"]["holdings"]["row_count"] == 0
    verdict = meritz.validate_response("holdings", response([holding()], code="5820"))
    assert verdict["valid"] and verdict["row_count"] == 1
    assert not meritz.validate_response("holdings", response(None, code="5820"))["valid"]


@pytest.mark.parametrize("mutation,reason", [
    (lambda x: x.update(http_status=500), "HTTP_STATUS"),
    (lambda x: x["data"].update(rsp_cd="0000"), "BROKER_REJECTED"),
    (lambda x: x["data"].update(rsp_cd="EGW00121"), "BROKER_REJECTED"),
    (lambda x: x.update(read_at="2026-11-06"), "RESPONSE_CONTRACT"),
    (lambda x: x.update(read_at="2026-11-06T16:00:00+09:00"), "RESPONSE_CONTRACT"),
    (lambda x: x.update(headers=None), "RESPONSE_CONTRACT"),
])
def test_transport_envelope_and_broker_codes_are_fail_closed(mutation, reason):
    raw = response([holding()]); mutation(raw)
    assert meritz.validate_response("holdings", raw)["reason_codes"] == [reason]


def test_failures_never_echo_exception_or_broker_messages_and_do_not_retry():
    call, calls = transport(holdings=[RuntimeError("secret-key-and-account"), response([holding()])])
    result = meritz.collect_snapshot(call)
    assert len(calls) == 3
    assert result["resources"]["holdings"]["status"] == "FAILED"
    assert "secret-key-and-account" not in json.dumps(result)
    assert "private-broker-message" not in json.dumps(result["summary"])


def test_read_time_regression_keeps_earlier_page_but_never_completes():
    call, _ = transport(holdings=[response([holding()], code="5762", more="1", key="next"),
                                   response([holding("MSFT.OQ")], at="2026-11-06T06:59:59Z")])
    item = meritz.collect_snapshot(call)["resources"]["holdings"]
    assert item["reason_codes"] == ["READ_TIME_REGRESSION"] and item["row_count"] == 1


@pytest.mark.parametrize("kwargs", [{"max_pages": 0}, {"max_pages": True}, {"max_pages": 21},
                                   {"max_rows": 0}, {"max_rows": 5001}, {"max_rows": "3"}])
def test_invalid_budget_is_rejected_before_any_transport_call(kwargs):
    call, calls = transport()
    with pytest.raises(ValueError, match="MERITZ_LIMITS_INVALID"):
        meritz.collect_snapshot(call, **kwargs)
    assert calls == []


@pytest.mark.parametrize("reason", ["private-account-value", {"account": "private"}])
def test_public_projection_rejects_unknown_fields_in_status_slots(reason):
    call, _ = transport()
    result = meritz.collect_snapshot(call)
    result["resources"]["holdings"]["reason_codes"] = [reason]
    with pytest.raises(ValueError, match="MERITZ_SNAPSHOT_CONTRACT"):
        meritz.summarize_snapshot(result)


def test_only_three_read_paths_and_no_arbitrary_resource_entry_point():
    assert meritz.ALLOWED_GET_PATHS == {
        "/accounts/v1/me/valuation", "/accounts/v1/me/overseas/holdings",
        "/accounts/v1/me/overseas/currencies",
    }
    with pytest.raises(ValueError, match="MERITZ_RESOURCE_UNSUPPORTED"):
        meritz.validate_response("orders", response([]))
