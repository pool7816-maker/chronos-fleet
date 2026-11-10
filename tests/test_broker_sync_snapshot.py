from copy import deepcopy
from datetime import datetime, timedelta
import json

import pytest

from broker_collection_plan import KST
from broker_collection_review import DETAIL_LIMIT
from broker_sync_snapshot import CONTRACT, build_account_snapshot


_AT = datetime(2026, 1, 8, 10, 23, tzinfo=KST)
_NOW = _AT + timedelta(hours=1)


def _resource(rows, *, run="a", account="b", evidence="c"):
    complete = {
        "status": "COMPLETE",
        "attempt_at": _AT.isoformat(),
        "stored_at": (_AT - timedelta(seconds=4)).isoformat(),
        "row_count": len(rows),
        "run_evidence": run * 64,
        "evidence_sha256": evidence * 64,
        "account_scope_sha256": account * 64,
    }
    return {"attempt": complete, "complete": {**complete, "rows": rows}}


def _review():
    holding = {"symbol": "QQQ", "currency": "USD", "quantity": "0.01234", "ignored": "PRIVATE"}
    return {
        "last_run_at": (_AT + timedelta(minutes=5)).isoformat(),
        "resources": {
            "meritz.holdings": _resource([holding]),
            "meritz.cash": _resource([{"currency": "USD", "balance": "-3", "estimated_balance": "10"}],
                                     evidence="d"),
            "toss.holdings": _resource([], account="e", evidence="e"),
            "toss.cash": _resource([{"currency": "KRW", "buying_power": "0"},
                                   {"currency": "USD", "buying_power": "0.5"}], account="e", evidence="f"),
        },
    }


def test_pairs_complete_account_observations_and_preserves_cash_definitions():
    view = build_account_snapshot(_review(), now=_NOW)
    assert view["contract"] == CONTRACT and view["status"] == "CURRENT"
    assert view["financial_import_allowed"] is False and view["settled_cash_certified"] is False
    meritz, toss = (view["accounts"][name] for name in ("meritz", "toss"))
    assert meritz["cohort_at"] == _AT.isoformat() and toss["status"] == "CURRENT"
    assert meritz["holdings"]["rows"] == [{"symbol": "QQQ", "currency": "USD", "quantity": "0.01234"}]
    assert meritz["cash"]["rows"] == [{"currency": "USD", "balance": "-3", "estimated_balance": "10"}]
    assert toss["holdings"]["rows"] == [] and toss["holdings"]["row_count"] == 0
    assert toss["cash"]["rows"] == [{"currency": "KRW", "buying_power": "0"},
                                   {"currency": "USD", "buying_power": "0.5"}]
    rendered = json.dumps(view)
    assert "PRIVATE" not in rendered and "sha256" not in rendered and "run_evidence" not in rendered


@pytest.mark.parametrize("status", ["PARTIAL", "FAILED"])
def test_failed_latest_never_returns_previous_amounts(status):
    review = _review()
    review["resources"]["meritz.cash"]["attempt"] = {"status": status}
    view = build_account_snapshot(review, now=_NOW)
    assert view["status"] == "PARTIAL"
    account = view["accounts"]["meritz"]
    assert account["status"] == "UNAVAILABLE"
    assert account["cash"]["status"] == "INCOMPLETE" and account["cash"]["rows"] is None
    assert account["holdings"]["status"] == "UNPAIRED" and account["holdings"]["rows"] is None


@pytest.mark.parametrize("field", ["run_evidence", "account_scope_sha256"])
def test_same_time_does_not_pair_different_evidence_runs_or_accounts(field):
    review = _review()
    cash = review["resources"]["meritz.cash"]
    for entry in cash.values():
        entry[field] = "f" * 64
    account = build_account_snapshot(review, now=_NOW)["accounts"]["meritz"]
    assert account["status"] == "UNAVAILABLE"
    for kind in ("holdings", "cash"):
        assert account[kind]["status"] == "INCONSISTENT" and account[kind]["rows"] is None


def test_latest_and_complete_response_must_be_the_same_bound_evidence():
    review = _review()
    review["resources"]["meritz.cash"]["complete"]["evidence_sha256"] = "a" * 64
    account = build_account_snapshot(review, now=_NOW)["accounts"]["meritz"]
    assert account["cash"]["status"] == "INCONSISTENT" and account["cash"]["rows"] is None
    assert account["holdings"]["status"] == "UNPAIRED"


def test_previous_day_becomes_stale_at_daily_collection_deadline():
    review = _review()
    before = _AT.replace(hour=10, minute=34) + timedelta(days=1)
    assert build_account_snapshot(review, now=before)["status"] == "CURRENT"
    view = build_account_snapshot(review, now=before + timedelta(minutes=1))
    assert view["status"] == "UNAVAILABLE"
    assert view["accounts"]["meritz"]["cash"]["status"] == "STALE"
    assert view["accounts"]["meritz"]["cash"]["rows"] is None


def test_never_treats_truncated_or_missing_data_as_empty_holdings():
    review = _review()
    holding = review["resources"]["meritz.holdings"]
    holding["complete"]["rows"] *= DETAIL_LIMIT
    for entry in holding.values():
        entry["row_count"] = DETAIL_LIMIT + 1
    del review["resources"]["toss.holdings"]
    view = build_account_snapshot(review, now=_NOW)
    assert view["status"] == "UNAVAILABLE"
    assert view["accounts"]["meritz"]["holdings"]["status"] == "TRUNCATED"
    assert view["accounts"]["toss"]["holdings"]["status"] == "MISSING"
    assert all(account["holdings"]["rows"] is None for account in view["accounts"].values())


def test_bad_cash_shape_and_future_receipt_are_rejected():
    review = _review()
    review["resources"]["toss.cash"]["complete"]["rows"][1]["currency"] = "KRW"
    view = build_account_snapshot(review, now=_NOW)
    assert view["accounts"]["toss"]["cash"]["status"] == "MALFORMED"
    bad = deepcopy(review)
    bad["last_run_at"] = (_NOW + timedelta(minutes=1)).isoformat()
    with pytest.raises(ValueError, match="ACCOUNT_SNAPSHOT_UNAVAILABLE"):
        build_account_snapshot(bad, now=_NOW)
