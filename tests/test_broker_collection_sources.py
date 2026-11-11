"""Bounded broker collection coverage through synthetic GET callbacks."""
from copy import deepcopy
import json

import pytest

from broker_collection_plan import HISTORY_DATE_BASIS
from broker_collection_sources import (
    PARTITION_CONTRACT, BrokerCollectionSourcesError, fetch_partitioned, fetch_window, verify_partition,
)


START, END = "2026-10-08", "2026-11-07"
ACCOUNT = "4007"
ROW = {
    "transactionType": "DIVIDEND", "marketCountry": "US", "currency": "USD",
    "symbol": "QQQ", "assetClass": "STOCK", "isinCode": None, "quantity": None, "filledPrice": None,
    "amount": "12.000", "netAmount": "10.200000", "commission": "0", "tax": "1.800",
    "exchangeRate": None, "settlementDate": END, "settled": True,
    "transactionTime": "2026-11-07T02:30:00+09:00", "isCancellation": False,
}


def _window(resource):
    basis = HISTORY_DATE_BASIS.get(resource)
    return {
        "scope": {"resource": resource, "account_scope_sha256": "a" * 64, "source_sha256": "b" * 64},
        "mode": "CATCH_UP" if basis else "SNAPSHOT",
        "date_basis": basis, "from_day": START if basis else None, "to_day": END if basis else None,
        "previous_checkpoint_sha256": "c" * 64 if basis else None,
    }


def _response(data, *, status=200, read_at="2026-11-08T00:00:00Z"):
    return {"data": data, "headers": {}, "http_status": status, "read_at": read_at}


def _meritz(rows=(), *, code="5766", more="0", **body):
    return _response({"data": list(rows), "rsp_cd": code, "tr_cont": more, **body})


def _toss(rows=(), *, more=False, cursor=None, **response_args):
    return _response({"result": {"transactions": list(rows), "hasNext": more, "nextCursor": cursor}},
                     **response_args)


class _Feed:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def __call__(self, path, params, *, headers=None):
        self.calls.append((path, deepcopy(params), deepcopy(headers)))
        item = next(self.responses)
        if isinstance(item, Exception):
            raise item
        return item


def test_partition_retries_only_disjoint_dates_after_page_limit():
    window = {**_window("toss.transactions"), "from_day": "2026-11-04"}
    feed = _Feed(_toss(more=True, cursor="next"), _toss(), _toss([ROW]))
    reply = fetch_partitioned(window, lambda part: fetch_window(part, call=feed, account_seq=ACCOUNT, max_pages=1))
    assert reply["status"] == "COMPLETE" and reply["window"] == window
    result = reply["result"]
    assert result["contract"] == PARTITION_CONTRACT and result["summary"]["row_count"] == 1
    assert [(part["from_day"], part["to_day"]) for part in result["segments"]] == [
        ("2026-11-04", "2026-11-05"), ("2026-11-06", "2026-11-07"),
    ]
    assert [item["status"] for item in result["attempts"]] == ["PARTIAL", "COMPLETE", "COMPLETE"]
    verify_partition(reply)
    result["segments"][0]["to_day"] = "2026-11-04"
    with pytest.raises(BrokerCollectionSourcesError, match="PARTITION_COVERAGE"):
        verify_partition(reply)


def test_partition_preserves_incomplete_day_and_does_not_retry_auth_or_schema_errors():
    window = {**_window("toss.transactions"), "from_day": "2026-11-06"}
    full_page = _toss(more=True, cursor="next")
    feed = _Feed(full_page, _toss(), full_page)
    reply = fetch_partitioned(window, lambda part: fetch_window(part, call=feed, account_seq=ACCOUNT, max_pages=1))
    assert reply["status"] == "PARTIAL" and reply["reason_codes"] == ["TOSS_PAGE_LIMIT"]
    assert len(reply["result"]["segments"]) == 1 and len(feed.calls) == 3
    verify_partition(reply)

    feed = _Feed(_toss(more=True, cursor=None))
    reply = fetch_partitioned(window, lambda part: fetch_window(part, call=feed, account_seq=ACCOUNT, max_pages=1))
    assert reply["status"] == "FAILED" and len(feed.calls) == 1


