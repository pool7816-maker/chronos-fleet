"""Synthetic reconciliation tests with no account or database access."""
from copy import deepcopy
import json

import pytest

from broker_history_reconciliation import (
    CONTRACT, MAX_MATCH_IDS, HistoryReconciliationError, reconcile_history, review_dividends,
)


DAY = "2026-11-05"
NEXT_DAY = "2026-11-06"
BROKER_TRADE = {
    "provider": "meritz", "day_candidates": [DAY], "ticker": "QLD", "action": "BUY",
    "quantity": "3.00000000", "unit_price": "54.4400", "currency": "USD",
    "kind": "TRADE", "cancellation": False, "evidence_ref": "a" * 64,
}
LEDGER_TRADE = {"id": 17, "date": DAY, "ticker": "QLD", "action": "BUY", "quantity": 3.0, "price": 54.44}


def test_exact_decimal_identity_remains_a_candidate_and_preserves_source_precision():
    sources = [{**BROKER_TRADE, "native_order_id": "PRIVATE_ORDER", "account_no": "PRIVATE_ACCOUNT"}]
    ledger = [{**LEDGER_TRADE, "memo": "PRIVATE_MEMO"}]
    original = deepcopy((sources, ledger))

    review = reconcile_history(sources, ledger)

    assert (sources, ledger) == original
    assert review["contract"] == CONTRACT and review["status"] == "COMPLETE"
    assert review["canonical_write"] is review["financial_import_allowed"] is review["completeness_certified"] is False
    source, = review["source_rows"]
    ledger_row, = review["ledger_rows"]
    assert source["state"] == ledger_row["state"] == "POSSIBLE_MATCH"
    assert source["source_index"] == 0 and source["evidence_ref"] == "a" * 64
    assert source["possible_ledger_ids"] == [17] and ledger_row["ledger_id"] == 17
    assert source["candidate_count"] == ledger_row["candidate_count"] == 1
    assert source["quantity"] == "3.00000000" and source["unit_price"] == "54.4400"
    assert "PRIVATE_" not in json.dumps(review)


def test_identical_two_broker_rows_are_not_merged_into_one_ledger_match():
    review = reconcile_history([BROKER_TRADE, {**BROKER_TRADE, "provider": "toss"}], [LEDGER_TRADE])
    assert [row["source_index"] for row in review["source_rows"]] == [0, 1]
    assert [row["state"] for row in review["source_rows"]] == ["AMBIGUOUS_MATCH", "AMBIGUOUS_MATCH"]
    assert all(row["possible_ledger_ids"] == [17] and row["candidate_count"] == 1 for row in review["source_rows"])
    assert review["ledger_rows"][0]["candidate_count"] == 2
    assert review["ledger_rows"][0]["state"] == "AMBIGUOUS_MATCH"
    assert review["summary"]["source_state_counts"]["AMBIGUOUS_MATCH"] == 2


def test_multiple_date_and_same_day_candidates_propagate_ambiguity_to_each_ledger_row():
    source = {**BROKER_TRADE, "day_candidates": [DAY, DAY, NEXT_DAY]}
    ledger = [LEDGER_TRADE, {**LEDGER_TRADE, "id": 18}, {**LEDGER_TRADE, "id": 19, "date": NEXT_DAY}]
    review = reconcile_history([source], ledger)
    row, = review["source_rows"]
    assert row["day_candidates"] == [DAY, NEXT_DAY]
    assert row["state"] == "AMBIGUOUS_MATCH" and row["candidate_count"] == 3
    assert row["possible_ledger_ids"] == [17, 18, 19]
    assert all(row["state"] == "AMBIGUOUS_MATCH" for row in review["ledger_rows"])


@pytest.mark.parametrize("difference", [
    {"day_candidates": [NEXT_DAY]}, {"ticker": "QQQ"}, {"action": "SELL"},
    {"quantity": "3.00000000001"}, {"unit_price": "54.44000000001"},
])
def test_any_matching_field_difference_keeps_source_and_ledger_separate(difference):
    review = reconcile_history([{**BROKER_TRADE, **difference}], [LEDGER_TRADE])
    assert review["source_rows"][0]["state"] == "SOURCE_ONLY"
    assert review["ledger_rows"][0]["state"] == "LEDGER_ONLY"
    assert review["source_rows"][0]["candidate_count"] == 0


def test_cash_and_cancellation_rows_keep_amounts_but_never_participate_in_trade_matching():
    dividend = {**BROKER_TRADE, "kind": "DIVIDEND", "action": "OTHER", "quantity": None,
                "unit_price": None, "amount": "17.08000", "net_amount": "14.520001",
                "amount_krw": None, "commission": "0", "tax": "2.559999"}
    fx = {**dividend, "kind": "FX", "currency": "KRW", "amount_krw": "-137413",
          "amount": "-137413", "net_amount": None, "commission": None, "tax": None}
    review = reconcile_history([dividend, fx, {**BROKER_TRADE, "cancellation": True}], [LEDGER_TRADE])
    cash, exchange, cancelled = review["source_rows"]
    assert [row["state"] for row in (cash, exchange, cancelled)] == ["NON_TRADE", "NON_TRADE", "CANCELLATION"]
    assert (cash["amount"], cash["net_amount"], cash["commission"], cash["tax"]) == (
        "17.08000", "14.520001", "0", "2.559999",
    )
    assert exchange["amount_krw"] == "-137413" and exchange["net_amount"] is None
    assert review["ledger_rows"][0]["state"] == "LEDGER_ONLY"


