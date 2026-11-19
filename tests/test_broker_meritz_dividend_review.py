"""Dividend review preserves unknown currency/links and never writes ledger rows."""

import json

import pytest

import broker_meritz_dividend_review as review
import broker_meritz_native_history as source
from broker_history_projection import project_meritz
from platform_api_core import readonly_snapshot
from tests.test_broker_meritz_history import transaction


DAY = "2026-11-18"
SYMBOLS = {"TEST.OQ": "TEST"}


def _row(**changes):
    return transaction(**{"tr_date": "20261118", "iscd": "TEST.OQ", **changes})


def _predecessor(**changes):
    return _row(**{"tran_srno": 10, "smcd": "112050", "smcd_name": "슈퍼365-USDRP매수",
                   "kor_isnm": "USDRP", "frcr_tfam_nwrm": "100", **changes})


def _dividend(**changes):
    return _row(**{"tran_srno": 11, "smcd": "223010", "smcd_name": "배당금", "io_cls_code": "1",
                   "frcr_tr_amt": "10", "frcr_tfam_nwrm": "108", **changes})


def _tax(**changes):
    return _row(**{"tran_srno": 12, "rcpy_srno": 11, "smcd": "223080",
                   "smcd_name": "배당세금출금(원화)", "intx": "2", "rstx": "1", "tr_amt": "0", **changes})


def _review(rows):
    with readonly_snapshot() as snapshot:
        return review.build_review({DAY: rows}, SYMBOLS, snapshot.connection, through_day=DAY)


def _legacy(temp_db, *, day=DAY, memo="[배당] TEST 기존 입력"):
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO trades(date,ticker,action,quantity,price,memo,leg_type) "
            "VALUES (?, 'CASH','BUY',8,1,?,'DIVIDEND')", (day, memo),
        )


def test_existing_day_and_balance_delta_overlap_preserves_unknown_usd_net(temp_db):
    _legacy(temp_db)
    data = _review([_predecessor(), _dividend()])
    row, = data["dividends"]
    assert row["ledger_match"] == "EXISTING_OVERLAP"
    assert row["observed_foreign_amount"] == "10" and row["foreign_balance_delta"] == "8"
    assert row["confirmed_net_usd"] is None and data["counts"]["confirmed_usd_net"] == 0
    assert temp_db.count("trades") == 1
    assert "tran_srno" not in json.dumps(data)


def test_explicit_usd_and_adjacent_confirmed_usd_balance_proves_net_only(temp_db):
    data = _review([_predecessor(), _dividend(crcd="USD"), _tax(crcd="KRW")])
    row, = data["dividends"]
    tax, = data["withholding"]
    assert row["confirmed_net_usd"] == "8" and row["ledger_match"] == "SOURCE_ONLY"
    assert row["withholding_match"] == tax["link_status"] == "LINK_CONFIRMED"
    assert tax["reported_krw_tax"] == "3" and tax["tax_currency"] == "KRW"
    assert temp_db.count("trades") == 0


@pytest.mark.parametrize("prior,payout", [
    (_predecessor(tran_srno=9), _dividend(crcd="USD")),
    (_predecessor(crcd="EUR"), _dividend(crcd="USD")),
    (_predecessor(kor_isnm="RP", smcd="083060"), _dividend(crcd="USD")),
    (_predecessor(frcr_tfam_nwrm="NaN"), _dividend(crcd="USD")),
    (_predecessor(), _dividend(crcd="USD", cncl_yn="Y")),
    (_predecessor(), _dividend(crcd="USD", frcr_tfam_nwrm="112")),
])
def test_gap_currency_conflict_unknown_balance_or_cancellation_withholds_net(temp_db, prior, payout):
    assert _review([prior, payout])["dividends"][0]["confirmed_net_usd"] is None


def test_same_day_tax_amount_does_not_establish_currency_or_original_link(temp_db):
    data = _review([_predecessor(), _dividend(), _tax(rcpy_srno=0)])
    tax, = data["withholding"]
    assert tax["reported_tax_fields_total"] == "3"
    assert tax["reported_krw_tax"] is tax["tax_currency"] is None
    assert tax["link_status"] == "LINK_UNVERIFIED" and data["counts"]["confirmed_tax_link"] == 0


def test_referenced_cancellation_holds_original_dividend_and_tax_link(temp_db):
    data = _review([
        _predecessor(), _dividend(crcd="USD"), _tax(crcd="KRW"),
        _dividend(tran_srno=13, rcpy_srno=11, cncl_yn="Y", io_cls_code="2"),
    ])
    assert all(row["confirmed_net_usd"] is None for row in data["dividends"])
    assert data["withholding"][0]["link_status"] == "LINK_UNVERIFIED"
    assert temp_db.count("trades") == 0


@pytest.mark.parametrize("reference,original_status", [(12, "CANCELLED"), (0, "LINK_UNVERIFIED")])
def test_tax_cancellation_excludes_link_from_active_count(temp_db, reference, original_status):
    data = _review([
        _predecessor(), _dividend(crcd="USD"), _tax(crcd="KRW"),
        _tax(tran_srno=13, rcpy_srno=reference, cncl_yn="Y", io_cls_code="1"),
    ])
    assert [row["link_status"] for row in data["withholding"]] == [original_status, "CANCELLED"]
    assert data["counts"]["confirmed_tax_link"] == 0
    assert data["dividends"][0]["withholding_match"] == "NO_LINK_OBSERVED"
    assert data["dividends"][0]["confirmed_net_usd"] == "8"


