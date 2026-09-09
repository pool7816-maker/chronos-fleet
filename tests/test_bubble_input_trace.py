"""Actual input provenance, unchanged score arithmetic, no fabricated dates."""
from datetime import date
import hashlib
import json

import pytest

import database
from analyzers import bubble_zscore as bubble
from analyzers.bubble_inputs import read_bubble_inputs


@pytest.fixture
def fixed_day(monkeypatch):
    monkeypatch.setattr(bubble, "kst_today", lambda: date(2026, 9, 8))


def _save(values, day="2026-09-08", *, observation="2026-09-04", status="ok"):
    database.save_market_indicator_rows(
        [(day, key, value) for key, value in values.items()], run_id=f"fixture_{day}",
        retrieved_at=f"{day}T09:00:00+09:00", lineage={key: {
            "source": "fixture_source", "source_series": key,
            "observation_date": observation, "fetch_status": status,
            "derivation_version": "fixture_v1", "inputs_json": ["fixture_origin"],
        } for key in values})


VALUES = {"BUFFETT_INDICATOR": 205, "NDX_SPY_RATIO": 40,
          "ERP": 1.0, "RSP_SPY_RATIO": 0.28}


def test_stage_a_trace_matches_original_formula_and_used_rows(temp_db, fixed_day):
    _save(VALUES)
    expected = bubble.compute_bubble_score_stage_a()
    traced = bubble.judge_bubble_layer1(include_lineage=True)
    assert traced["composite"] == expected["composite"]
    assert traced["components"] == expected["components"]
    lineage = traced["lineage"]
    assert lineage["observation_date"] == "2026-09-04"
    assert lineage["fetch_status"] == "ok"
    payload = lineage["inputs_json"]
    assert set(payload["series"]) == set(VALUES)
    assert payload["series"]["ERP"][0]["run_id"] == "fixture_2026-09-08"
    assert payload["series"]["ERP"][0]["upstream_inputs_json"]
    digest = payload.pop("input_hash")
    assert digest == hashlib.sha256(json.dumps(payload, ensure_ascii=False,
        sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def test_default_rule_result_does_not_copy_full_history_into_advisor(temp_db, fixed_day):
    _save(VALUES)
    result = bubble.judge_bubble_layer1()
    assert "lineage" not in result
    assert result["lineage_summary"]["input_hash"]
    assert result["lineage_summary"]["fetch_status"] == "ok"


@pytest.mark.parametrize("missing", ["metadata", "observation", "status"])
def test_missing_upstream_evidence_is_not_promoted_to_complete(temp_db, fixed_day, missing):
    _save(VALUES)
    with temp_db.conn() as con:
        if missing == "metadata":
            con.execute("DELETE FROM indicator_meta WHERE keyword='ERP'")
        elif missing == "observation":
            con.execute("UPDATE indicator_meta SET observation_date=NULL WHERE keyword='ERP'")
        else:
            con.execute("UPDATE indicator_meta SET fetch_status='degraded' WHERE keyword='ERP'")
    result = bubble.judge_bubble_layer1(include_lineage=True)
    assert result["lineage"]["fetch_status"] == "degraded"
    assert result["lineage_summary"]["issues"]
    if missing != "status":
        assert result["lineage"]["observation_date"] is None


def test_trace_is_frozen_before_later_database_update(temp_db, fixed_day):
    _save(VALUES)
    old = bubble.judge_bubble_layer1(include_lineage=True)
    _save({"ERP": 3.0})
    new = bubble.judge_bubble_layer1(include_lineage=True)
    assert old["lineage"]["inputs_json"]["series"]["ERP"][0]["value"] == 1.0
    assert old["lineage_summary"]["input_hash"] != new["lineage_summary"]["input_hash"]
    assert old["composite"] != new["composite"]


def test_future_materialization_is_excluded_from_trace_and_score(temp_db, fixed_day):
    _save(VALUES)
    expected = bubble.judge_bubble_layer1()
    temp_db.add_indicator("ERP", 999, "2099-01-01")
    actual = bubble.judge_bubble_layer1()
    assert actual == expected


def test_trace_query_is_read_only_and_single_snapshot(temp_db, fixed_day):
    _save(VALUES)
    queries = []
    with temp_db.conn() as con:
        con.set_trace_callback(queries.append)
        result = read_bubble_inputs("2026-09-08", con)
    assert result["ERP"][0]["value"] == 1.0
    assert len(queries) == 1
    assert queries[0].strip().startswith("SELECT")


def test_real_trace_reaches_atomic_indicator_metadata(temp_db, fixed_day, monkeypatch):
    from analyzers import period_analytics
    _save(VALUES)
    monkeypatch.setattr(period_analytics, "kst_today", lambda: date(2026, 9, 8))
    monkeypatch.setattr(period_analytics, "get_quadrant_snapshot", lambda **kw: {
        "growth": 0.1, "inflation": 0.2, "quadrant": "test", "phase_primary": "test"})
    monkeypatch.setattr(database, "save_period_snapshot", lambda *a: True)
    expected = bubble.judge_bubble_layer1(include_lineage=True)
    saved = period_analytics.generate_daily_snapshot(
        "2026-09-08", verbose=False, run_id="derived_fixture")
    assert saved["bubble_lineage_status"] == "ok"
    with temp_db.conn() as con:
        row = con.execute("""SELECT m.value,i.observation_date,i.inputs_json
            FROM market_indicators m JOIN indicator_meta i USING(date,keyword)
            WHERE keyword='BUBBLE_Z'""").fetchone()
    assert row[0] == expected["composite"]
    assert row[1] == "2026-09-04"
    assert json.loads(row[2]) == expected["lineage"]["inputs_json"]


def test_stage_b_records_exact_month_end_window_without_changing_arithmetic(temp_db, fixed_day):
    for index in range(75):
        month_index = 2020 * 12 + 5 + index
        year, month_zero = divmod(month_index, 12)
        day = f"{year:04d}-{month_zero + 1:02d}-20"
        values = {"BUFFETT_INDICATOR": 170 + index * 0.4 + (index % 3),
                  "NDX_SPY_RATIO": 30 + index * 0.05 + (index % 5),
                  "ERP": 1 + (index % 4) * 0.2,
                  "RSP_SPY_3M_CHANGE": (index % 7) - 3.0}
        _save(values, day, observation=day)
    expected = bubble.compute_bubble_score_stage_b()
    result = bubble.judge_bubble_layer1(include_lineage=True)
    assert result["stage"] == "B"
    assert result["composite"] == expected["composite"]
    series = result["lineage"]["inputs_json"]["series"]
    assert all(len(rows) == 70 for rows in series.values())
    assert result["lineage"]["observation_date"] == "2026-08-20"
    assert result["lineage"]["fetch_status"] == "ok"
    # A missing historical date degrades evidence without pretending that the
    # current endpoint is the oldest date in the 70-month lookback.
    with temp_db.conn() as con:
        con.execute("UPDATE indicator_meta SET observation_date=NULL WHERE date='2021-01-20'")
    degraded = bubble.judge_bubble_layer1(include_lineage=True)
    assert degraded["composite"] == expected["composite"]
    assert degraded["lineage"]["fetch_status"] == "degraded"
    assert degraded["lineage"]["observation_date"] == "2026-08-20"
