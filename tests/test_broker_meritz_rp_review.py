import json

import pytest

import broker_meritz_native_history as source
import broker_meritz_rp_review as review
from tests.test_broker_meritz_history import transaction


DAY = "2026-11-05"


def _prior(**changes):
    return transaction(**{"tran_srno": 7, "smcd": "112040", "smcd_name": "슈퍼365-USDRP매도",
                          "iscd": "", "kor_isnm": "슈퍼365-USDRP", "io_cls_code": "1",
                          "frcr_tfam_nwrm": "21.000", **changes})


def _buy(**changes):
    return transaction(**{"tran_srno": 8, "smcd": "112050", "smcd_name": "슈퍼365-USDRP매수",
                          "iscd": "", "kor_isnm": "USD RP", "io_cls_code": "2",
                          "frcr_tr_amt": "20.250", "frcr_tfam_nwrm": "0.750", **changes})


def _review(*rows):
    return review.build_review({DAY: rows}, through_day=DAY, missing_native_days=0)


def test_positive_debit_separate_from_redemption_and_no_raw_identifiers():
    data = _review(_prior(), _buy())
    redemption, purchase = data["rows"]
    assert redemption["status"] == "REDEMPTION_UNVERIFIED"
    assert redemption["confirmed_debit_usd"] is None
    assert purchase["status"] == "DEBIT_CONFIRMED"
    assert purchase["confirmed_debit_usd"] == "20.25"
    assert data["counts"] == {"purchases": 1, "confirmed_debits": 1, "held_purchases": 0,
                              "redemptions": 1, "confirmed_credits": 0, "missing_native_days": 0}
    assert not {"iscd", "tran_srno", "rcpy_srno"}.intersection(purchase)


@pytest.mark.parametrize(("prior", "buy", "expected"), [
    (_prior(tran_srno=6), _buy(), "PREDECESSOR_UNVERIFIED"),
    (_prior(tran_srno=8), _buy(), "PREDECESSOR_UNVERIFIED"),
    (_prior(tran_srno=9), _buy(), "PREDECESSOR_UNVERIFIED"),
    (_prior(crcd="EUR"), _buy(), "PREDECESSOR_UNVERIFIED"),
    (_prior(smcd="083060", smcd_name="슈퍼365-RP매도"), _buy(), "PREDECESSOR_UNVERIFIED"),
    (_prior(frcr_tfam_nwrm=""), _buy(), "PREDECESSOR_UNVERIFIED"),
    (_prior(), _buy(io_cls_code="1"), "TRANSACTION_UNVERIFIED"),
    (_prior(), _buy(crcd="KRW"), "TRANSACTION_UNVERIFIED"),
    (_prior(), _buy(frcr_tfam_nwrm="1.00"), "AMOUNT_MISMATCH"),
])
def test_incomplete_debit_proof_withholds_amount(prior, buy, expected):
    data = _review(prior, buy)
    assert data["counts"]["confirmed_debits"] == 0
    assert data["counts"]["held_purchases"] == 1
    assert data["rows"][-1]["status"] == expected
    assert data["rows"][-1]["confirmed_debit_usd"] is None


def test_first_event_cannot_use_previous_day_balance():
    prior_day = "2026-11-04"
    data = review.build_review({prior_day: [_prior(tr_date="20261104")], DAY: [_buy()]},
                               through_day=DAY, missing_native_days=0)
    assert data["rows"][0]["status"] == "PREDECESSOR_UNVERIFIED"


def test_day_with_cancellation_has_no_active_confirmed_debit():
    data = _review(_prior(), _buy(), _buy(tran_srno=9, rcpy_srno=8, cncl_yn="Y", io_cls_code="1"))
    assert [row["status"] for row in data["rows"]] == [
        "REDEMPTION_UNVERIFIED", "TRANSACTION_UNVERIFIED", "CANCELLED",
    ]
    assert data["counts"]["confirmed_debits"] == 0
    assert data["counts"]["held_purchases"] == 2


def test_cancellation_with_alternate_description_still_holds_purchase():
    data = _review(_prior(), _buy(), _buy(tran_srno=9, rcpy_srno=8, cncl_yn="Y", io_cls_code="1",
                                          smcd_name="슈퍼365-USDRP매수취소"))
    assert data["counts"]["confirmed_debits"] == 0
    assert data["rows"][-1]["status"] == "TRANSACTION_UNVERIFIED"


