"""Synthetic review fixtures; web reference is never an automated-source proof."""
from copy import deepcopy

import pytest

from aaii_source_review import review_reference, rounded_spread_check


@pytest.fixture
def rows():
    return [{"week_ending": "2026-01-14", "publication_date": "2026-01-15",
             "bullish": "30.0", "neutral": "20.0", "bearish": "50.0"},
            {"week_ending": "2026-01-07", "publication_date": "2026-01-08",
             "bullish": "40.0", "neutral": "30.0", "bearish": "30.0"}]


def manual(**kwargs):
    return {"recorded_date": "2026-01-15", "value": -20.03,
            "observation_date": None, "provenance_state": "UNVERIFIED_LEGACY", **kwargs}


def test_rounding_bound_never_certifies_exact_equality():
    check = rounded_spread_check(-20.03, "30.0", "50.0")
    assert check["component_rounding_bound"] == 0.1 and check["within_rounding_bound"]
    assert check["manual_minus_display"] == -0.03 and not check["exact_parity_certified"]
    assert not rounded_spread_check(-20.11, "30.0", "50.0")["within_rounding_bound"]
    assert not rounded_spread_check(-20, "30.0", "50.0")["exact_parity_certified"]


@pytest.mark.parametrize('value', [float('nan'), float('inf'), None, True, 101, '30'])
def test_invalid_manual_values_cannot_enter_rounding_check(value):
    with pytest.raises(ValueError):
        rounded_spread_check(value, '30.0', '50.0')


def test_record_date_coincidence_is_not_a_period_mapping(rows):
    out = review_reference(rows, [manual()], [{"status": 403, "ok": False}], as_of="2026-01-20")
    comparison = out["manual_comparisons"][0]
    assert comparison["period_basis"] == "PUBLICATION_DATE_COINCIDENCE_ONLY"
    assert comparison["declared_observation_date"] is None
    assert comparison["numeric_reference"]["within_rounding_bound"]
    assert out["status"] == "BLOCKED_SOURCE_ACCESS" and not out["automatic_transition_allowed"]
    assert "MANUAL_PERIOD_UNVERIFIED" in out["unresolved"]
    assert all(r["publication_at"] is None for r in out["reference_rows"])


def test_declared_period_is_still_not_verified_original_precision(rows):
    item = manual(observation_date='2026-01-14', provenance_state='USER_DECLARED_NOT_SOURCE_VERIFIED')
    out = review_reference(rows, [item], [{"status": 200, "ok": True}], as_of="2026-01-20")
    assert out['manual_comparisons'][0]['period_basis'] == 'USER_DECLARED_PERIOD'
    assert out['access']['captured_samples'] == 1 and not out['automatic_transition_allowed']
    assert 'ORIGINAL_PRECISION_UNVERIFIED' in out['unresolved'] and 'NATURAL_RELEASE_COMPARISON_PENDING' in out['unresolved']
    assert not out['canonical_write']


def test_no_manual_period_match_and_absent_baseline_are_explicit(rows):
    out = review_reference(rows, [manual(recorded_date='2025-12-01')], [], as_of='2026-01-20')
    assert out['manual_comparisons'][0]['numeric_reference'] is None
    assert out['manual_comparisons'][0]['period_basis'] == 'UNVERIFIED'
    assert 'MANUAL_PERIOD_UNVERIFIED' in review_reference(rows, [], [], as_of='2026-01-20')['unresolved']


def test_changed_manual_evidence_does_not_count_as_a_declared_period(rows):
    item = manual(observation_date='2026-01-14', provenance_state='CURRENT_ROW_CHANGED')
    out = review_reference(rows, [item], [], as_of='2026-01-20')
    assert out['manual_comparisons'][0]['period_basis'] != 'USER_DECLARED_PERIOD'
    assert 'MANUAL_PERIOD_UNVERIFIED' in out['unresolved']


@pytest.mark.parametrize('change', ['duplicate', 'future', 'bad_sum', 'publication_before_period', 'timestamp_injection'])
def test_reference_drift_and_date_errors_fail_closed(rows, change):
    rows = deepcopy(rows)
    if change == 'duplicate': rows[1]['week_ending'] = rows[0]['week_ending']
    elif change == 'future': rows[0]['week_ending'] = '2026-02-01'
    elif change == 'bad_sum': rows[0]['neutral'] = '10.0'
    elif change == 'publication_before_period': rows[0]['publication_date'] = '2026-01-01'
    else: rows[0]['publication_at'] = '2026-01-15T00:00:00-05:00'
    with pytest.raises(ValueError):
        review_reference(rows, [], [], as_of='2026-01-20')


@pytest.mark.parametrize('probe', [{'status': True}, {'status': 999}, {'status': '403'}])
def test_invalid_access_evidence_is_rejected(rows, probe):
    with pytest.raises(ValueError):
        review_reference(rows, [], [probe], as_of='2026-01-20')
