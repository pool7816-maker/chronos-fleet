from copy import deepcopy
from importlib import reload
import json

import pytest

import broker_meritz_history as history
from broker_meritz_fx_history import CONTRACT, PATH, collect_fx_history


def exchange(**changes):
    return {
        "tr_date": "20261105", "mnec_clcd": "1", "aply_exrt": "1375.3400",
        "aplt_date": "20261104", "aplt_hour": "210102", "aplt_srno": 99912345678,
        "frcr_tr_amt": "200.000", "tr_amt": 275068, "crcd": "USD", "rspn_cntt": "정상",
        **changes,
    }


def response(rows, *, code="5766", more="0", key=None, read_at="2026-11-06T01:00:00Z"):
    body = {"data": rows, "rsp_cd": code, "tr_cont": more, "rsp_msg": "PRIVATE_MESSAGE_SENTINEL"}
    if key is not None:
        body["tr_cont_key"] = key
    return {"http_status": 200, "headers": {}, "read_at": read_at, "data": body}


class Caller:
    def __init__(self, *pages):
        self.pages = iter(pages)
        self.calls = []

    def __call__(self, path, params):
        self.calls.append((path, deepcopy(params)))
        page = next(self.pages)
        if isinstance(page, Exception):
            raise page
        return page


def collect(call, **kwargs):
    return collect_fx_history(call, **{"from_date": "2026-11-05", "to_date": "2026-11-06", **kwargs})


def test_fixed_path_both_reported_legs_and_application_identity_remain_private():
    buy = exchange()
    sell = exchange(mnec_clcd="2", aplt_srno=99912345679)
    # A cancellation can repeat the original application reference. Preserve it.
    cancel = exchange(mnec_clcd="3", frcr_tr_amt="-200.000", tr_amt=-275068)
    unknown = exchange(aplt_srno=0, rspn_cntt="PRIVATE_UNCONFIRMED_STATUS")
    source = response([buy, sell, cancel, unknown])
    caller = Caller(source)
    result = collect(caller)
    assert result["contract"] == CONTRACT
    assert caller.calls == [(PATH, {"iqry_sta_date": "20261105", "iqry_fin_date": "20261106"})]
    assert result["raw_pages"] == [source] and result["rows"] == [buy, sell, cancel, unknown]
    items = result["observations"]
    assert items[0]["application_reference"] == {
        "date": "2026-11-04", "hour": "210102", "serial": buy["aplt_srno"], "serial_reported": True}
    assert items[0]["observed_applied_rate"] == "1375.3400"
    assert items[0]["reported_legs"] == [
        {"currency": "KRW", "amount": "275068", "flow": "OUT"},
        {"currency": "USD", "amount": "200.000", "flow": "IN"},
    ]
    assert [leg["flow"] for leg in items[1]["reported_legs"]] == ["IN", "OUT"]
    assert items[2]["processing_state"] == "CANCELLATION_REVIEW"
    assert items[2]["reported_legs"] == [
        {"currency": "KRW", "amount": "-275068", "flow": None},
        {"currency": "USD", "amount": "-200.000", "flow": None},
    ]
    assert items[2]["original_exchange_link_verified"] is False
    assert items[3]["processing_state"] == "PROCESSING_UNCONFIRMED"
    assert items[3]["application_reference"]["serial_reported"] is False
    safe = result["summary"]
    assert (safe["status"], safe["row_count"], safe["page_count"], safe["reason_codes"]) == ("COMPLETE", 4, 1, [])
    assert safe["reported_exchange_rows"] == 2 and safe["cancellation_rows"] == 1
    assert safe["processing_unconfirmed_rows"] == 1 and safe["page_traversal_complete"] is True
    for flag in ("complete", "financial_import_allowed", "historical_coverage_certified",
                 "settled_cash_certified", "settlement_completion_certified", "stock_trade_fx_certified",
                 "execution_authority", "db_writes"):
        assert safe[flag] is False
    summary_text = json.dumps(safe)
    assert all(value not in summary_text for value in ("PRIVATE", "99912345678", "275068", "1375.3400"))


def test_reported_yen_amount_survives_without_unit_conversion_or_rate_inference():
    item = collect(Caller(response([exchange(crcd="JPY", frcr_tr_amt="5000.000",
        aply_exrt="930.1200", tr_amt=46506)])))["observations"][0]
    assert item["observed_applied_rate"] == "930.1200" and item["rate_quote_unit"] is None
    assert item["reported_legs"][0]["amount"] == "46506"
    assert item["reported_legs"][1]["amount"] == "5000.000"


def test_missing_completion_evidence_preserves_the_row_without_known_flows():
    row = exchange()
    del row["rspn_cntt"]
    result = collect(Caller(response([row])))
    assert result["rows"] == [row] and result["summary"]["processing_unconfirmed_rows"] == 1
    item = result["observations"][0]
    assert item["rate_evidence"] == "UNCONFIRMED"
    assert all(leg["flow"] is None for leg in item["reported_legs"])
    assert item["settlement_date"] is None


