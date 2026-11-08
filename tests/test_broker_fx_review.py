"""End-to-end synthetic projections for the two FX history adapters."""
from copy import deepcopy
import json

import pytest

from broker_fx_review import CONTRACT, FxReviewError, build_review
from broker_meritz_fx_history import collect_fx_history as meritz_history
from broker_toss_fx_history import collect_fx_history as toss_history


START, END = "2026-11-01", "2026-11-08"
MERITZ = {
    "tr_date": "20261106", "mnec_clcd": "1", "aply_exrt": "970.1200",
    "aplt_date": "20261105", "aplt_hour": "230102", "aplt_srno": 99912345678,
    "frcr_tr_amt": "5000.000", "tr_amt": "48506", "crcd": "JPY", "rspn_cntt": "정상",
    "accountNo": "PRIVATE_MERITZ_ACCOUNT",
}
USD = {
    "transactionType": "EXCHANGE_IN", "marketCountry": "US", "currency": "USD",
    "symbol": None, "assetClass": None, "isinCode": None, "quantity": None,
    "filledPrice": None, "amount": "100.0123", "commission": "0.001", "tax": "0",
    "netAmount": "100.0113", "exchangeRate": "1476.1357", "settlementDate": "2026-11-07",
    "settled": True, "transactionTime": "2026-11-06T23:59:00+09:00",
    "isCancellation": False, "nativeId": "PRIVATE_TOSS_REFERENCE",
}
KRW = {
    **USD, "transactionType": "EXCHANGE_OUT", "marketCountry": "KR", "currency": "KRW",
    "amount": "147631", "commission": "0", "netAmount": "147631", "exchangeRate": None,
}


def _envelope(provider, history, *, start=START, end=END):
    return {"provider": provider, "from_date": start, "to_date": end,
            "manifest_sha256": ("1" if provider == "meritz" else "2") * 64, "history": history}


def _meritz(rows=(), *, start=START, end=END, partial=False):
    def read(path, params):
        return {"http_status": 200, "headers": {}, "read_at": "2026-11-08T00:01:00Z", "data": {
            "data": deepcopy(list(rows)), "rsp_cd": "5762" if partial else "5766",
            "tr_cont": "1" if partial else "0", "tr_cont_key": "private key",
        }}
    return _envelope("meritz", meritz_history(read, from_date=start, to_date=end, max_pages=1),
                     start=start, end=end)


def _toss(rows=(), *, start=START, end=END):
    def read(path, params, *, headers):
        offset = int(params.get("cursor", "0"))
        page = deepcopy(list(rows[offset:offset + 100]))
        more = offset + 100 < len(rows)
        return {"http_status": 200, "headers": {}, "read_at": "2026-11-08T00:01:00Z", "data": {
            "result": {"transactions": page, "hasNext": more, "nextCursor": str(offset + 100) if more else None},
        }}
    return _envelope("toss", toss_history(read, account_seq=9997654321, from_date=start, to_date=end),
                     start=start, end=end)


def _review(*sources):
    return build_review(list(sources), from_date=START, to_date=END)


def test_exact_legs_days_and_cancellations_without_any_native_references():
    meritz = _meritz([MERITZ, {**MERITZ, "mnec_clcd": "3", "frcr_tr_amt": "-5000.000", "tr_amt": "-48506"}])
    toss = _toss([KRW, USD, {**USD, "isCancellation": True, "exchangeRate": None}])
    original = deepcopy((meritz, toss))
    review = _review(meritz, toss)
    assert (meritz, toss) == original
    assert review["contract"] == CONTRACT
    assert review["status"] == "COMPLETE"
    assert all(review[key] is False for key in (
        "canonical_write", "financial_import_allowed", "historical_coverage_certified",
        "settlement_certified", "stock_trade_fx_certified",
    ))
    assert review["coverage"]["meritz"]["windows"] == [{
        "from_date": START, "to_date": END, "status": "COMPLETE", "row_count": 2,
    }]
    assert review["coverage"]["toss"]["row_count"] == 3
    krw, usd, toss_cancel, jpy, meritz_cancel = review["rows"]
    assert (krw["direction"], krw["day"], krw["date_basis"]) == ("EXCHANGE_OUT", "2026-11-07", "KST_SETTLEMENT_DATE")
    assert (krw["amount_krw"], krw["amount_fx"], krw["applied_rate"]) == ("147631", None, None)
    assert (usd["amount_krw"], usd["amount_fx"], usd["applied_rate"]) == (None, "100.0123", "1476.1357")
    assert (usd["net_amount"], usd["commission"], usd["tax"]) == ("100.0113", "0.001", "0")
    assert usd["state"] == "UNPAIRED_CURRENCY_LEG"
    assert toss_cancel["state"] == "CANCELLATION_REVIEW" and toss_cancel["applied_rate"] is None
    assert (jpy["currency"], jpy["day"], jpy["date_basis"]) == ("JPY", "2026-11-06", "BROKER_TRANSACTION_DATE")
    assert (jpy["amount_krw"], jpy["amount_fx"], jpy["applied_rate"]) == ("48506", "5000.000", "970.1200")
    assert (meritz_cancel["amount_krw"], meritz_cancel["amount_fx"]) == ("-48506", "-5000.000")
    assert meritz_cancel["state"] == "CANCELLATION_REVIEW"
    rendered = json.dumps(review)
    assert all(value not in rendered for value in (
        "99912345678", "9997654321", "PRIVATE_", "230102", "2026-11-05", "private key",
        "manifest_sha256", "raw_pages", "raw_responses", "transaction_time",
    ))


