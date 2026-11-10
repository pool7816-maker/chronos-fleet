from collections import Counter

import pytest

from broker_sync_review import DETAIL_LIMIT, build_sync_review


DAY = "2026-11-09"
PUBLISHED = "2026-11-10T10:20:00+09:00"


def source(**changes):
    return {
        "resource": "meritz.overseas_orders", "kind": "ORDER", "provider": "meritz",
        "source_day": DAY, "ticker": "QLD", "state": "SOURCE_ONLY", "quantity": "5",
        "currency": "USD", "amount": "366.49", "amount_krw": None, "net_amount": None,
        "cancellation": False, "evidence_ref": "private-source-ref", **changes,
    }


def dividend(**changes):
    return {"provider": "toss", "day": DAY, "ticker": "QLD", "broker_amount": "20",
            "ledger_amount": "20", "currency": "USD", "basis": "TOSS_REPORTED_NET",
            "status": "TOSS_NET_POSSIBLE_MATCH", **changes}


def fx_row(**changes):
    return {"provider": "toss", "day": DAY, "currency": "USD", "amount_fx": "30",
            "amount_krw": None, "state": "UNPAIRED_CURRENCY_LEG", **changes}


def views(rows=(), dividends=(), fx=()):
    base = {"to_date": DAY, "rollforward": {"status": "CURRENT", "collection_at": PUBLISHED},
            "canonical_write": False, "financial_import_allowed": False}
    return ({**base, "source_rows": list(rows), "dividend_review": list(dividends)},
            {**base, "rows": list(fx)})


def test_groups_do_not_count_archived_orders_or_double_project_fx_and_dividends():
    rows = [
        source(), source(state="POSSIBLE_MATCH"), source(quantity="0", state="UNVERIFIED"),
        source(resource="toss.closed_orders", provider="toss"),
        source(resource="toss.transactions", provider="toss", kind="DIVIDEND"),
        source(resource="toss.transactions", provider="toss", kind="FX"),
    ]
    report = build_sync_review(*views(rows, [dividend()], [fx_row()]))
    assert report["status"] == "READY_FOR_REVIEW"
    assert report["archive_order_count"] == 1
    assert report["automatic_write_eligible_count"] == 0
    assert report["financial_import_allowed"] is False
    assert Counter(row["kind"] for row in report["items"]) == {"TRADE": 2, "DIVIDEND": 1, "FX": 1}
    assert {row["kind"]: row["count"] for row in report["groups"]} == {"TRADE": 2, "DIVIDEND": 1, "FX": 1}
    assert next(row for row in report["groups"] if row["kind"] == "TRADE")["possible_matches"] == 1
    assert "private-source-ref" not in repr(report)


def test_foreign_amount_remains_unclassified_and_internal_flow_requires_evidence():
    rows = [source(resource="meritz.transactions", kind="RP", currency=None, quantity=None),
            source(resource="toss.transactions", provider="toss", kind="DEPOSIT")]
    fx = [fx_row(), fx_row(currency="KRW", amount_fx=None, amount_krw="48000",
                          state="CANCELLATION_REVIEW")]
    review = build_sync_review(*views(rows, fx=fx))
    rp, transfer, usd, won = review["items"]
    assert rp["amount_basis"] == "BROKER_FOREIGN_AMOUNT" and rp["currency"] is None
    assert "RP_SEPARATE" in rp["reason_codes"]
    assert "CASH_BOUNDARY" in transfer["reason_codes"]
    assert "FX_PAIR" in usd["reason_codes"] and usd["amount"] == "30"
    assert won["state"] == "CANCELLATION" and won["amount"] == "48000"


def test_ledger_only_dividend_and_equal_fills_keep_separate_counts():
    ledger = dividend(provider="ledger", broker_amount=None, basis="LEDGER_USD_RECEIPT",
                      status="LEDGER_ONLY")
    review = build_sync_review(*views([source(), source()], [ledger]))
    assert [row["kind"] for row in review["items"]] == ["TRADE", "TRADE", "DIVIDEND"]
    assert review["items"][-1]["reason_codes"] == ["LEDGER_ONLY"]
    assert review["items"][-1]["state"] == "UNVERIFIED"
    assert review["items"][-1]["amount"] == "20"


def test_limits_detail_and_preserves_full_summary():
    review = build_sync_review(*views([source()] * (DETAIL_LIMIT + 1)))
    assert review["detail_truncated"] is True
    assert len(review["items"]) == DETAIL_LIMIT
    assert review["groups"][0]["count"] == DETAIL_LIMIT + 1


def test_requires_same_current_publication_and_readonly_inputs():
    history, fx = views([source()])
    assert build_sync_review(history, {**fx, "rollforward": {"status": "STALE",
                                                               "collection_at": PUBLISHED}})["items"] == []
    with pytest.raises(ValueError, match="PUBLICATION_MISMATCH"):
        build_sync_review(history, {**fx, "to_date": "2026-11-08"})
    with pytest.raises(ValueError, match="OBSERVATION_REQUIRED"):
        build_sync_review(history, {**fx, "financial_import_allowed": True})