@pytest.mark.parametrize("problem", [
    {"currency": None}, {"currency": "KRW"}, {"quantity": "0"}, {"unit_price": None},
    {"kind": "PRIVATE_RAW_KIND"}, {"evidence_ref": "PRIVATE_RAW_PIN"},
    {"day_candidates": [DAY, "2026-02-30"]}, {"provider": "PRIVATE_RAW_PROVIDER"},
    {"cancellation": 0},
])
def test_ineligible_or_malformed_source_rows_are_retained_safely_without_matches(problem):
    result = reconcile_history([{**BROKER_TRADE, **problem}], [LEDGER_TRADE])
    assert result["status"] == "PARTIAL"
    assert result["source_rows"][0]["state"] == "UNVERIFIED"
    assert result["source_rows"][0]["possible_ledger_ids"] == []
    assert result["ledger_rows"][0]["state"] == "LEDGER_ONLY"
    assert "PRIVATE_RAW_" not in json.dumps(result)


def test_duplicate_ledger_identity_and_unusable_rows_remain_visible_but_are_not_candidates():
    review = reconcile_history([None, BROKER_TRADE], [LEDGER_TRADE, LEDGER_TRADE, None])
    assert review["summary"]["source_row_count"] == 2 and review["summary"]["ledger_row_count"] == 3
    assert review["summary"]["ledger_state_counts"]["UNVERIFIED"] == 3
    assert [row["state"] for row in review["source_rows"]] == ["UNVERIFIED", "SOURCE_ONLY"]


def test_large_identical_bucket_reports_all_candidates_but_bounds_reference_projection():
    ledger = [{**LEDGER_TRADE, "id": i + 1} for i in range(MAX_MATCH_IDS + 5)]
    review = reconcile_history([BROKER_TRADE, BROKER_TRADE], ledger)
    assert len(review["ledger_rows"]) == MAX_MATCH_IDS + 5
    assert all(row["candidate_count"] == MAX_MATCH_IDS + 5 for row in review["source_rows"])
    assert all(len(row["possible_ledger_ids"]) == MAX_MATCH_IDS for row in review["source_rows"])
    assert all(row["candidate_count"] == 2 for row in review["ledger_rows"])


def test_no_rows_does_not_assert_historical_completeness():
    result = reconcile_history([], [])
    assert result["status"] == "COMPLETE" and result["completeness_certified"] is False
    assert result["summary"]["source_row_count"] == result["summary"]["ledger_row_count"] == 0
    with pytest.raises(HistoryReconciliationError, match="^HISTORY_RECONCILIATION_LIMIT$"):
        reconcile_history("PRIVATE_PAYLOAD", [])


BROKER_DIVIDEND = {**BROKER_TRADE, "provider": "toss", "kind": "DIVIDEND", "action": "OTHER",
                   "quantity": None, "unit_price": None, "amount": "8.125", "net_amount": "7.1250"}
LEDGER_DIVIDEND = {"date": DAY, "ticker": "CASH", "action": "BUY", "quantity": 7.125,
                   "price": 1.0, "memo": "[배당] QLD PRIVATE_MEMO"}


def _dividends(broker, ledger):
    return review_dividends(reconcile_history(broker, [])["source_rows"], ledger)


@pytest.mark.parametrize(("changes", "status"), [
    ({}, "TOSS_NET_POSSIBLE_MATCH"),
    ({"net_amount": "7.1251"}, "TOSS_NET_DIFFERENT"),
    ({"currency": "KRW"}, "BROKER_AMOUNT_UNVERIFIED"),
    ({"net_amount": None}, "BROKER_AMOUNT_UNVERIFIED"),
    ({"provider": "meritz", "amount": "7.1250"}, "MERITZ_AMOUNT_REVIEW"),
])
def test_dividend_preserves_amount_basis_even_when_numeric_values_agree(changes, status):
    source = {**BROKER_DIVIDEND, **changes, "account_number": "PRIVATE_ACCOUNT"}
    result, = _dividends([source], [LEDGER_DIVIDEND])
    assert result["status"] == status and result["candidate_count"] == 1
    assert result["ledger_amount"] == "7.125"
    if source["provider"] == "meritz":
        assert result["currency"] is None and result["basis"] == "MERITZ_FOREIGN_AMOUNT"
    assert "PRIVATE" not in json.dumps(result)


def test_dividend_matches_primary_day_and_exposes_cancellation_and_unverified_ledger():
    source = [
        {**BROKER_DIVIDEND, "day_candidates": [NEXT_DAY, DAY]},
        {**BROKER_DIVIDEND, "cancellation": True},
        {**BROKER_DIVIDEND, "evidence_ref": "PRIVATE_PROVENANCE"},
    ]
    malformed = {**LEDGER_DIVIDEND, "price": 2.0}
    rows = _dividends(source, [LEDGER_DIVIDEND, malformed])
    assert [row["status"] for row in rows] == [
        "SOURCE_ONLY", "CANCELLATION", "UNVERIFIED", "LEDGER_ONLY", "UNVERIFIED",
    ]
    assert [row["candidate_count"] for row in rows] == [0] * 5
    assert rows[-1]["ledger_amount"] is None and "PRIVATE" not in json.dumps(rows)


@pytest.mark.parametrize(("source_count", "ledger_count"), [(1, 2), (2, 1)])
def test_dividend_does_not_collapse_repeated_rows(source_count, ledger_count):
    rows = _dividends([BROKER_DIVIDEND] * source_count, [LEDGER_DIVIDEND] * ledger_count)
    assert len(rows) == source_count + ledger_count
    assert all(row["status"] == "AMBIGUOUS_MATCH" for row in rows)
    assert all(row["ledger_amount"] is None and row["candidate_count"] == ledger_count
               for row in rows[:source_count])
    assert all(row["ledger_amount"] == "7.125" for row in rows[source_count:])
