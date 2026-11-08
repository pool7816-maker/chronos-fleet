from copy import deepcopy
from datetime import datetime, timezone

import pytest

from broker_collection_plan import (
    CHECKPOINT,
    COMPLETION,
    HISTORY_DATE_BASIS,
    KST,
    MAX_WINDOW_DAYS,
    MAX_WINDOWS_PER_RUN,
    BrokerCollectionPlanError,
    advance_checkpoint,
    build_plan,
)
from research_observations import digest


NOW = datetime(2026, 11, 7, 15, 30, tzinfo=timezone.utc)
EVIDENCE = "e" * 64
SEED_EVIDENCE = "b" * 64


def _scope(resource="meritz.transactions", account="a", source="c"):
    return {"resource": resource, "account_scope_sha256": account * 64, "source_sha256": source * 64}


def _seed(scope=None, *, start="2021-11-08", last="2026-11-06"):
    return {
        "contract": CHECKPOINT,
        "scope": _scope() if scope is None else scope,
        "coverage_start": start,
        "last_covered_day": last,
        "evidence_sha256": SEED_EVIDENCE,
        "previous_checkpoint_sha256": None,
        "plan_sha256": None,
        "completion_sha256": None,
    }


def _request(scope=None, *, checkpoint=None):
    return {
        "scope": scope if scope is not None else checkpoint["scope"],
        "checkpoint": checkpoint,
        "expected_checkpoint_sha256": None if checkpoint is None else digest(checkpoint),
    }


def _receipt(plan, window=None, **overrides):
    if window is None:
        window = plan["windows"][0]
    result = {key: deepcopy(window[key]) for key in (
        "scope", "date_basis", "from_day", "to_day", "previous_checkpoint_sha256"
    )}
    result.update(contract=COMPLETION, status="COMPLETE", evidence_sha256=EVIDENCE,
                  completed_at=NOW.isoformat(), plan_sha256=digest(plan))
    result.update(overrides)
    return result


def _advance(checkpoint, plan, completion, **overrides):
    pins = {
        "expected_checkpoint_sha256": digest(checkpoint),
        "expected_plan_sha256": digest(plan),
        "expected_completion_sha256": digest(completion),
    }
    pins.update(overrides)
    return advance_checkpoint(checkpoint, plan=plan, completion=completion, **pins)


def test_uses_kst_previous_day_and_keeps_seven_day_overlap_with_new_day():
    checkpoint = _seed()
    plan = build_plan([_request(checkpoint=checkpoint)], now=NOW)
    assert plan["planned_at"] == "2026-11-08T00:30:00+09:00"
    assert plan["windows"] == [{
        "scope": checkpoint["scope"],
        "mode": "CATCH_UP",
        "date_basis": "BROKER_TRANSACTION_DATE",
        "from_day": "2026-10-31",
        "to_day": "2026-11-07",
        "previous_checkpoint_sha256": digest(checkpoint),
    }]


def test_oldest_gap_first_then_overlap_then_snapshot_with_run_cap():
    ancient = _seed(_scope("toss.fx"), last="2025-12-31")
    recent = _seed(_scope("meritz.fx"), last="2026-10-13")
    overlap = _seed(_scope("toss.transactions"), last="2026-11-07")
    snapshot = _scope("meritz.cash")
    requests = [_request(snapshot)] + [_request(checkpoint=item) for item in (recent, overlap, ancient)]
    plan = build_plan(requests, now=NOW, max_windows=3)
    assert plan == build_plan(list(reversed(requests)), now=NOW, max_windows=3)
    assert [row["scope"]["resource"] for row in plan["windows"]] == [
        "toss.fx", "meritz.fx", "toss.transactions",
    ]
    first, second, third = plan["windows"]
    assert (first["from_day"], first["to_day"]) == ("2026-01-01", "2026-01-31")
    assert first["date_basis"] == "KST_SETTLEMENT_DATE"
    assert (second["from_day"], second["to_day"]) == ("2026-10-08", "2026-11-07")
    assert (third["mode"], third["from_day"], third["to_day"]) == (
        "OVERLAP", "2026-11-01", "2026-11-07",
    )
    assert plan["blocked"] == [{"scope": snapshot, "reason": "RUN_WINDOW_LIMIT"}]


def test_scheduled_window_rechecks_recent_dates_without_sacrificing_new_dates():
    for last, first in (("2026-11-06", "2026-11-01"), ("2026-10-31", "2026-11-01"),
                        ("2026-10-30", "2026-10-31")):
        checkpoint = _seed(last=last)
        plan = build_plan([_request(checkpoint=checkpoint)], now=NOW, max_window_days=7)
        window = plan["windows"][0]
        assert window["from_day"] == first
        next_checkpoint = _advance(checkpoint, plan, _receipt(plan))
        assert next_checkpoint["last_covered_day"] == window["to_day"]