def test_exact_redemption_credit_leaves_principal_and_net_interest_unverified():
    redemption = _prior(tran_srno=9, frcr_tfam_nwrm="21.100", frcr_tr_amt="20.350",
                        frcr_int_amt="0.100", prnc_bal="99")
    data = _review(_prior(), _buy(), redemption)
    row = data["rows"][-1]
    assert row["status"] == "CREDIT_CONFIRMED" and row["confirmed_credit_usd"] == "20.35"
    assert row["confirmed_debit_usd"] is None and data["counts"]["confirmed_credits"] == 1
    assert data["interest_rows"][-1] == {"day": DAY, "kind": "RP_REDEMPTION",
                                        "reported_foreign_interest": "0.1", "reported_currency": None,
                                        "status": "CURRENCY_UNVERIFIED"}


@pytest.mark.parametrize("change", [
    {"crcd": "KRW"}, {"io_cls_code": "2"}, {"tran_srno": 10}, {"frcr_tfam_nwrm": "21.101"},
])
def test_incomplete_redemption_proof_withholds_incoming_cash(change):
    redemption = _prior(**{"tran_srno": 9, "frcr_tfam_nwrm": "21.100", "frcr_tr_amt": "20.350", **change})
    data = _review(_prior(), _buy(), redemption)
    assert data["rows"][-1]["status"] == "REDEMPTION_UNVERIFIED"
    assert data["rows"][-1]["confirmed_credit_usd"] is None
    assert data["counts"]["confirmed_credits"] == 0


def test_deposit_interest_is_not_inferred_from_reported_amount_or_balance():
    foreign = transaction(tran_srno=9, smcd="015170", smcd_name="외화예탁금이용료", io_cls_code="1",
                          frcr_int_amt="0.010", frcr_tfam_nwrm="0.760", frcr_tr_amt="0.010")
    generic = transaction(tran_srno=10, smcd="015110", smcd_name="예탁금이용료", io_cls_code="1",
                          frcr_int_amt="0.011", crcd="USD")
    data = _review(_prior(), _buy(), foreign, generic)
    assert len(data["rows"]) == 2
    assert data["interest_rows"][1:] == [
        {"day": DAY, "kind": "FOREIGN_DEPOSIT", "reported_foreign_interest": "0.01",
         "reported_currency": None, "status": "CURRENCY_UNVERIFIED"},
        {"day": DAY, "kind": "DEPOSIT", "reported_foreign_interest": "0.011",
         "reported_currency": "USD", "status": "NET_UNVERIFIED"},
    ]


def test_interest_distinguishes_unreported_value_and_cancellation_from_zero():
    generic = transaction(tran_srno=9, smcd="015110", smcd_name="예탁금이용료", io_cls_code="1")
    data = _review(generic, {**generic, "tran_srno": 10, "frcr_int_amt": "0.000"},
                   {**generic, "tran_srno": 11, "cncl_yn": "Y", "frcr_int_amt": "4.000"})
    assert [row["reported_foreign_interest"] for row in data["interest_rows"]] == [None, "0", "4"]
    assert [row["status"] for row in data["interest_rows"]] == [
        "AMOUNT_UNREPORTED", "CURRENCY_UNVERIFIED", "CANCELLED",
    ]


def test_native_read_requires_published_rp_and_distinguishes_missing_inputs(monkeypatch):
    def native(*, event_kinds):
        assert event_kinds == {"RP", "INTEREST"}
        return {DAY: [_prior(), _buy()]}, {}, DAY, 2

    monkeypatch.setattr(source, "load_native_days", native)
    result = review.load_review()
    assert result["status"] == "READY" and result["counts"]["missing_native_days"] == 2
    assert "PRIVATE_SOURCE_DESCRIPTION" not in json.dumps(result)

    def unavailable(**_):
        raise ValueError("PUBLICATION_STALE")

    monkeypatch.setattr(source, "load_native_days", unavailable)
    assert review.load_review() == {"status": "UNAVAILABLE", "read_only": True,
                                    "through_day": None, "counts": None, "rows": [], "interest_rows": []}