@pytest.mark.parametrize("name,path,query", [
    ("transactions", "/accounts/v1/me/transactions", {"from": "20261008", "to": "20261107", "sort": "ASC"}),
    ("overseas_orders", "/trading/v1/overseas/orders/history", {
        "oder_sta_date": "20261008", "oder_fin_date": "20261107", "cntg_cls_code": "0", "seln_byov_clcd": "0",
    }),
    ("fx", "/forex/v1/exchanges/history", {"iqry_sta_date": "20261008", "iqry_fin_date": "20261107"}),
    ("holdings", "/accounts/v1/me/overseas/holdings", {}),
    ("cash", "/accounts/v1/me/overseas/currencies", {}),
])
def test_meritz_resource_requests_are_exact_and_empty_terminal_is_complete(name, path, query):
    feed = _Feed(_meritz())
    window = _window(f"meritz.{name}")
    result = fetch_window(window, call=feed)
    assert result["window"] == window and result["window"] is not window
    assert result["status"] == "COMPLETE" and result["reason_codes"] == []
    assert feed.calls == [(path, query, None)]
    assert len(result["result"]["raw_pages"]) == 1


def test_enabled_settlement_details_use_bounded_get_and_never_add_order_quantity_twice():
    from tests.test_broker_meritz_history import order
    row = order(cntg_no=0)
    feed = _Feed(_meritz([row]), _meritz([order(cntg_no=99)]))
    result = fetch_window(_window("meritz.overseas_orders"), call=feed, include_settlement_details=True)
    assert result["status"] == "COMPLETE" and result["result"]["row_count"] == 1
    details = result["result"]["settlement_details"]
    assert details["status"] == "COMPLETE" and details["row_count"] == 1
    assert feed.calls[-1] == ("/trading/v1/overseas/orders/detail", {"oder_sta_date":"20261105","oder_no":7}, None)
    assert len(feed.calls) == 2


def test_unenabled_collection_does_not_fetch_details_and_failure_is_not_a_zero_fill():
    from tests.test_broker_meritz_history import order
    feed = _Feed(_meritz([order(cntg_no=0)]))
    result = fetch_window(_window("meritz.overseas_orders"), call=feed)
    assert "settlement_details" not in result["result"] and len(feed.calls) == 1
    feed = _Feed(_meritz([order(cntg_no=0)]), _response({}, status=500))
    result = fetch_window(_window("meritz.overseas_orders"), call=feed, include_settlement_details=True)
    assert result["status"] == "COMPLETE"
    assert result["result"]["settlement_details"]["status"] == "FAILED"
    assert result["result"]["settlement_details"]["reason_codes"] == ["HTTP_STATUS"]


def test_meritz_history_preserves_blank_nontrade_fields_and_private_schema_failures():
    row = {
        "tr_date": "20261107", "tran_srno": 17, "rcpy_srno": 0, "smcd": "FAKE1",
        "smcd_name": "RP", "tr_type_code": "F1", "io_cls_code": "1", "iscd": "",
        "cncl_yn": "N", "if_tr_qty": "", "if_fee_excl_amt": "0",
        "byng_unpr": "", "tr_amt": "114.25", "frcr_tr_amt": "0", "prnc_bal": "0",
        "tfam_nwrm": "0", "frcr_tfam_nwrm": "0",
    }
    first = _meritz([row], code="5762", more="1", tr_cont_key="opaque     ")
    failed = _response({"rsp_cd": "ERR", "rsp_msg": "PRIVATE_ERROR"}, status=500)
    feed = _Feed(first, failed)
    result = fetch_window(_window("meritz.transactions"), call=feed)
    assert result["status"] == "PARTIAL"
    assert result["reason_codes"] == ["HTTP_STATUS"]
    assert result["result"]["rows"] == [row]
    assert result["result"]["raw_pages"] == [first, failed]
    assert feed.calls[1][1]["tr_cont_key"] == "opaque     "


