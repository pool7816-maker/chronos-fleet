"""Prove whole-day precedence, preservation, and incremental source binding."""
from copy import deepcopy
import json

import pytest

from broker_collection_plan import HISTORY_DATE_BASIS
from broker_rollforward_merge import RollforwardMergeError, merge_windows


START, END = "2026-11-03", "2026-11-06"
TX = "toss.transactions"
FX = "toss.fx"
ORDER = "meritz.overseas_orders"


def scope(resource):
    return {"resource": resource, "account_scope_sha256": "a" * 64, "source_sha256": "b" * 64}


def trade(day=START, price="12.000", ref="1", **fields):
    return {"provider": "toss", "day_candidates": [day], "kind": "TRADE", "ticker": "QQQ",
            "quantity": "1", "unit_price": price, "cancellation": False, "evidence_ref": ref * 64, **fields}


def window(resource=TX, *, time="01:00:00", ref="c", rows=None, status="COMPLETE", lo=START, hi=START):
    return {"scope": scope(resource), "date_basis": HISTORY_DATE_BASIS[resource],
            "from_day": lo, "to_day": hi, "status": status, "observed_at": f"2026-11-07T{time}+09:00",
            "evidence_ref": ref * 64, "manifest_sha256": "e" * 64,
            "rows": [] if rows is None else rows}


def merge(windows, *, resources=(TX,), previous=None, to_day=END):
    return merge_windows(windows, expected_scopes=[scope(resource) for resource in resources],
                         from_day=START, to_day=to_day, previous=previous)


def test_identical_real_trades_survive_overlap_and_exact_numeric_equivalence():
    before = window(rows=[trade(ref="1"), trade(ref="2")])
    after_rows = [trade(price="12.0", ref="3"), trade(price="12.00", ref="4")]
    after = window(time="01:10:00", ref="d", rows=after_rows)
    merged = merge([after, before, after])
    assert merged["changes"] == []
    selected = merged["days"][0]["selected"]
    assert selected["rows"] == after_rows and selected["evidence_ref"] == "d" * 64
    assert len(selected["rows"]) == 2
    selected["rows"][0]["ticker"] = "LOCAL"
    assert after_rows[0]["ticker"] == "QQQ"


def test_reordered_rows_keep_current_order_without_reporting_a_change():
    rows = [trade(ref="1", price="1.000"), trade(ref="2", price="2.000")]
    after = [trade(ref="3", price="2"), trade(ref="4", price="1")]
    result = merge([window(rows=rows), window(time="01:10:00", ref="d", rows=after)])
    assert result["days"][0]["selected"]["rows"] == after and result["changes"] == []


def test_count_reduction_and_now_empty_keep_both_source_pins_and_do_not_erase_other_days():
    unchanged_day = "2026-11-04"
    initial = window(rows=[trade(ref="1"), trade(ref="2"), trade(unchanged_day, ref="3")], hi=unchanged_day)
    correction = window(time="01:10:00", ref="d", rows=[trade(ref="4", cancellation=True)])
    empty = window(time="01:20:00", ref="f")
    result = merge([initial, correction, empty])
    changed, emptied = result["changes"]
    assert (changed["previous_count"], changed["current_count"], changed["removed_count"], changed["added_count"]) == (2, 1, 2, 1)
    assert changed["before"]["evidence_ref"] == "c" * 64 and changed["after"]["evidence_ref"] == "d" * 64
    assert emptied["status"] == "BECAME_EMPTY_REVIEW" and emptied["removed_count"] == 1
    assert emptied["after"]["evidence_ref"] == "f" * 64
    assert result["days"][0]["selected"]["rows"] == []
    assert result["days"][1]["selected"]["rows"] == [trade(unchanged_day, ref="3")]