def test_followup_only_queries_selected_advancing_history():
    recent = _seed(_scope("toss.transactions"), last="2026-11-07")
    gap = _seed(_scope("meritz.fx"), last="2026-10-13")
    requests = [_request(_scope("toss.cash")), _request(checkpoint=recent), _request(checkpoint=gap)]
    plan = build_plan(requests, now=NOW, max_window_days=7, catchup_scopes=frozenset({digest(gap["scope"])}))
    assert [row["scope"]["resource"] for row in plan["windows"]] == ["meritz.fx"]
    assert {row["reason"] for row in plan["blocked"]} == {"FOLLOWUP_NOT_SELECTED"}
    assert _advance(gap, plan, _receipt(plan))["last_covered_day"] == "2026-10-20"
    with pytest.raises(BrokerCollectionPlanError, match="FOLLOWUP_SCOPE"):
        build_plan(requests, now=NOW, catchup_scopes=frozenset({digest(recent["scope"])}))


def test_unverified_scope_waits_for_seed_and_snapshots_have_no_range():
    resources = ("meritz.transactions", "meritz.fx", "meritz.overseas_orders",
                 "toss.transactions", "toss.fx", "meritz.holdings", "meritz.cash",
                 "toss.holdings", "toss.cash")
    requests = [_request(_scope(name)) for name in resources]
    plan = build_plan(requests, now=NOW)
    assert {row["scope"]["resource"] for row in plan["blocked"]} == set(HISTORY_DATE_BASIS)
    assert all(row["reason"] == "SEED_REQUIRED" for row in plan["blocked"])
    assert len(plan["windows"]) == 4
    assert all(row["mode"] == "SNAPSHOT" and row["from_day"] is None
               and row["to_day"] is None and row["date_basis"] is None
               and row["previous_checkpoint_sha256"] is None for row in plan["windows"])
    assert all(request["checkpoint"] is None for request in requests)


def test_explicit_empty_seed_starts_at_approved_anchor_and_waits_for_same_day():
    empty = _seed(start="2022-03-05", last=None)
    plan = build_plan([_request(checkpoint=empty)], now=NOW, max_window_days=1)
    assert plan["windows"][0]["from_day"] == plan["windows"][0]["to_day"] == "2022-03-05"
    first = _advance(empty, plan, _receipt(plan))
    next_plan = build_plan([_request(checkpoint=first)], now=NOW, max_window_days=1)
    assert next_plan["windows"][0]["from_day"] == "2022-03-06"

    opened = _seed(start="2026-11-08", last=None)
    plan = build_plan([_request(checkpoint=opened)], now=NOW)
    assert plan["windows"] == []
    assert plan["blocked"] == [{"scope": opened["scope"], "reason": "NO_CLOSED_DAY"}]


def test_overlap_never_goes_before_approved_floor():
    checkpoint = _seed(start="2026-11-05", last="2026-11-06")
    plan = build_plan([_request(checkpoint=checkpoint)], now=NOW)
    assert plan["windows"][0]["from_day"] == "2026-11-05"


@pytest.mark.parametrize("status", ["PARTIAL", "FAILED"])
def test_noncomplete_read_preserves_entire_checkpoint(status):
    checkpoint = _seed()
    original = deepcopy(checkpoint)
    plan = build_plan([_request(checkpoint=checkpoint)], now=NOW)
    result = _advance(checkpoint, plan, _receipt(plan, status=status))
    assert result == checkpoint == original
    assert result is not checkpoint


def test_completed_overlap_does_not_rewrite_checkpoint():
    checkpoint = _seed(last="2026-11-07")
    plan = build_plan([_request(checkpoint=checkpoint)], now=NOW)
    assert _advance(checkpoint, plan, _receipt(plan)) == checkpoint


def test_verified_full_window_creates_lineage_and_old_result_cannot_advance_again():
    checkpoint = _seed()
    plan = build_plan([_request(checkpoint=checkpoint)], now=NOW)
    receipt = _receipt(plan)
    advanced = _advance(checkpoint, plan, receipt)
    assert advanced == {
        **checkpoint,
        "last_covered_day": "2026-11-07",
        "evidence_sha256": EVIDENCE,
        "previous_checkpoint_sha256": digest(checkpoint),
        "plan_sha256": digest(plan),
        "completion_sha256": digest(receipt),
    }
    assert checkpoint["last_covered_day"] == "2026-11-06"
    with pytest.raises(BrokerCollectionPlanError, match="COMPLETION_BINDING"):
        _advance(advanced, plan, receipt)


def test_completed_resource_only_advances_its_own_scope():
    orders = _seed(_scope("meritz.overseas_orders"))
    fx = _seed(_scope("meritz.fx"))
    plan = build_plan([_request(checkpoint=orders), _request(checkpoint=fx)], now=NOW)
    order_window = next(row for row in plan["windows"] if row["scope"] == orders["scope"])
    assert order_window["date_basis"] == "ORDER_DATE"
    receipt = _receipt(plan, order_window)
    assert _advance(orders, plan, receipt)["last_covered_day"] == "2026-11-07"
    with pytest.raises(BrokerCollectionPlanError, match="COMPLETION_BINDING"):
        _advance(fx, plan, receipt)


