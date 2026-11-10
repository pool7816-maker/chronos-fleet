"""Read-only historical broker recheck with verified synthetic source shapes."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json

import pytest

from broker_collection_plan import HISTORY_DATE_BASIS
from broker_collection_sources import fetch_window
import broker_historical_recheck as recheck
from broker_history_projection import project_meritz, project_toss
from broker_rollforward_merge import merge_windows
from broker_rollforward_store import _json
from broker_collection_state import _hash
from run_broker_collection import account_scope_pin, source_scope_pin


TOSS = "toss.transactions"
MERITZ = "meritz.overseas_orders"
DAY = "2026-10-25"
NEXT_DAY = "2026-10-26"
SAVED_THROUGH = "2026-11-07"
ACCOUNT = "900014321024"
CREDENTIAL_PIN = "c" * 64
OLD_REFERENCE = "a" * 64
OLD_AT = datetime(2026, 11, 8, 1, tzinfo=timezone.utc)
PLAN_AT = datetime(2026, 11, 10, 1, tzinfo=timezone.utc)
STARTED = PLAN_AT + timedelta(minutes=1)
READ_AT = PLAN_AT + timedelta(minutes=2)
FINISHED = PLAN_AT + timedelta(minutes=3)
CHECKED = PLAN_AT + timedelta(minutes=4)


def _transaction(**changes):
    return {
        "transactionType": "BUY", "marketCountry": "US", "currency": "USD", "symbol": "ABC",
        "assetClass": "STOCK", "isinCode": None, "settled": True, "settlementDate": DAY,
        "transactionTime": None, "quantity": "1.00", "filledPrice": "10.50", "amount": "10.500",
        "netAmount": "10.500", "commission": "0", "tax": "0", "exchangeRate": None,
        "isCancellation": False, **changes,
    }


def _order(**changes):
    return {
        "oder_date": DAY.replace("-", ""), "oder_no": 7, "orgl_oder_no": 0, "iscd": "ABC.OQ",
        "seln_byov_clcd": "2", "oder_rctf_cncl_cls_code": "0", "oder_dqty": "2.000",
        "cntg_dqty": "1.00", "cntg_crnc_prc": "10.50", "cntg_camt": "10.500", "cntg_no": 12,
        "crcd": "USD", "oder_exec_ymdh": DAY + " 23:30:00", "cntg_ymdh": DAY + " 23:30:01",
        **changes,
    }


@pytest.fixture
def installed(monkeypatch):
    scopes = {
        TOSS: {"resource": TOSS, "account_scope_sha256": account_scope_pin(
            "toss", CREDENTIAL_PIN, account_seq=ACCOUNT), "source_sha256": source_scope_pin(TOSS)},
        MERITZ: {"resource": MERITZ, "account_scope_sha256": account_scope_pin(
            "meritz", CREDENTIAL_PIN), "source_sha256": source_scope_pin(MERITZ)},
    }
    symbols = {"ABC.OQ": "ABC"}
    config = {"from_day": DAY, "baseline_through": SAVED_THROUGH}
    pointer = _json({"generation": "rollforward-" + "a" * 32 + ".json.gz",
                     "config_sha256": _hash(_json(config)), "sha256": "f" * 64})
    generation = {"meritz_symbols": symbols}

    def set_rows(*, toss=(), meritz=(), include_next_day=True, observed_at=OLD_AT):
        final = SAVED_THROUGH if include_next_day else DAY
        projected = {
            TOSS: project_toss(list(toss), [], source_pin=OLD_REFERENCE),
            MERITZ: project_meritz([], list(meritz), symbols, source_pin=OLD_REFERENCE),
        }
        windows = [{
            "scope": scope, "date_basis": HISTORY_DATE_BASIS[resource], "status": "COMPLETE",
            "from_day": DAY, "to_day": final, "observed_at": observed_at.isoformat(),
            "evidence_ref": OLD_REFERENCE, "manifest_sha256": "b" * 64, "rows": projected[resource],
        } for resource, scope in scopes.items()]
        generation["merged"] = merge_windows(
            windows, expected_scopes=list(scopes.values()), from_day=DAY, to_day=SAVED_THROUGH)
        return generation

    set_rows(toss=[_transaction()])
    monkeypatch.setattr(recheck, "_baseline", lambda: (config, generation, pointer, CREDENTIAL_PIN, scopes))
    return set_rows


def _plan(resource=TOSS, *, first=DAY, last=DAY):
    plan, _, context = recheck.make_plan(resource, first, last, now=PLAN_AT)
    return plan, context


def _evidence(plan, rows, *, more=False, account=ACCOUNT, started=STARTED, finished=FINISHED):
    planned = plan["window"]
    is_toss = planned["scope"]["resource"] == TOSS
    if is_toss:
        data = {"result": {"transactions": rows, "hasNext": more, "nextCursor": "next" if more else None}}
    else:
        data = {"data": rows, "rsp_cd": "5766", "tr_cont": "0"}
    response = {"data": data, "headers": {}, "http_status": 200, "read_at": READ_AT.isoformat()}

    def offline_source(path, params, *, headers=None):
        assert path == ("/api/v1/transactions" if is_toss else "/trading/v1/overseas/orders/history")
        return response

    # Use the real provider parser and simulate the historical adapter's reply.
    transport_window = {**planned, "mode": "OVERLAP", "previous_checkpoint_sha256": "d" * 64}
    reply = fetch_window(transport_window, call=offline_source, account_seq=account if is_toss else None,
                         max_pages=1)
    return {"contract": "chronos.broker_historical_evidence.v1", "plan": deepcopy(plan),
            "started_at": started.isoformat(), "finished_at": finished.isoformat(),
            "source_reply": {**reply, "window": deepcopy(planned)}}


def _compare(plan, context, evidence):
    return recheck.compare(plan, context, evidence, evidence_sha256=_hash(_json(evidence)), now=CHECKED)


def test_changed_and_cancelled_rows_report_counts_without_touching_selected_history(installed):
    generation = installed(toss=[_transaction(), _transaction()])
    before = deepcopy(generation)
    plan, context = _plan(last=NEXT_DAY)
    evidence = _evidence(plan, [_transaction(quantity="2", isCancellation=True)])
    result = _compare(plan, context, evidence)

    assert result["status"] == "REVIEW_REQUIRED" and result["financial_import_allowed"] is False
    changed, still_empty = result["days"]
    assert changed["day"] == DAY and changed["status"] == "CHANGED_REVIEW"
    assert (changed["previous_count"], changed["current_count"], changed["added_count"],
            changed["removed_count"]) == (2, 1, 1, 2)
    assert changed["before"]["evidence_ref"] == OLD_REFERENCE
    assert changed["after"]["evidence_ref"] != OLD_REFERENCE
    assert still_empty["day"] == NEXT_DAY and still_empty["current_count"] == 0
    assert generation == before
    assert _compare(plan, context, evidence) == result
    summary = json.dumps(result)
    assert ACCOUNT not in summary and '"ABC"' not in summary


def test_exact_numeric_equivalence_and_reordering_keep_duplicate_multiplicity(installed):
    other = _transaction(quantity="3", filledPrice="1.0", amount="3.00", netAmount="3.00")
    installed(toss=[_transaction(), other, _transaction()])
    plan, context = _plan()
    evidence = _evidence(plan, [other, _transaction(quantity="1.000", filledPrice="10.5"), _transaction()])
    result = _compare(plan, context, evidence)

    assert result["status"] == "NO_PROJECTED_CHANGES"
    [day] = result["days"]
    assert (day["previous_count"], day["current_count"], day["added_count"], day["removed_count"]) == (3, 3, 0, 0)


def test_verified_empty_differs_from_partial_evidence(installed):
    plan, context = _plan()
    empty = _compare(plan, context, _evidence(plan, []))
    [day] = empty["days"]
    assert empty["status"] == "REVIEW_REQUIRED" and day["status"] == "BECAME_EMPTY_REVIEW"
    assert (day["previous_count"], day["current_count"], day["removed_count"]) == (1, 0, 1)

    partial = _compare(plan, context, _evidence(plan, [_transaction()], more=True))
    [day] = partial["days"]
    assert partial["status"] == "SOURCE_INCOMPLETE"
    assert day["previous_count"] == 1 and day["current_count"] is None


def test_meritz_source_correction_is_visible_when_projected_rows_match(installed):
    installed(meritz=[_order()])
    plan, context = _plan(MERITZ)
    evidence = _evidence(plan, [_order(oder_rctf_cncl_cls_code="1", orgl_oder_no=4)])
    result = _compare(plan, context, evidence)

    assert result["status"] == "REVIEW_REQUIRED"
    [day] = result["days"]
    assert day["raw_correction_count"] == 1 and day["raw_cancellation_count"] == 0
    assert (day["added_count"], day["removed_count"]) == (0, 0)


@pytest.mark.parametrize("resource,first,last", [
    (TOSS, DAY, "2026-11-02"),
    (TOSS, "2026-11-03", "2026-11-03"),
    (TOSS, "2026-11-10", "2026-11-10"),
    (TOSS, "2026-10-24", DAY),
    (TOSS, NEXT_DAY, DAY),
    ("toss.holdings", DAY, DAY),
])
def test_plan_rejects_outside_old_covered_range_or_unavailable_resource(installed, resource, first, last):
    with pytest.raises(ValueError):
        _plan(resource, first=first, last=last)


def test_plan_requires_complete_baseline_for_every_requested_day(installed):
    installed(toss=[_transaction()], include_next_day=False)
    with pytest.raises(ValueError):
        _plan(last=NEXT_DAY)


@pytest.mark.parametrize("mismatch", ["account", "basis", "source_window", "pointer", "clock", "future"])
def test_misbound_or_non_independent_evidence_is_rejected(installed, mismatch):
    plan, context = _plan()
    evidence = _evidence(plan, [_transaction()], account="9" if mismatch == "account" else ACCOUNT)
    if mismatch == "basis":
        evidence["source_reply"]["result"]["summary"]["date_basis"] = "ORDER_DATE"
    elif mismatch == "source_window":
        evidence["source_reply"]["window"]["to_day"] = NEXT_DAY
    elif mismatch == "pointer":
        evidence["plan"]["base_pointer_sha256"] = "e" * 64
    elif mismatch == "clock":
        evidence["started_at"] = OLD_AT.isoformat()
    elif mismatch == "future":
        evidence["finished_at"] = (CHECKED + timedelta(seconds=1)).isoformat()
    with pytest.raises(ValueError):
        _compare(plan, context, evidence)


def test_details_are_opt_in_and_bounded_without_provider_identifiers(installed):
    installed(toss=[_transaction()] * 26)
    plan, context = _plan()
    evidence = _evidence(plan, [_transaction(quantity="2.00", amount="21.00")] * 26)
    [summary] = _compare(plan, context, evidence)["days"]
    assert "added" not in summary and "removed" not in summary
    [detail] = recheck.compare(plan, context, evidence, evidence_sha256=_hash(_json(evidence)),
                               now=CHECKED, details=True)["days"]
    assert detail["added_count"] == detail["removed_count"] == 26
    assert len(detail["added"]) == len(detail["removed"]) == 25
    assert detail["details_truncated"] is True
    assert detail["added"][0]["ticker"] == "ABC" and detail["added"][0]["quantity"] == "2.00"
    raw = json.dumps(detail)
    assert ACCOUNT not in raw and "transactionTime" not in raw


def test_new_evidence_cannot_reuse_the_baseline_evidence_reference(installed):
    plan, context = _plan()
    evidence = _evidence(plan, [_transaction()])
    with pytest.raises(ValueError, match="EVIDENCE_NOT_INDEPENDENT"):
        recheck.compare(plan, context, evidence, evidence_sha256=OLD_REFERENCE, now=CHECKED)
