from copy import deepcopy
import sqlite3
import pytest
from analyzers import account_ledger_review as review
from legacy_cash_rules import RECONSTRUCTED_BUY_MEMO


def row(rid, ticker="CASH", action="SELL", memo="[REBAL]", group=None, leg=None):
    return [rid, "2026-10-01", ticker, action, 1., 100. if ticker != "CASH" else 1., 130000., group, leg, memo]


def test_mutual_pair_is_only_a_proposal_and_does_not_publish_memo():
    rows = [row(1), row(2, "QQQ", "BUY", "private asset", leg="ASSET")]
    original = deepcopy(rows)
    result = review.review(rows, "2026-10-02")
    assert result["proposals"][0]["pair_state"] == "UNIQUE_MUTUAL_CANDIDATE"
    assert result["proposals"][0]["candidate_asset_rows"] == [2]
    assert rows == original and not result["normalization_authorized"] and not result["db_writes"]
    assert "private asset" not in str(result)
    assert result["economic_match_summary"]["opposite_direction_only"] == 1


def test_same_direction_funding_hint_does_not_make_unknown_cash_an_external_flow():
    result = review.review([row(1, action="BUY", memo="입금 매수"), row(2, "QQQ", "BUY", "asset", leg="ASSET")], "2026-10-02")
    p = result["proposals"][0]
    assert p["hint"] == "UNKNOWN" and p["same_direction_asset_count"] == 1
    assert p["pair_state"] == "NO_PAIR_EVIDENCE" and not result["normalization_authorized"]


def test_reconstructed_funding_declaration_is_not_external_deposit_evidence():
    result = review.review([row(1, action="BUY", memo=RECONSTRUCTED_BUY_MEMO),
                            row(2, action="BUY", memo=RECONSTRUCTED_BUY_MEMO, leg="EXTERNAL_CASH")], "2026-10-02")
    assert result["proposals"][0]["hint"] == "DERIVED_BUY_FUNDING_MARKER"
    assert result["reconstructed_cash_marker_rows"] == 2
    assert result["reconstructed_marker_on_explicit_external_rows"] == 1
    assert not result["normalization_authorized"]


@pytest.mark.parametrize("memo,hint", [("[현금] 입금", "EXTERNAL_MARKER"),
    ("[현금] [REBAL]", "CONFLICTING_MARKERS"), ("[자동현금동기화]", "INTERNAL_AUTO_MARKER"),
    ("[REPLACE]", "INTERNAL_MARKER"), ("입금인지 알 수 없는 원문", "UNKNOWN")])
def test_legacy_markers_are_candidates_not_assigned_roles(memo, hint):
    p = review.review([row(1, memo=memo)], "2026-10-02")["proposals"][0]
    assert p["hint"] == hint and p["state"] == "REVIEW_REQUIRED"


def test_many_to_one_one_to_many_and_existing_group_do_not_become_unique():
    assets = [row(10, "QQQ", "BUY", "asset", leg="ASSET")]
    result = review.review([row(1), row(2)] + assets, "2026-10-02")
    assert all(p["pair_state"] == "AMBIGUOUS_CANDIDATES" for p in result["proposals"])
    result = review.review([row(1)] + assets + [row(11, "SPY", "BUY", "asset", leg="ASSET")], "2026-10-02")
    assert result["proposals"][0]["pair_state"] == "AMBIGUOUS_CANDIDATES"
    result = review.review([row(1, group="old")] + assets, "2026-10-02")
    assert result["proposals"][0]["pair_state"] == "EXISTING_GROUP_UNREVIEWED"


def test_canonical_pair_cannot_be_reused_or_same_direction_matched():
    rows = [row(1), row(2, "QQQ", "BUY", "asset", group="g", leg="ASSET"), row(3, group="g", leg="AUTO_CASH")]
    assert review.review(rows, "2026-10-02")["proposals"][0]["candidate_asset_rows"] == []
    rows = [row(1), row(2, "QQQ", "SELL", "asset", leg="ASSET")]
    assert review.review(rows, "2026-10-02")["proposals"][0]["candidate_asset_rows"] == []


def test_preview_bound_unknown_amount_and_future_rows_are_explicit():
    assets = [row(i, "QQQ", "BUY", "asset", leg="ASSET") for i in range(2, 32)]
    result = review.review([row(1)] + assets, "2026-10-02")["proposals"][0]
    assert result["candidate_asset_row_count"] == 30 and len(result["candidate_asset_rows"]) == 20
    assert result["candidate_preview_truncated"]
    unknown = row(1); unknown[6] = None
    assert review.review([unknown] + assets, "2026-10-02")["proposals"][0]["pair_state"] == "NO_PAIR_EVIDENCE"
    assert review.review([row(1)], "2026-09-30")["unclassified_cash_rows"] == 0


def test_capture_borrows_ro_transaction_and_limits_without_running_migration(monkeypatch):
    with sqlite3.connect(":memory:") as con:
        con.execute("CREATE TABLE trades(date,ticker,action,quantity,price,amount_krw,trade_group_id,leg_type,memo)")
        with pytest.raises(review.LedgerReviewError, match="OWNER_TRANSACTION"):
            review.capture(con)
        con.execute("INSERT INTO trades VALUES(?,?,?,?,?,?,?,?,?)", row(1)[1:])
        before = con.total_changes
        assert review.capture(con) == [row(1)]
        assert con.total_changes == before and con.in_transaction
        monkeypatch.setattr(review, "MAX_BYTES", 1)
        with pytest.raises(review.LedgerReviewError, match="SOURCE_LIMIT"):
            review.capture(con)


def test_bad_ids_and_contract_fail_closed():
    with pytest.raises(review.LedgerReviewError, match="ROW_ID"):
        review.review([row(1), row(1)], "2026-10-02")
    bad = row(1); bad[-1] = {"not": "text"}
    with pytest.raises(review.LedgerReviewError, match="CONTRACT"):
        review.review([bad], "2026-10-02")
    bad = row(1); bad[1] = "invalid"
    assert review.review([bad], "2026-10-02")["invalid_row_ids"] == [1]
