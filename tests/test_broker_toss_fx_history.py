"""Synthetic Toss responses for a scoped, read-only FX collector."""
from copy import deepcopy
import json

import pytest

from broker_toss_fx_history import collect_fx_history
from broker_toss_readonly import TossReadonlyError


_USD = {
    "transactionType": "EXCHANGE_IN",
    "marketCountry": "US",
    "currency": "USD",
    "symbol": None,
    "assetClass": None,
    "isinCode": None,
    "quantity": None,
    "filledPrice": None,
    "amount": "100.0123",
    "commission": "0.001",
    "tax": "0",
    "netAmount": "100.0113",
    "exchangeRate": "1476.1357",
    "settlementDate": "2026-11-06",
    "settled": True,
    "transactionTime": "2026-11-06T09:05:00+09:00",
    "isCancellation": False,
}
_KRW = {
    **_USD, "transactionType": "EXCHANGE_OUT", "marketCountry": "KR", "currency": "KRW",
    "amount": "147631", "commission": "0", "netAmount": "147631", "exchangeRate": None,
}


def _page(rows=(), *, more=False, cursor=None):
    return {
        "data": {"result": {
            "transactions": deepcopy(list(rows)), "hasNext": more, "nextCursor": cursor,
        }},
        "headers": {"authorization": "PRIVATE_AUTH_VALUE", "x-request-id": "private-request"},
        "http_status": 200,
        "read_at": "2026-11-06T00:06:00Z",
    }


class _Feed:
    def __init__(self, *pages):
        self.pages = iter(pages)
        self.calls = []

    def __call__(self, path, params, *, headers):
        self.calls.append((path, params, headers))
        page = next(self.pages)
        if isinstance(page, Exception):
            raise page
        return page


def _collect(feed, **overrides):
    return collect_fx_history(feed, **{
        "account_seq": "0007", "from_date": "2026-11-01", "to_date": "2026-11-06", **overrides,
    })


def test_traverses_empty_continuation_and_preserves_exact_currency_rows_without_pairing():
    feed = _Feed(_page(more=True, cursor="opaque key+ "),
                 _page([_KRW, _USD, _USD, {**_USD, "exchangeRate": None, "isCancellation": True}]))
    result = _collect(feed)

    path = "/api/v1/transactions"
    query = {"transactionTypes": "EXCHANGE_IN,EXCHANGE_OUT", "from": "2026-11-01",
             "to": "2026-11-06", "limit": 100}
    assert feed.calls == [
        (path, query, {"X-Tossinvest-Account": "7"}),
        (path, {**query, "cursor": "opaque key+ "}, {"X-Tossinvest-Account": "7"}),
    ]
    assert result["private_scope"]["account_seq"] == "7"
    assert [row["currency"] for row in result["rows"]] == ["KRW", "USD", "USD", "USD"]
    assert [row["row_index"] for row in result["rows"]] == [0, 1, 2, 3]
    assert all(row["response_index"] == 1 for row in result["rows"])
    assert result["rows"][1]["exchange_rate"] == "1476.1357"
    assert result["rows"][1]["net_amount"] == "100.0113"
    assert result["rows"][3]["exchange_rate"] is None
    assert result["rows"][3]["is_cancellation"] is True
    assert "PRIVATE_AUTH_VALUE" not in json.dumps(result)
    summary = result["summary"]
    assert summary["status"] == "COMPLETE" and summary["pagination_complete"]
    assert summary["row_count"] == 4 and summary["usd_reported_rate_count"] == 2
    assert summary["cancellation_row_count"] == 1 and not summary["financial_import_allowed"]
    assert "1476.1357" not in json.dumps(summary)


def test_empty_terminal_page_is_complete_for_the_requested_window_only():
    result = _collect(_Feed(_page()))
    assert result["summary"]["status"] == "COMPLETE"
    assert result["summary"]["row_count"] == 0
    assert result["summary"]["reason_codes"] == []


@pytest.mark.parametrize("pages,reason", [
    ([_page(more=True)], "TOSS_PAGINATION_INVALID"),
    ([_page(cursor="unexpected")], "TOSS_PAGINATION_INVALID"),
    ([_page([_USD] * 101)], "TOSS_INVALID_RESPONSE"),
    ([_page([{**_USD, "settlementDate": "2026-11-07"}])], "TOSS_OUTSIDE_REQUESTED_SCOPE"),
    ([_page([{**_USD, "settled": False}])], "TOSS_INVALID_RESPONSE"),
    ([_page([{**_USD, "transactionType": "DEPOSIT"}])], "TOSS_INVALID_RESPONSE"),
    ([_page([{**_KRW, "exchangeRate": "1476"}])], "TOSS_INVALID_RESPONSE"),
    ([RuntimeError("PRIVATE_EXCEPTION")], "TOSS_TRANSPORT_FAILED"),
])
def test_invalid_first_page_fails_closed(pages, reason):
    result = _collect(_Feed(*pages))
    assert result["summary"]["status"] == "FAILED"
    assert result["summary"]["reason_codes"] == [reason]
    assert not result["summary"]["pagination_complete"]
    assert result["rows"] == []
    assert "PRIVATE_EXCEPTION" not in json.dumps(result)


def test_repeated_cursor_preserves_raw_pages_but_does_not_project_the_rejected_page():
    result = _collect(_Feed(_page([_USD], more=True, cursor="again"),
                            _page([_KRW], more=True, cursor="again")))
    assert result["summary"]["status"] == "PARTIAL"
    assert result["summary"]["reason_codes"] == ["TOSS_PAGINATION_INVALID"]
    assert result["summary"]["page_count"] == 2
    assert result["summary"]["validated_page_count"] == 1
    assert len(result["raw_responses"]) == 2
    assert [row["currency"] for row in result["rows"]] == ["USD"]


def test_page_cap_after_empty_continuation_is_partial():
    feed = _Feed(_page(more=True, cursor="more"))
    result = _collect(feed, max_pages=1)
    assert len(feed.calls) == 1
    assert result["summary"]["status"] == "PARTIAL"
    assert result["summary"]["reason_codes"] == ["TOSS_PAGE_LIMIT"]
    assert result["summary"]["row_count"] == 0


def test_total_row_cap_does_not_project_the_last_page():
    feed = _Feed(*[_page([_USD] * 100, more=True, cursor=f"page-{i}") for i in range(10)],
                 _page([_KRW]))
    result = _collect(feed, max_pages=11)
    assert result["summary"]["status"] == "PARTIAL"
    assert result["summary"]["reason_codes"] == ["TOSS_ROW_LIMIT"]
    assert result["summary"]["row_count"] == 1000


@pytest.mark.parametrize("options,reason", [
    ({"account_seq": True}, "TOSS_INVALID_ACCOUNT"),
    ({"account_seq": 2**63}, "TOSS_INVALID_ACCOUNT"),
    ({"from_date": "2026-02-30"}, "TOSS_INVALID_RANGE"),
    ({"from_date": "2026-11-07"}, "TOSS_INVALID_RANGE"),
    ({"max_pages": 21}, "TOSS_INVALID_LIMIT"),
])
def test_bad_inputs_fail_before_any_request(options, reason):
    feed = _Feed()
    with pytest.raises(TossReadonlyError, match=reason):
        _collect(feed, **options)
    assert not feed.calls
