import pytest

import broker_cash_flow_review as cash
from platform_api_core import readonly_snapshot
from tests.test_broker_meritz_history import transaction


DAY = "2026-11-05"


def _meritz(**changes):
    return transaction(**{"tran_srno": 8, "smcd": "102010", "smcd_name": "전자계좌입금",
                          "io_cls_code": "1", "frcr_tr_amt": "0.000", "tr_amt": "2,000,000,000",
                          "tfam_nwrm": 2_000_000_100, **changes})


def _toss(code, **changes):
    return {"transactionType": code, "settlementDate": DAY, "currency": "USD",
            "netAmount": "50.00", "settled": True, "isCancellation": False, **changes}


def _review(con, meritz=(), toss=()):
    return cash.build_review({DAY: meritz}, {DAY: toss}, con, through_day=DAY, coverage=[])


def test_meritz_positive_krw_balance_delta_still_needs_counterparty():
    previous = transaction(tran_srno=7, tfam_nwrm=100)
    deposit, transfer = _review(None, [previous, _meritz(), _meritz(
        tran_srno=9, smcd="004010", smcd_name="타사대체입고",
    )])["rows"]
    assert deposit["source_status"] == "MERITZ_KRW_DELTA_MATCH"
    assert deposit["classification"] == "COUNTERPART_UNVERIFIED"
    assert deposit["reported_amount"] == "2000000000"
    assert deposit["ledger_candidates"] is None
    assert transfer["classification"] == "SECURITIES_TRANSFER"
    assert transfer["reported_amount"] is transfer["currency"] is None


@pytest.mark.parametrize("previous,changes", [
    (transaction(tran_srno=6, tfam_nwrm=100), {}),
    (transaction(tran_srno=7, tfam_nwrm=0), {}),
    (transaction(tran_srno=7, tfam_nwrm=100, cncl_yn="Y"), {}),
    (transaction(tran_srno=7, tfam_nwrm=100), {"crcd": "USD"}),
    (transaction(tran_srno=7, tfam_nwrm=100), {"frcr_tr_amt": "1.000"}),
])
def test_meritz_report_does_not_invent_balance_confirmation(previous, changes):
    row, = _review(None, [previous, _meritz(**changes)])["rows"]
    assert row["source_status"] == "MERITZ_REPORTED"
    assert row["classification"] == "COUNTERPART_UNVERIFIED"


def test_toss_pending_cancelled_krw_and_securities_are_excluded_from_usd_ledger_comparison():
    rows = [_toss("DEPOSIT", settled=False), _toss("WITHDRAWAL", isCancellation=True),
            _toss("DEPOSIT", currency="KRW"), _toss("SECURITIES_TRANSFER_OUT")]
    data = _review(None, toss=rows)
    assert data["counts"]["settled_toss_cash"] == 1
    assert [row["source_status"] for row in data["rows"]] == [
        "UNSETTLED", "CANCELLED", "TOSS_SETTLED", "SECURITIES_REPORTED",
    ]
    assert [row["direction"] for row in data["rows"]] == ["IN", "OUT", "IN", "OUT"]
    assert all(row["ledger_candidates"] is None for row in data["rows"])
    assert data["rows"][-1]["reported_amount"] is None


@pytest.mark.parametrize("cancelled_net", ["50", None])
def test_same_day_toss_cancelled_match_leaves_settled_row_for_review(cancelled_net):
    rows = [_toss("DEPOSIT"), _toss("DEPOSIT", isCancellation=True, netAmount=cancelled_net),
            _toss("DEPOSIT", currency="KRW")]
    data = _review(None, toss=rows)
    assert [row["source_status"] for row in data["rows"]] == [
        "CANCELLATION_REVIEW", "CANCELLED", "TOSS_SETTLED",
    ]
    assert data["rows"][0]["ledger_candidates"] is None


def test_usd_ledger_duplicate_candidates_require_specific_leg_date_direction_amount(temp_db):
    with temp_db.conn() as con:
        con.executemany("INSERT INTO trades(date,ticker,action,quantity,price,leg_type) VALUES (?,?,?,?,?,?)", [
            (DAY, "CASH", "BUY", 50, 1, "EXTERNAL_CASH"),
            (DAY, "CASH", "SELL", 50, 1, "RECONCILIATION_EXTERNAL"),
            (DAY, "CASH", "SELL", 50, 1, "DIVIDEND"),
            ("2026-11-04", "CASH", "SELL", 50, 1, "EXTERNAL_CASH"),
        ])
    with readonly_snapshot() as scope:
        sources = [_toss("DEPOSIT"), _toss("WITHDRAWAL")]
        deposit, withdrawal = _review(scope.connection, toss=sources)["rows"]
        assert (deposit["ledger_status"], deposit["ledger_candidates"]) == ("POSSIBLE_MATCH", 1)
        assert (withdrawal["ledger_status"], withdrawal["ledger_candidates"]) == ("NO_CANDIDATE", 0)
        assert deposit["classification"] == "COUNTERPART_UNVERIFIED"
        duplicate = _review(scope.connection, toss=[sources[0], sources[0]])["rows"]
        assert {row["ledger_status"] for row in duplicate} == {"AMBIGUOUS_MATCH"}
    assert temp_db.count("trades") == 4


def test_publication_change_clears_review_and_owner_snapshot_is_reused(temp_db, monkeypatch):
    import broker_meritz_native_history as sources
    import broker_refresh
    import platform_api_core

    monkeypatch.setattr(sources, "load_native_days", lambda **_: ({}, {}, DAY, 0))
    monkeypatch.setattr(sources, "load_toss_native_days", lambda **_: ({DAY: [_toss("DEPOSIT")]}, DAY, 1))
    marker = {"status": "AVAILABLE", "key": "begin"}
    monkeypatch.setattr(broker_refresh, "read_refresh_marker", lambda: marker.copy())
    with readonly_snapshot():
        def unexpected():
            raise AssertionError("Should reuse the existing read snapshot")
        monkeypatch.setattr(platform_api_core, "readonly_snapshot", unexpected)
        result = cash.load_review()
        assert result["status"] == "READY"
        assert result["coverage"][1]["missing_days"] == 1
        markers = iter([marker, {**marker, "key": "next"}])
        monkeypatch.setattr(broker_refresh, "read_refresh_marker", lambda: next(markers))
        unavailable = cash.load_review()
        assert unavailable["status"] == "UNAVAILABLE" and not unavailable["rows"]