@pytest.mark.parametrize("field,value,error", [
    ("from_day", "2026-11-01", "COMPLETION_WINDOW"),
    ("to_day", "2026-11-08", "COMPLETION_WINDOW"),
    ("date_basis", "ORDER_DATE", "COMPLETION_WINDOW"),
    ("previous_checkpoint_sha256", "f" * 64, "COMPLETION_BINDING"),
    ("plan_sha256", "f" * 64, "COMPLETION_BINDING"),
    ("completed_at", "2026-11-07T15:29:59+00:00", "COMPLETION_CLOCK"),
    ("evidence_sha256", None, "SHA_REQUIRED"),
])
def test_completion_must_bind_to_actual_window_and_pins(field, value, error):
    checkpoint = _seed()
    plan = build_plan([_request(checkpoint=checkpoint)], now=NOW)
    with pytest.raises(BrokerCollectionPlanError, match=error):
        _advance(checkpoint, plan, _receipt(plan, **{field: value}))


def test_recomputed_plan_pin_cannot_make_a_gap_a_valid_window():
    checkpoint = _seed(last="2026-09-01")
    plan = build_plan([_request(checkpoint=checkpoint)], now=NOW)
    plan["windows"][0].update(from_day="2026-11-01", to_day="2026-11-07")
    with pytest.raises(BrokerCollectionPlanError, match="COMPLETION_WINDOW"):
        _advance(checkpoint, plan, _receipt(plan))


@pytest.mark.parametrize("changed_pin", [
    "expected_checkpoint_sha256", "expected_plan_sha256", "expected_completion_sha256",
])
def test_external_pins_are_checked(changed_pin):
    checkpoint = _seed()
    plan = build_plan([_request(checkpoint=checkpoint)], now=NOW)
    pins = {
        "expected_checkpoint_sha256": digest(checkpoint),
        "expected_plan_sha256": digest(plan),
        "expected_completion_sha256": digest(_receipt(plan)),
    }
    if changed_pin == "expected_checkpoint_sha256":
        completion = _receipt(plan, previous_checkpoint_sha256="f" * 64)
        pins["expected_completion_sha256"] = digest(completion)
    elif changed_pin == "expected_plan_sha256":
        completion = _receipt(plan, plan_sha256="f" * 64)
        pins["expected_completion_sha256"] = digest(completion)
    else:
        completion = _receipt(plan)
    pins[changed_pin] = "f" * 64
    with pytest.raises(BrokerCollectionPlanError, match="PIN_MISMATCH"):
        _advance(checkpoint, plan, completion, **pins)


def test_source_version_and_account_cannot_reuse_a_prior_checkpoint():
    checkpoint = _seed()
    for other in (_scope(account="d"), _scope(source="f"), _scope("meritz.fx")):
        with pytest.raises(BrokerCollectionPlanError, match="CHECKPOINT_SCOPE"):
            build_plan([_request(other, checkpoint=checkpoint)], now=NOW)
    with pytest.raises(BrokerCollectionPlanError, match="DUPLICATE_SCOPE"):
        build_plan([_request(checkpoint=checkpoint), _request(_scope(source="f"))], now=NOW)


@pytest.mark.parametrize("item,clock,error", [
    (_request(checkpoint=_seed(start="2026-02-29")), NOW, "DATE"),
    (_request(checkpoint=_seed(last="2026-11-08")), NOW, "CHECKPOINT_COVERAGE"),
    (_request(checkpoint=_seed(start="2026-11-09", last=None)), NOW, "CHECKPOINT_COVERAGE"),
    (_request(checkpoint=_seed()), NOW.replace(tzinfo=None), "CLOCK"),
    (_request(checkpoint=_seed()), datetime(1, 1, 1, tzinfo=KST), "CLOCK"),
    (_request(_scope("meritz.holdings"), checkpoint=_seed()), NOW, "SNAPSHOT_CHECKPOINT"),
])
def test_invalid_dates_clocks_or_scope_fail_closed(item, clock, error):
    with pytest.raises(BrokerCollectionPlanError, match=error):
        build_plan([item], now=clock)


@pytest.mark.parametrize("kwargs", [
    {"max_windows": MAX_WINDOWS_PER_RUN + 1},
    {"max_window_days": MAX_WINDOW_DAYS + 1},
    {"max_windows": True},
    {"max_window_days": 0},
])
def test_limits_are_bounded(kwargs):
    with pytest.raises(BrokerCollectionPlanError, match="LIMIT"):
        build_plan([_request(checkpoint=_seed())], now=NOW, **kwargs)
