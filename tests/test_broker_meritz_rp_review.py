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
                              "redemptions": 1, "missing_native_days": 0}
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


def test_native_read_requires_published_rp_and_distinguishes_missing_inputs(monkeypatch):
    def native(*, event_kinds):
        assert event_kinds == {"RP"}
        return {DAY: [_prior(), _buy()]}, {}, DAY, 2

    monkeypatch.setattr(source, "load_native_days", native)
    result = review.load_review()
    assert result["status"] == "READY" and result["counts"]["missing_native_days"] == 2
    assert "PRIVATE_SOURCE_DESCRIPTION" not in json.dumps(result)

    def unavailable(**_):
        raise ValueError("PUBLICATION_STALE")

    monkeypatch.setattr(source, "load_native_days", unavailable)
    assert review.load_review() == {"status": "UNAVAILABLE", "read_only": True,
                                    "through_day": None, "counts": None, "rows": []}