def test_same_instrument_nearby_legacy_and_duplicate_native_id_cannot_be_exact(temp_db):
    _legacy(temp_db, day="2026-11-17")
    assert _review([_predecessor(), _dividend()])["dividends"][0]["ledger_match"] == "POSSIBLE_OVERLAP"
    data = _review([_predecessor(), _dividend(), _dividend(), _tax()])
    assert all(row["ledger_match"] == "UNCONFIRMED" for row in data["dividends"])
    assert data["withholding"][0]["link_status"] == "LINK_UNVERIFIED"


def test_review_reads_existing_owner_snapshot_and_missing_sources_are_not_zero(monkeypatch, temp_db):
    def native_days(*, event_kinds):
        assert event_kinds == {"DIVIDEND", "TAX"}
        return {DAY: [_predecessor(), _dividend()]}, SYMBOLS, DAY, 2
    monkeypatch.setattr(source, "load_native_days", native_days)
    with readonly_snapshot():
        data = review.load_review()
    assert data["status"] == "READY" and data["counts"]["missing_native_days"] == 2

    def unavailable(**_):
        raise ValueError("protected data unavailable")
    monkeypatch.setattr(source, "load_native_days", unavailable)
    data = review.load_review()
    assert data["status"] == "UNAVAILABLE" and data["counts"] is None


@pytest.fixture
def publication(monkeypatch, tmp_path):
    rows = [_predecessor(), _dividend()]
    evidence_pin, manifest_pin = "e" * 64, "a" * 64
    published = {"manifest_sha256": manifest_pin, "evidence_ref": evidence_pin,
                 "rows": project_meritz(rows, [], SYMBOLS, source_pin=evidence_pin)}
    resources = ("meritz.transactions", "meritz.overseas_orders")
    pin = source.account_scope_pin("meritz", "b" * 64)
    scopes = [{"resource": r, "account_scope_sha256": pin, "source_sha256": source.source_scope_pin(r)}
              for r in resources]
    config = {"from_day": DAY, "baseline_through": DAY, "seed_sha256": "c" * 64,
              "archives": {"meritz_history": {"account_scope_sha256": pin}}}
    cell = {"resource": "meritz.transactions", "day": DAY, "selected": published,
            "latest_attempt": {"status": "COMPLETE", "manifest_sha256": manifest_pin, "evidence_ref": evidence_pin}}
    generation = {"published_at": "2026-11-19T00:00:00+00:00", "collection_pointer_sha256": None,
                  "meritz_symbols": SYMBOLS, "merged": {"to_day": DAY, "scopes": scopes, "days": [cell]}}
    monkeypatch.setattr(source.state, "_root", lambda path, **_: path)
    monkeypatch.setattr(source.state, "_read_pointer", lambda _: None)
    monkeypatch.setattr(source.state, "_load_seed", lambda *a: ("b" * 64, [{"scope": s} for s in scopes]))
    monkeypatch.setattr(source, "_folder", lambda *_: (tmp_path, manifest_pin))
    monkeypatch.setattr(source, "load_published", lambda **_: (config, generation, True))

    def archive(*_, native_transactions):
        native_transactions[evidence_pin] = rows
    monkeypatch.setattr(source, "_meritz_history", archive)
    return cell, rows


def test_native_replay_must_match_published_rows_and_latest_complete_attempt(publication, tmp_path):
    from datetime import datetime, timezone
    cell, rows = publication
    params = {"state_root": tmp_path, "now": datetime(2026, 11, 19, 2, tzinfo=timezone.utc)}
    assert source.load_native_days(event_kinds={"RP"}, **params) == ({DAY: rows}, SYMBOLS, DAY, 0)
    assert source.load_native_days(event_kinds={"TRANSFER"}, **params) == ({}, SYMBOLS, DAY, 0)
    params["event_kinds"] = {"DIVIDEND", "TAX"}
    assert source.load_native_days(**params) == ({DAY: rows}, SYMBOLS, DAY, 0)
    cell["latest_attempt"]["status"] = "PARTIAL"
    assert source.load_native_days(**params) == ({}, SYMBOLS, DAY, 1)
    cell["latest_attempt"]["status"] = "COMPLETE"
    cell["selected"]["rows"][-1]["amount"] = "999"
    with pytest.raises(ValueError, match="PUBLISHED_ROWS"):
        source.load_native_days(**params)


def test_old_projection_can_omit_direction_but_cannot_change_known_direction(publication, tmp_path):
    from datetime import datetime, timezone
    cell, rows = publication
    params = {"state_root": tmp_path, "now": datetime(2026, 11, 19, 2, tzinfo=timezone.utc),
              "event_kinds": {"DIVIDEND", "TAX"}}
    cached = cell["selected"]["rows"]
    for row in cached:
        row.pop("source_flow")
    assert source.load_native_days(**params) == ({DAY: rows}, SYMBOLS, DAY, 0)
    cached[-1]["source_flow"] = "OUT"
    with pytest.raises(ValueError, match="PUBLISHED_ROWS"):
        source.load_native_days(**params)
