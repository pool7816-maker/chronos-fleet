"""Synthetic fixtures only: no token, account, network or DB access."""
from copy import deepcopy
from datetime import date
import json

import pytest

from broker_toss_readonly import (
    GET_PATHS, TossReadonlyError, collect_snapshot, discover_accounts,
)


ACCOUNT = {"accountSeq": 7, "accountNo": "PRIVATE-ACCOUNT-777", "accountType": "BROKERAGE"}
HOLDING = {
    "symbol": "PRIVATE-SYMBOL", "name": "Synthetic", "marketCountry": "US",
    "currency": "USD", "quantity": "0.25", "lastPrice": "42.25",
    "averagePurchasePrice": "40", "marketValue": {}, "profitLoss": {},
    "dailyProfitLoss": {}, "cost": {},
}
TRANSACTION = {
    "transactionType": "BUY", "marketCountry": "US", "currency": "USD",
    "symbol": "PRIVATE-SYMBOL", "assetClass": "STOCK", "isinCode": None,
    "quantity": "0.25", "filledPrice": None, "amount": "10", "commission": "0",
    "tax": "0", "netAmount": "10", "exchangeRate": None,
    "settlementDate": "2026-11-09", "settled": False, "transactionTime": None,
    "isCancellation": False,
}
ORDER = {
    "orderId": "PRIVATE-ORDER-ID", "symbol": "PRIVATE-SYMBOL", "side": "BUY",
    "orderType": "MARKET", "timeInForce": "DAY", "status": "PARTIAL_FILLED",
    "quantity": "1", "currency": "USD", "orderedAt": "2026-11-05T23:10:00+09:00",
    "execution": {"filledQuantity": "0.25", "averageFilledPrice": "40",
                  "filledAmount": "10", "commission": "0", "tax": "0",
                  "filledAt": "2026-11-05T23:10:01+09:00", "settlementDate": None},
}


def page(key, rows=(), *, cursor=None, more=False):
    return {key: deepcopy(list(rows)), "nextCursor": cursor, "hasNext": more}


def envelope(data, *, status=200):
    return {"data": {"result": deepcopy(data)}, "headers": {
        "x-request-id": "synthetic-request", "authorization": "PRIVATE-TOKEN",
        "set-cookie": "PRIVATE-COOKIE"}, "http_status": status,
        "read_at": "2026-11-06T01:00:00Z"}


class Fake:
    def __init__(self):
        self.calls = []
        self.overrides = {}

    def __call__(self, path, params, *, headers=None):
        self.calls.append((path, deepcopy(params), deepcopy(headers)))
        key = (path, params.get("status"), params.get("cursor"))
        if key in self.overrides:
            response = self.overrides[key]
            if isinstance(response, Exception):
                raise response
            return deepcopy(response)
        if path == "/api/v1/accounts":
            return envelope([{"accountSeq": 3, "accountNo": "OTHER-PRIVATE-ACCOUNT",
                              "accountType": "BROKERAGE"}, ACCOUNT])
        if path == "/api/v1/holdings":
            return envelope({"items": [HOLDING], "totalPurchaseAmount": {},
                             "marketValue": {}, "profitLoss": {}, "dailyProfitLoss": {}})
        if path == "/api/v1/buying-power":
            return envelope({"currency": params["currency"], "cashBuyingPower": "12.34"})
        if path == "/api/v1/transactions":
            return envelope(page("transactions", [TRANSACTION]))
        if path == "/api/v1/orders":
            return envelope(page("orders", [ORDER] if params["status"] == "OPEN" else []))
        raise AssertionError("Unexpected endpoint")


def snapshot(fake, **kwargs):
    args = {"account_seq": 7, "from_date": "2026-10-01", "to_date": "2026-11-20",
            "today": date(2026, 11, 6)}
    args.update(kwargs)
    return collect_snapshot(fake, **args)


def test_account_discovery_is_private_and_does_not_select_first():
    fake = Fake()
    result = discover_accounts(fake)
    assert len(result["accounts"]) == 2
    assert result["summary"]["account_count"] == 2
    assert len(fake.calls) == 1
    assert fake.calls[0] == ("/api/v1/accounts", {}, None)
    assert "accountNo" not in json.dumps(result["summary"])