def test_continuation_key_is_forwarded_exactly_and_only_after_matching_signals():
    first = response([exchange()], code="5762", more="1", key="opaque FX key    ")
    caller = Caller(first, response([exchange(aplt_srno=99912345679)]))
    result = collect(caller)
    assert result["summary"]["status"] == "COMPLETE" and result["row_count"] == 2
    assert caller.calls[1] == (PATH, {**caller.calls[0][1], "tr_cont": "1", "tr_cont_key": "opaque FX key    "})


@pytest.mark.parametrize("code", ["5766", "5820"])
def test_explicit_zero_rows_are_complete_only_for_requested_traversal(code):
    caller = Caller(response([], code=code))
    result = collect(caller)
    assert result["summary"]["status"] == "COMPLETE" and result["summary"]["row_count"] == 0
    assert result["summary"]["historical_coverage_certified"] is False and len(caller.calls) == 1


@pytest.mark.parametrize("key", [None, "   ", "key\n", "x" * 21])
def test_invalid_continuation_keeps_the_observation_without_following_it(key):
    caller = Caller(response([exchange()], code="5762", more="1", key=key))
    result = collect(caller)
    assert result["summary"]["status"] == "PARTIAL" and result["summary"]["row_count"] == 1
    assert result["summary"]["reason_codes"] == ["CONTINUATION_KEY_INVALID"] and len(caller.calls) == 1


@pytest.mark.parametrize("code,more,rows", [("5766", "1", [exchange()]),
    ("5762", "0", [exchange()]), ("5762", "1", []), ("5820", "0", [exchange()])])
def test_conflicting_response_signals_never_advance_the_cursor(code, more, rows):
    caller = Caller(response(rows, code=code, more=more, key="cursor"))
    result = collect(caller)
    assert result["summary"]["status"] != "COMPLETE" and len(caller.calls) == 1
    assert result["summary"]["reason_codes"] == ["CONTINUATION_CODE_CONFLICT"]


def test_page_limit_and_repetition_keep_raw_evidence_and_stop():
    first = response([exchange()], code="5762", more="1", key="same-key")
    caller = Caller(first)
    assert collect(caller, max_pages=1)["summary"]["reason_codes"] == ["PAGE_LIMIT"]
    caller = Caller(first, response([exchange(aplt_srno=2)], code="5762", more="1", key="same-key"))
    assert collect(caller)["summary"]["reason_codes"] == ["CONTINUATION_LOOP"]
    caller = Caller(first, response([exchange()], code="5762", more="1", key="new-key"))
    result = collect(caller)
    assert result["summary"]["reason_codes"] == ["REPEATED_PAGE"]
    assert result["summary"]["row_count"] == 1 and len(result["raw_pages"]) == 2


@pytest.mark.parametrize("row,reason", [(exchange(tr_date="20261104"), "OUTSIDE_REQUESTED_SCOPE"),
    (exchange(aplt_hour="250000"), "DATA_SCHEMA"), (exchange(aplt_srno=True), "DATA_SCHEMA"),
    (exchange(aply_exrt="NaN"), "DATA_SCHEMA"), (exchange(mnec_clcd="4"), "DATA_SCHEMA")])
def test_invalid_page_is_retained_but_its_rows_are_not_accepted(row, reason):
    source = response([exchange(), row])
    result = collect(Caller(source))
    assert result["summary"]["status"] == "FAILED" and result["summary"]["reason_codes"] == [reason]
    assert result["raw_pages"] == [source] and result["rows"] == []


def test_transport_error_never_echoes_provider_details():
    result = collect(Caller(RuntimeError("PRIVATE_TRANSPORT_SENTINEL")))
    assert result["summary"]["reason_codes"] == ["TRANSPORT_FAILED"]
    assert "PRIVATE" not in json.dumps(result["summary"])


@pytest.mark.parametrize("kwargs", [{"from_date": "2026-02-30"}, {"to_date": "2026-11-04"},
    {"from_date": "00000000"}, {"max_pages": True}, {"max_pages": 21}])
def test_invalid_request_does_not_call_the_reader(kwargs):
    caller = Caller()
    with pytest.raises(history.MeritzHistoryError, match="MERITZ_FX_HISTORY_(RANGE|LIMITS)"):
        collect(caller, **kwargs)
    assert caller.calls == []


def test_history_module_reload_preserves_fx_rejection_diagnostics():
    reload(history)
    caller = Caller(response([exchange()], code="5762", more="1"))
    result = collect(caller)
    assert result["status"] == "PARTIAL"
    assert result["reason_codes"] == ["CONTINUATION_KEY_INVALID"]
