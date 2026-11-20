import pytest

from broker_security_movement_review import build_security_review
from tests.test_broker_meritz_history import transaction


DAY = "2026-11-05"
SYMBOLS = {"TEST.AX": "TEST"}


def _receipt(*, day=DAY, **changes):
    return transaction(**{"tr_date": day.replace("-", ""), "smcd": "004010", "smcd_name": "타사대체입고",
                          "iscd": "TEST.AX", "io_cls_code": "1", "if_tr_qty": "2.000", **changes})


def _delivery(*, day="2026-11-02", **changes):
    return {"transactionType": "SECURITIES_TRANSFER_OUT", "symbol": "TEST", "isinCode": "US0378331005",
            "marketCountry": "USA", "currency": "USD", "settled": True, "isCancellation": False,
            "settlementDate": day, "quantity": "2", **changes}


def _split(side, **changes):
    disposition = {"IN": ("229030", "액면분할입고", "1", "4"), "OUT": ("229040", "액면분할출고", "2", "2")}
    code, name, flow, quantity = disposition[side]
    return _receipt(**{"smcd": code, "smcd_name": name, "io_cls_code": flow, "if_tr_qty": quantity, **changes})


def _review(receipts, deliveries, *, symbols=SYMBOLS, complete=True):
    meritz, toss = {}, {}
    for row in receipts:
        raw = row["tr_date"]
        day = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
        meritz.setdefault(day, []).append(row)
    for row in deliveries:
        toss.setdefault(row["settlementDate"], []).append(row)
    return build_security_review(meritz, toss, symbols, complete=complete)


def test_reciprocal_unique_pair_preserves_quantity_and_holds_actual_transfer():
    result = _review([_receipt(), _split("IN"), _split("OUT")], [_delivery()])
    assert result["transfer_pairs"] == [{"ticker": "TEST", "meritz_day": DAY, "toss_day": "2026-11-02",
                                         "quantity": "2"}]
    assert result["split_pairs"] == [{"day": DAY, "ticker": "TEST", "out_quantity": "2", "in_quantity": "4"}]
    assert result["counts"] == {"transfer_candidates": 1, "unpaired_meritz": 0, "unpaired_toss": 0,
                                "split_candidates": 1, "unpaired_split_rows": 0}


@pytest.mark.parametrize("delivery", [
    _delivery(day="2026-11-01"), _delivery(day="2026-11-06"), _delivery(quantity="3"),
    _delivery(marketCountry="HK"), _delivery(isinCode="US0378331006"),
    _delivery(settled=False), _delivery(isCancellation=True), _delivery(currency="KRW"),
])
def test_wrong_date_quantity_market_or_status_holds_candidate(delivery):
    result = _review([_receipt()], [delivery])
    assert not result["transfer_pairs"]
    assert (result["counts"]["unpaired_meritz"], result["counts"]["unpaired_toss"]) == (1, 1)


def test_duplicates_ambiguous_mappings_and_conflicting_identifier_withhold_pairs():
    receipt, delivery = _receipt(), _delivery()
    assert not _review([receipt, receipt], [delivery])["transfer_pairs"]
    assert not _review([receipt], [delivery, delivery])["transfer_pairs"]
    assert not _review([receipt], [delivery], symbols={**SYMBOLS, "TEST.OQ": "TEST"})["transfer_pairs"]
    assert not _review([receipt], [delivery, _delivery(transactionType="SECURITIES_TRANSFER_IN",
                                                       isinCode="US5949181045")])["transfer_pairs"]


def test_unknown_quantities_compete_without_establishing_equality():
    assert not _review([_receipt(), _receipt(if_tr_qty="")], [_delivery()])["transfer_pairs"]
    assert not _review([_receipt()], [_delivery(), _delivery(quantity=None)])["transfer_pairs"]
    assert not _review([_receipt()], [_delivery(quantity=None)])["transfer_pairs"]


def test_split_cancellation_or_duplicate_with_unknown_quantity_holds_entire_pair():
    rows = [_split("IN"), _split("OUT")]
    assert not _review(rows + [_split("IN", if_tr_qty="")], [])["split_pairs"]
    assert not _review(rows + [_split("OUT", cncl_yn="Y", smcd_name="액면분할출고취소")], [])["split_pairs"]
    assert not _review(rows + [_split("OUT", smcd_name="추가 분할 출고")], [])["split_pairs"]


def test_incomplete_source_coverage_withholds_pairing():
    result = _review([_receipt(), _split("IN"), _split("OUT")], [_delivery()], complete=False)
    assert result["status"] == "INCOMPLETE"
    assert not result["transfer_pairs"] and not result["split_pairs"]
    assert result["counts"]["unpaired_meritz"] == result["counts"]["unpaired_toss"] == 1
    assert result["counts"]["unpaired_split_rows"] == 2