def test_minimal_snapshot_selects_exact_account_and_only_get_routes():
    fake = Fake()
    result = snapshot(fake)
    summary = result["summary"]
    assert result["private_scope"] == {"account_seq": "7"}
    assert summary["holdings_count"] == 1
    assert summary["buying_power_currencies_read"] == ["KRW", "USD"]
    assert summary["transaction_count"] == 1
    assert summary["order_counts"] == {"OPEN": 1, "CLOSED": 0}
    assert summary["request_count"] == 7
    assert summary["pagination_complete"] is True
    assert summary["requested_scope_complete"] is True
    assert summary["complete"] is False
    assert summary["financial_import_allowed"] is False
    assert summary["issues"] == []
    for path, params, headers in fake.calls:
        assert path in GET_PATHS
        if path != "/api/v1/accounts":
            assert headers == {"X-Tossinvest-Account": "7"}
        if path in ("/api/v1/orders", "/api/v1/transactions"):
            assert params["from"] == "2026-10-01"
            assert params["to"] == "2026-11-20"


def test_safe_summary_never_contains_account_holdings_or_tokens(capsys):
    result = snapshot(Fake())
    summary = json.dumps(result["summary"])
    for forbidden in (ACCOUNT["accountNo"], HOLDING["symbol"], ORDER["orderId"],
                      "PRIVATE-TOKEN", "PRIVATE-COOKIE", "cashBuyingPower", "accountSeq"):
        assert forbidden not in summary
    assert "PRIVATE-TOKEN" not in json.dumps(result["raw_responses"])
    assert "PRIVATE-COOKIE" not in json.dumps(result["raw_responses"])
    assert capsys.readouterr().out == ""
    # Native decimals and identity-free transactions survive as private evidence.
    native = result["raw_responses"][4]["data"]["result"]["transactions"][0]
    assert native["netAmount"] == "10"
    assert "transactionId" not in native and "orderId" not in native


def test_empty_page_with_continuation_is_not_treated_as_complete():
    fake = Fake()
    fake.overrides[("/api/v1/transactions", None, None)] = envelope(
        page("transactions", cursor="opaque-one", more=True))
    fake.overrides[("/api/v1/transactions", None, "opaque-one")] = envelope(
        page("transactions", [TRANSACTION]))
    result = snapshot(fake, max_pages=4)
    assert result["summary"]["history_pages"] == 4
    assert result["summary"]["pagination_complete"] is True
    assert result["summary"]["transaction_count"] == 1
    assert fake.calls[5][1]["cursor"] == "opaque-one"


def test_history_page_budget_is_shared_and_partial_evidence_retained():
    result = snapshot(Fake(), max_pages=1)
    assert result["summary"]["history_complete"] == {
        "transactions": True, "OPEN": False, "CLOSED": False}
    assert result["summary"]["issues"] == ["TOSS_PAGE_LIMIT"]
    assert result["summary"]["request_count"] == 5
    assert result["summary"]["requested_scope_complete"] is False


@pytest.mark.parametrize("cursor", [None, "repeat"])
def test_missing_or_repeated_cursor_fails_closed(cursor):
    fake = Fake()
    fake.overrides[("/api/v1/transactions", None, None)] = envelope(
        page("transactions", cursor=cursor, more=True))
    if cursor:
        fake.overrides[("/api/v1/transactions", None, cursor)] = envelope(
            page("transactions", cursor=cursor, more=True))
    summary = snapshot(fake)["summary"]
    assert summary["issues"] == ["TOSS_PAGINATION_INVALID"]
    assert summary["pagination_complete"] is False


def test_open_orders_cannot_invent_an_undocumented_next_page():
    fake = Fake()
    fake.overrides[("/api/v1/orders", "OPEN", None)] = envelope(
        page("orders", [ORDER], cursor="bad-open-cursor", more=True))
    assert snapshot(fake)["summary"]["issues"] == ["TOSS_PAGINATION_INVALID"]


def test_duplicate_order_across_pages_does_not_certify_completeness():
    fake = Fake()
    fake.overrides[("/api/v1/orders", "CLOSED", None)] = envelope(
        page("orders", [ORDER], cursor="next", more=True))
    fake.overrides[("/api/v1/orders", "CLOSED", "next")] = envelope(page("orders", [ORDER]))
    summary = snapshot(fake)["summary"]
    assert summary["issues"] == ["TOSS_DUPLICATE_ORDER"]
    assert summary["history_complete"]["CLOSED"] is False


def test_today_upper_bound_keeps_future_unsettled_coverage_unverified():
    fake = Fake()
    row = deepcopy(TRANSACTION)
    row["settlementDate"] = "2026-11-06"
    fake.overrides[("/api/v1/transactions", None, None)] = envelope(page("transactions", [row]))
    summary = snapshot(fake, to_date="2026-11-06")["summary"]
    assert summary["pagination_complete"] is True
    assert summary["requested_scope_complete"] is False
    assert summary["future_settlements_may_be_excluded"] is True
    assert "FUTURE_UNSETTLED_OUTSIDE_DATE_WINDOW" in summary["limitations"]