def test_194_toss_currency_rows_stay_individual_across_pages_even_if_values_repeat():
    review = _review(_meritz(), _toss([KRW, USD] * 97))
    assert review["status"] == "COMPLETE"
    assert review["coverage"]["toss"]["row_count"] == len(review["rows"]) == 194
    assert [row["currency"] for row in review["rows"]] == ["KRW", "USD"] * 97
    assert all(row["state"] == "UNPAIRED_CURRENCY_LEG" for row in review["rows"])
    assert "exchange_count" not in json.dumps(review)


def test_missing_amounts_are_preserved_instead_of_inferred_from_rates_or_netted():
    source = {**USD, "amount": None, "netAmount": None, "exchangeRate": "0.000"}
    unconfirmed = {**MERITZ, "rspn_cntt": "PRIVATE_UNCONFIRMED"}
    review = _review(_meritz([unconfirmed]), _toss([source]))
    toss, meritz = review["rows"]
    assert (toss["amount_krw"], toss["amount_fx"], toss["net_amount"], toss["applied_rate"]) == (
        None, None, None, "0.000",
    )
    assert meritz["state"] == "PROCESSING_UNCONFIRMED"
    assert meritz["applied_rate"] == "970.1200"
    assert "PRIVATE_UNCONFIRMED" not in json.dumps(review)


def test_adjacent_inclusive_windows_cover_range_even_when_sources_are_empty():
    review = _review(_meritz(start="2026-11-04"), _toss(), _meritz(end="2026-11-03"))
    assert review["status"] == "COMPLETE" and not review["rows"]
    scope = review["coverage"]["meritz"]
    assert scope["gaps"] == scope["issues"] == []
    assert [window["from_date"] for window in scope["windows"]] == [START, "2026-11-04"]


def test_scope_gaps_and_missing_provider_are_distinct_from_empty_complete_reads():
    review = _review(_meritz(start="2026-11-02", end="2026-11-03"), _meritz(start="2026-11-06", end="2026-11-07"))
    meritz, toss = (review["coverage"][provider] for provider in ("meritz", "toss"))
    assert review["status"] == meritz["status"] == "PARTIAL"
    assert meritz["issues"] == ["COVERAGE_GAP"]
    assert meritz["gaps"] == [
        {"from_date": START, "to_date": START},
        {"from_date": "2026-11-04", "to_date": "2026-11-05"},
        {"from_date": END, "to_date": END},
    ]
    assert toss["status"] == "FAILED" and toss["issues"] == ["MISSING_SOURCE", "COVERAGE_GAP"]
    assert toss["gaps"] == [{"from_date": START, "to_date": END}]


def test_partial_page_and_explicit_failed_window_do_not_become_empty_success():
    review = _review(_meritz([MERITZ], partial=True), _envelope("toss", None))
    assert review["status"] == "PARTIAL" and len(review["rows"]) == 1
    meritz, toss = (review["coverage"][provider] for provider in ("meritz", "toss"))
    assert meritz["issues"] == ["SOURCE_PARTIAL"] and meritz["windows"][0]["status"] == "PARTIAL"
    assert toss["issues"] == ["SOURCE_FAILED"] and toss["windows"][0]["status"] == "FAILED"
    assert meritz["gaps"] == toss["gaps"] == []


def test_overlap_withholds_conflicting_windows_even_at_one_inclusive_boundary():
    review = _review(
        _toss([USD]),
        _meritz([MERITZ], end="2026-11-06"),
        _meritz([MERITZ], start="2026-11-06", end="2026-11-06"),
        _meritz(start="2026-11-06", end="2026-11-07"),
        _meritz(start=END),
    )
    meritz = review["coverage"]["meritz"]
    assert review["status"] == meritz["status"] == "PARTIAL"
    assert meritz["issues"] == ["OVERLAPPING_WINDOWS"] and not meritz["gaps"]
    assert [row["status"] for row in meritz["windows"]] == ["FAILED", "FAILED", "FAILED", "COMPLETE"]
    assert [row["provider"] for row in review["rows"]] == ["toss"]


@pytest.mark.parametrize("mutation", ("scope", "pagination", "count", "bad-date", "bad-rate", "bad-direction"))
def test_inconsistent_history_withholds_the_whole_window_and_keeps_other_provider(mutation):
    source = _toss([USD])
    history = source["history"]
    if mutation == "scope":
        history["private_scope"]["from_date"] = "2026-11-02"
    elif mutation == "pagination":
        history["summary"]["pagination_complete"] = False
    elif mutation == "count":
        history["summary"]["row_count"] = 2
    elif mutation == "bad-date":
        history["rows"][0]["settlement_date"] = "2026-10-31"
    elif mutation == "bad-rate":
        history["rows"][0]["exchange_rate"] = "PRIVATE_VALUE"
    else:
        history["rows"][0]["transaction_type"] = "DEPOSIT"
    result = _review(source, _meritz([MERITZ]))
    assert result["status"] == "PARTIAL"
    assert result["coverage"]["toss"]["issues"] == ["INVALID_SOURCE"]
    assert len(result["rows"]) == 1 and result["rows"][0]["provider"] == "meritz"
    assert "PRIVATE_VALUE" not in json.dumps(result)


@pytest.mark.parametrize("change", [
    {"manifest_sha256": "PRIVATE_BAD_PIN"},
    {"provider": []},
    {"provider": "unknown"},
    {"from_date": "2026-10-31"},
])
def test_invalid_envelopes_raise_a_fixed_diagnostic(change):
    source = {**_meritz(), **change}
    with pytest.raises(FxReviewError, match="^INVALID_SOURCE$"):
        _review(source)


def test_no_sources_reports_failed_with_both_full_date_gaps():
    review = _review()
    assert review["status"] == "FAILED" and review["rows"] == []
    assert all(item["gaps"] == [{"from_date": START, "to_date": END}] for item in review["coverage"].values())