def test_meritz_no_data_with_snapshot_rows_does_not_certify_completion():
    row = {"crcd": "USD", "frcr_amt": "10", "estm_frcr_amt": "15", "vltn_exrt": "1390.0000"}
    response = _meritz([row], code="5820")
    result = fetch_window(_window("meritz.cash"), call=_Feed(response))
    assert result["status"] == "FAILED" and result["reason_codes"] == ["CONTINUATION_CODE_CONFLICT"]
    assert result["result"]["raw_pages"] == [response]
    assert result["result"]["snapshot_kind"] == "FOREIGN_CURRENCY_BALANCES"
    assert result["result"]["settled_cash_certified"] is False


def test_toss_all_types_preserve_unknown_types_cancelled_rows_and_exact_duplicate_observations():
    rows = [{**ROW, "transactionType": kind} for kind in (
        "DEPOSIT", "WITHDRAWAL", "DIVIDEND", "INTEREST", "SECURITIES_TRANSFER_IN", "FUTURE_RP_CODE",
    )]
    cancelled = {**ROW, "isCancellation": True}
    first = _toss(rows, more=True, cursor="opaque + ")
    first["headers"] = {"authorization": "PRIVATE_AUTH_VALUE"}
    feed = _Feed(first, _toss([ROW, cancelled]))
    result = fetch_window(_window("toss.transactions"), call=feed, account_seq=ACCOUNT)
    assert result["status"] == "COMPLETE" and result["reason_codes"] == []
    assert result["result"]["rows"] == rows + [ROW, cancelled]
    assert result["result"]["summary"]["future_expected_settlements_outside_scope"] is True
    first_params = {"from": START, "to": END, "limit": 100}
    headers = {"X-Tossinvest-Account": ACCOUNT}
    assert feed.calls == [
        ("/api/v1/transactions", first_params, headers),
        ("/api/v1/transactions", {**first_params, "cursor": "opaque + "}, headers),
    ]
    assert "PRIVATE_AUTH_VALUE" not in json.dumps(result)


@pytest.mark.parametrize("last,code", [
    (_toss([ROW], more=True, cursor="same"), "TOSS_PAGINATION_INVALID"),
    (_toss([ROW], cursor="unexpected"), "TOSS_PAGINATION_INVALID"),
    (_toss([{**ROW, "settlementDate": "2026-11-08"}]), "TOSS_OUTSIDE_REQUESTED_SCOPE"),
    (_toss([ROW] * 101), "TOSS_INVALID_RESPONSE"),
    (_toss([ROW], read_at="2026-11-07T23:59:59Z"), "TOSS_READ_TIME_REGRESSION"),
])
def test_toss_rejected_page_is_retained_as_raw_and_preceding_rows_remain_partial(last, code):
    feed = _Feed(_toss([ROW], more=True, cursor="same"), last)
    result = fetch_window(_window("toss.transactions"), call=feed, account_seq=ACCOUNT)
    assert result["status"] == "PARTIAL" and result["reason_codes"] == [code]
    assert result["result"]["rows"] == [ROW]
    assert len(result["result"]["raw_responses"]) == 2


def test_toss_explicit_page_budget_leaves_checkpoint_result_partial():
    feed = _Feed(_toss([ROW], more=True, cursor="next"))
    result = fetch_window(_window("toss.transactions"), call=feed, account_seq=ACCOUNT, max_pages=1)
    assert result["status"] == "PARTIAL" and result["reason_codes"] == ["TOSS_PAGE_LIMIT"]
    assert len(feed.calls) == 1