def test_partial_and_failed_attempts_preserve_last_good_day_and_distinguish_missing_from_empty():
    observed_empty = "2026-11-04"
    failed_only = "2026-11-05"
    result = merge([window(rows=[trade()], hi=observed_empty),
                    window(time="01:10:00", ref="d", status="PARTIAL", hi=observed_empty),
                    window(time="01:20:00", ref="f", status="FAILED", lo=failed_only, hi=failed_only)])
    first, empty, missing = result["days"]
    assert first["selected"]["rows"] == [trade()] and first["latest_attempt"]["status"] == "PARTIAL"
    assert empty["selected"]["rows"] == [] and empty["latest_attempt"]["status"] == "PARTIAL"
    assert missing["selected"] is None and missing["latest_attempt"]["status"] == "FAILED"
    assert result["changes"] == []


def test_same_day_transaction_fx_and_orders_are_three_independent_sources():
    fx = {"provider": "toss", "date_basis": HISTORY_DATE_BASIS[FX], "day": START,
          "direction": "EXCHANGE_IN", "amount_fx": "10", "currency": "USD"}
    order = {"provider": "meritz", "day_candidates": [START, END], "kind": "ORDER", "ticker": "QQQ"}
    result = merge([window(TX, rows=[trade()]), window(FX, rows=[fx]), window(ORDER, rows=[order])],
                   resources=(TX, FX, ORDER))
    assert {row["resource"]: row["selected"]["rows"] for row in result["days"]} == {
        TX: [trade()], FX: [fx], ORDER: [order],
    }


def test_incremental_json_extension_matches_full_replay_and_preserves_prior_change():
    before = window(rows=[trade(), trade(ref="2")])
    changed = window(time="01:10:00", ref="d", rows=[trade(ref="3")])
    attempt = window(time="01:20:00", ref="e", status="FAILED")
    new = window(time="01:30:00", ref="f", rows=[trade("2026-11-07", ref="4")],
                 lo="2026-11-07", hi="2026-11-07")
    first = json.loads(json.dumps(merge([before, changed, attempt])))
    incremental = merge([before, attempt, new], previous=first, to_day="2026-11-07")
    assert incremental == merge([before, changed, attempt, new], to_day="2026-11-07")
    assert len(incremental["changes"]) == 1
    assert incremental["days"][0]["latest_attempt"]["status"] == "FAILED"


@pytest.mark.parametrize("override,reason", [
    ({"scope": {**scope(TX), "account_scope_sha256": "f" * 64}}, "ROLLFORWARD_SCOPE_INVALID"),
    ({"date_basis": "ORDER_DATE"}, "ROLLFORWARD_SCOPE_INVALID"),
    ({"rows": [trade(day=END)]}, "ROLLFORWARD_ROW_OUTSIDE_WINDOW"),
    ({"rows": [{**trade(), "provider": "meritz"}]}, "ROLLFORWARD_ROW_SCOPE"),
    ({"rows": [trade()], "status": "PARTIAL"}, "ROLLFORWARD_WINDOW_INVALID"),
    ({"rows": [trade()], "row_count": 2}, "ROLLFORWARD_ROW_COUNT"),
])
def test_misbound_source_fails_closed(override, reason):
    with pytest.raises(RollforwardMergeError, match=reason):
        merge([{**window(), **override}])


def test_conflicting_same_clock_and_invalid_previous_are_rejected():
    before = window(rows=[trade()])
    conflict = window(ref="d", rows=[trade(price="13")])
    with pytest.raises(RollforwardMergeError, match="ROLLFORWARD_WINDOW_CONFLICT"):
        merge([before, conflict])
    previous = deepcopy(merge([before]))
    previous["days"][0]["latest_attempt"]["evidence_ref"] = "f" * 64
    with pytest.raises(RollforwardMergeError, match="ROLLFORWARD_PREVIOUS_INVALID"):
        merge([], previous=previous)


def test_previous_change_limit_is_explicit_and_retains_newest(monkeypatch):
    monkeypatch.setattr("broker_rollforward_merge.MAX_CHANGES", 1)
    result = merge([window(rows=[trade()]), window(time="01:10:00", ref="d", rows=[trade(price="13")]),
                    window(time="01:20:00", ref="f")])
    assert result["changes_truncated"] is True
    assert len(result["changes"]) == 1 and result["changes"][0]["status"] == "BECAME_EMPTY_REVIEW"
    assert merge([], previous=result)["changes_truncated"] is True