def test_transaction_outside_settlement_window_fails_without_discarding_raw():
    result = snapshot(Fake(), to_date="2026-11-06")
    assert result["summary"]["issues"] == ["TOSS_OUTSIDE_REQUESTED_SCOPE"]
    assert result["raw_responses"][-1]["data"]["result"]["transactions"]


def test_order_scope_uses_kst_conversion_not_date_prefix():
    fake = Fake()
    row = deepcopy(ORDER)
    row["orderedAt"] = "2026-09-30T16:00:00Z"  # Oct 1 in Korea.
    fake.overrides[("/api/v1/orders", "OPEN", None)] = envelope(page("orders", [row]))
    assert snapshot(fake)["summary"]["issues"] == []


def test_time_budget_checked_after_callback_and_before_next_request():
    now = [0.0]
    fake = Fake()

    def call(*args, **kwargs):
        response = fake(*args, **kwargs)
        now[0] += 2.0
        return response

    result = snapshot(call, max_seconds=3, clock=lambda: now[0])
    assert result["summary"]["issues"] == ["TOSS_TIME_LIMIT"]
    assert len(fake.calls) == 2
    assert len(result["raw_responses"]) == 2


def test_transport_exception_is_replaced_with_fixed_safe_code():
    fake = Fake()
    fake.overrides[("/api/v1/holdings", None, None)] = RuntimeError("PRIVATE-TOKEN ACCOUNT")
    result = snapshot(fake)
    assert result["summary"]["issues"] == ["TOSS_TRANSPORT_FAILED"]
    assert "PRIVATE-TOKEN" not in json.dumps(result["summary"])


def test_explicit_unavailable_account_stops_after_account_list():
    fake = Fake()
    assert snapshot(fake, account_seq=88)["summary"]["issues"] == ["TOSS_ACCOUNT_NOT_AVAILABLE"]
    assert len(fake.calls) == 1


@pytest.mark.parametrize("bad", [True, "NaN", "Infinity", "1e8", 0.25, "-1"])
def test_invalid_decimal_is_not_coerced_or_zero_filled(bad):
    fake = Fake()
    row = deepcopy(TRANSACTION)
    row["commission"] = bad
    fake.overrides[("/api/v1/transactions", None, None)] = envelope(page("transactions", [row]))
    assert snapshot(fake)["summary"]["issues"] == ["TOSS_INVALID_RESPONSE"]


def test_unknown_enum_and_cancelled_transaction_remain_evidence_only():
    fake = Fake()
    row = deepcopy(TRANSACTION)
    row.update(transactionType="FUTURE_NATIVE_CODE", isCancellation=True)
    fake.overrides[("/api/v1/transactions", None, None)] = envelope(page("transactions", [row]))
    result = snapshot(fake)
    assert result["summary"]["issues"] == []
    assert result["summary"]["financial_import_allowed"] is False
    assert result["raw_responses"][4]["data"]["result"]["transactions"][0] == row


@pytest.mark.parametrize("patch", [
    {"data": {}}, {"data": {"error": {"message": "PRIVATE"}, "result": []}},
    {"http_status": 429}, {"read_at": "2026-11-06T10:00:00+09:00"},
])
def test_invalid_envelope_or_metadata_does_not_certify_snapshot(patch):
    fake = Fake()
    response = envelope([])
    response.update(patch)
    fake.overrides[("/api/v1/accounts", None, None)] = response
    result = snapshot(fake)
    assert result["summary"]["requested_scope_complete"] is False
    assert result["summary"]["issues"]


@pytest.mark.parametrize("kwargs", [
    {"account_seq": True}, {"from_date": "20261101"},
    {"from_date": "2026-12-01"}, {"max_pages": True}, {"max_pages": 101},
    {"max_seconds": float("inf")}, {"page_size": 101},
])
def test_invalid_input_is_rejected_before_any_callback(kwargs):
    fake = Fake()
    with pytest.raises(TossReadonlyError):
        snapshot(fake, **kwargs)
    assert fake.calls == []


def test_row_budget_rejects_partial_evidence_without_deduplicating_transactions():
    fake = Fake()
    fake.overrides[("/api/v1/transactions", None, None)] = envelope(
        page("transactions", [TRANSACTION, TRANSACTION]))
    result = snapshot(fake, max_rows=1)
    assert result["summary"]["issues"] == ["TOSS_ROW_LIMIT"]
    assert len(result["raw_responses"][4]["data"]["result"]["transactions"]) == 2