def test_toss_fx_uses_only_fx_types_and_keeps_currency_rows_distinct():
    krw = {**ROW, "transactionType": "EXCHANGE_OUT", "marketCountry": "KR", "currency": "KRW",
           "symbol": None, "assetClass": None, "amount": "190000", "netAmount": "190000", "tax": "0"}
    usd = {**krw, "transactionType": "EXCHANGE_IN", "marketCountry": "US", "currency": "USD",
           "amount": "140.0000", "netAmount": "140.0000", "exchangeRate": "1357.1400"}
    feed = _Feed(_toss([krw, usd]))
    result = fetch_window(_window("toss.fx"), call=feed, account_seq=ACCOUNT)
    assert result["status"] == "COMPLETE"
    assert feed.calls == [("/api/v1/transactions", {"from": START, "to": END,
        "limit": 100, "transactionTypes": "EXCHANGE_IN,EXCHANGE_OUT"}, {"X-Tossinvest-Account": ACCOUNT})]
    assert [row["amount"] for row in result["result"]["rows"]] == ["190000", "140.0000"]


def test_toss_holdings_standalone_and_buying_power_not_settled_cash():
    empty = {"items": [], "totalPurchaseAmount": {}, "marketValue": {}, "profitLoss": {}, "dailyProfitLoss": {}}
    headers = {"X-Tossinvest-Account": ACCOUNT}
    feed = _Feed(_response({"result": empty}))
    result = fetch_window(_window("toss.holdings"), call=feed, account_seq=ACCOUNT)
    assert result["status"] == "COMPLETE"
    assert feed.calls == [("/api/v1/holdings", {}, headers)]
    feed = _Feed(_response({"result": {"currency": "KRW", "cashBuyingPower": "100000"}}),
                 _response({"result": {"currency": "USD", "cashBuyingPower": "73.2000"}}))
    result = fetch_window(_window("toss.cash"), call=feed, account_seq=ACCOUNT)
    assert result["status"] == "COMPLETE"
    assert feed.calls == [
        ("/api/v1/buying-power", {"currency": "KRW"}, headers),
        ("/api/v1/buying-power", {"currency": "USD"}, headers),
    ]
    assert result["result"]["summary"]["snapshot_kind"] == "CASH_BUYING_POWER"
    assert result["result"]["summary"]["settled_cash_certified"] is False
    assert result["result"]["rows"][1]["cashBuyingPower"] == "73.2000"


def test_toss_incomplete_buying_power_preserves_first_currency():
    feed = _Feed(_response({"result": {"currency": "KRW", "cashBuyingPower": "100000"}}),
                 _response({"result": {"currency": "KRW", "cashBuyingPower": "20.000"}}))
    result = fetch_window(_window("toss.cash"), call=feed, account_seq=ACCOUNT)
    assert result["status"] == "PARTIAL"
    assert result["result"]["rows"] == [{"currency": "KRW", "cashBuyingPower": "100000"}]
    assert len(result["result"]["raw_responses"]) == 2


@pytest.mark.parametrize("changes", [
    {"to_day": "2026-11-08"}, {"to_day": "2026-10-07"}, {"mode": "SNAPSHOT"},
    {"date_basis": "ORDER_DATE"}, {"previous_checkpoint_sha256": None},
    {"path": "/unapproved"}, {"scope": {"resource": "toss.forbidden",
                                         "account_scope_sha256": "a" * 64, "source_sha256": "b" * 64}},
])
def test_invalid_windows_fail_before_provider_reads(changes):
    feed = _Feed()
    with pytest.raises(BrokerCollectionSourcesError, match="^INVALID_WINDOW$"):
        fetch_window({**_window("toss.transactions"), **changes}, call=feed, account_seq=ACCOUNT)
    assert not feed.calls


@pytest.mark.parametrize("account", [None, True, -1, "PRIVATE_ACCOUNT", 2**63])
def test_toss_account_must_be_explicit_valid_and_never_resolved_by_adapter(account):
    feed = _Feed()
    with pytest.raises(BrokerCollectionSourcesError, match="^INVALID_ACCOUNT_SCOPE$"):
        fetch_window(_window("toss.holdings"), call=feed, account_seq=account)
    assert not feed.calls


@pytest.mark.parametrize("limit", [0, 21, True])
def test_page_limit_is_checked_before_reads(limit):
    feed = _Feed()
    with pytest.raises(BrokerCollectionSourcesError, match="^INVALID_LIMIT$"):
        fetch_window(_window("meritz.transactions"), call=feed, max_pages=limit)
    assert not feed.calls
