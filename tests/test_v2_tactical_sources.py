"""Declared SKEW evidence narrows research controls without production or IO."""
from copy import deepcopy
import socket
import sqlite3

import pytest

import v2_tactical_sources as tactical
import v2_source_account_stream as core
from research_observations import ResearchError, digest
from tests.test_v2_signal_replay import base_records, record
from tests.test_v2_source_account_stream import pair, long_pair
from tests.test_v2_account_stream import chunk


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("tactical declarations must remain offline")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)


def skew_record(on, value, **kwargs):
    result = record("VIX", on, value, **kwargs)
    result["series"] = "SKEW"
    return result


def source(values=(143, 143, 143, 143)):
    dates = ("2026-09-21", "2026-09-22", "2026-09-23", "2026-09-24")
    return {"contract": tactical.SOURCE, "data_kind": "SYNTHETIC", "sampling_model": tactical.SAMPLING,
            "state_initialization": tactical.INITIALIZATION, "quality_requirement": tactical.QUALITY,
            "records": [skew_record(on, value) for on, value in zip(dates, values)]}


def test_unknown_deadband_boundaries_and_missing_data_never_release_a_latch():
    declared = source((150, 155, 144, 143.999))
    state, effective = "UNKNOWN", []
    for on in ("2026-09-21", "2026-09-22", "2026-09-23", "2026-09-24"):
        r = tactical._review(declared, on + "T20:03:00+00:00", -.1, state)["payload"]
        effective.append(r["effective_state"])
        state = r["state"]
    assert effective == ["UNKNOWN", "ACTIVE", "ACTIVE", "INACTIVE"]
    missing = tactical._review(source(()), "2026-09-24T20:03:00+00:00", -.1, "ACTIVE")["payload"]
    assert missing["state"] == "ACTIVE" and missing["effective_state"] == "UNKNOWN"
    unavailable_mdd = tactical._review(source((155,)), "2026-09-21T20:03:00+00:00", None, "UNKNOWN")["payload"]
    assert unavailable_mdd["state"] == "ACTIVE" and unavailable_mdd["effective_state"] == "UNKNOWN"
    override = tactical._review(source((155,)), "2026-09-21T20:03:00+00:00", -.2, "ACTIVE")["payload"]
    assert override["state"] == override["effective_state"] == "INACTIVE" and override["override_level2"]


def test_available_at_and_late_revision_cannot_change_an_earlier_sample():
    declared = source((143,))
    revision = skew_record("2026-09-21", 155, vintage="revision", retrieved="2026-09-21T20:04:00+00:00")
    revision["released_at"] = "2026-09-21T20:03:30+00:00"
    declared["records"].append(revision)
    tactical._source(declared)
    early = tactical._review(declared, "2026-09-21T20:03:00+00:00", -.1, "UNKNOWN")
    assert early["payload"]["state"] == "INACTIVE"
    late = tactical._review(declared, "2026-09-21T20:05:00+00:00", -.1, early["payload"]["state"])
    assert late["payload"]["state"] == "ACTIVE"
    assert early["payload"]["selected_source"]["vintage"] == "synthetic-v1"
    declared["records"][-1]["value"] = 999
    assert tactical._review(declared, "2026-09-21T20:03:00+00:00", -.1, "UNKNOWN") == early


def test_active_controls_use_union_max_and_preserve_all_broader_restrictions(base_records):
    _, book = pair(base_records, count=1)
    frame = book["foundation"]["frames"][0]
    frame["signals"].update(blocked_buy_tickers=["RSSB"], contribution_park_fraction=.8,
                            risk_buys_blocked=True, data_ready=False, qld_cap_pct=10)
    before = deepcopy(frame)
    review = tactical._review(source((155,)), frame["decision_at"], -.1, "UNKNOWN")
    result = tactical.apply_review(frame, review)
    assert frame == before
    assert result["signals"]["blocked_buy_tickers"] == ["QLD", "RSSB"]
    assert result["signals"]["contribution_park_fraction"] == .8
    assert result["signals"]["risk_buys_blocked"] is True and result["signals"]["data_ready"] is False
    assert result["signals"]["qld_cap_pct"] == 10
    for key in set(frame["signals"]) - {"blocked_buy_tickers"}:
        assert result["signals"][key] == frame["signals"][key]
    for key in set(frame) - {"signals"}:
        assert result[key] == frame[key]


def test_inactive_is_exact_frame_noop_and_unknown_only_closes_readiness(base_records):
    _, book = pair(base_records, count=1)
    frame = book["foundation"]["frames"][0]
    inactive = tactical._review(source((143,)), frame["decision_at"], -.1, "UNKNOWN")
    assert tactical.apply_review(frame, inactive) == frame
    unknown = tactical._review(source((150,)), frame["decision_at"], -.1, "UNKNOWN")
    result = tactical.apply_review(frame, unknown)
    expected = deepcopy(frame)
    expected["signals"]["data_ready"] = False
    assert result == expected


@pytest.mark.parametrize("field,value", [
    ("blocked_buy_tickers", ["QLD", "QLD"]), ("contribution_park_fraction", -.1),
    ("contribution_park_fraction", 1.1), ("data_ready", 1),
])
def test_overlay_never_repairs_invalid_supplied_controls(base_records, field, value):
    _, book = pair(base_records, count=1)
    frame = book["foundation"]["frames"][0]
    frame["signals"][field] = value
    review = tactical._review(source((155,)), frame["decision_at"], -.1, "UNKNOWN")
    with pytest.raises(ResearchError):
        tactical.apply_review(frame, review)


@pytest.mark.parametrize("mode", sorted(tactical.bridge.MODES))
def test_inactive_stream_exactly_matches_existing_core_and_account_rows(base_records, mode):
    signals, book = pair(base_records, count=3)
    original = deepcopy((signals, book))
    expected = core.replay(signals, book, mode=mode, chunk_size=2)
    actual = tactical.replay(signals, book, source(), mode=mode, chunk_size=1)
    assert (signals, book) == original
    assert [{"signal": r["signal"], "account": r["account"]} for r in actual["rows"]] == expected["rows"]
    assert actual["result"]["payload"]["account_result"] == expected["result"]["payload"]["account_result"]
    assert actual["result"]["payload"]["derived_tactical_features"] == ["SKEW_BRAKE"]
    assert actual["result"]["payload"]["momentum_source_reconstruction"] == "NOT_IMPLEMENTED"
    assert all(actual["result"]["payload"][key] is False for key in tactical.FLAGS)


def test_declared_active_skew_reaches_existing_account_allocator_with_same_costs(base_records):
    signals, book = pair(base_records, count=1)
    book["foundation"]["frames"][0]["contribution_usd"] = 1000
    book["events"][0]["action"] = "CONTRIBUTION"
    before = deepcopy(book)
    inactive = tactical.replay(signals, book, source((143,)))["rows"][0]["account"]["payload"]
    active = tactical.replay(signals, book, source((155,)))["rows"][0]["account"]["payload"]
    assert any(a["ticker"] == "QLD" for a in inactive["plan"]["allocations"])
    assert all(a["ticker"] != "QLD" for a in active["plan"]["allocations"])
    assert active["plan"]["strategy_controls"]["forced_cash_usd"] == 500
    assert book == before


def test_chunk_checkpoint_resume_and_latch_carry_equal_single_chunk(base_records):
    signals, book = pair(base_records, count=4)
    declared = source((150, 155, 150, 143))
    expected = tactical.replay(signals, book, declared, chunk_size=4)
    assert tactical.replay(signals, book, declared, chunk_size=1) == expected
    assert tactical.replay(signals, book, declared, chunk_size=3) == expected
    checkpoint = tactical.begin(tactical.header_from_specs(signals, book, declared))
    first = tactical.advance(checkpoint, chunk(book, 0, 2), expected_checkpoint_sha256=checkpoint["sha256"])
    checkpoint = first["checkpoint"]
    assert checkpoint["payload"]["skew_state"] == "ACTIVE"
    saved = deepcopy(checkpoint)
    tail = tactical.advance(saved, chunk(book, 2, 4), expected_checkpoint_sha256=saved["sha256"])
    assert first["rows"] + tail["rows"] == expected["rows"]
    assert tactical.finish(tail["checkpoint"], expected_checkpoint_sha256=tail["checkpoint"]["sha256"]) == expected["result"]
    with pytest.raises(ResearchError, match="CHECKPOINT_CHANGED"):
        tactical.advance(saved, chunk(book, 2, 4), expected_checkpoint_sha256="0" * 64)
    changed = deepcopy(saved)
    changed["payload"]["skew_state"] = "INACTIVE"
    changed["sha256"] = digest(changed["payload"])
    with pytest.raises(ResearchError, match="CHECKPOINT_CHANGED"):
        tactical.advance(changed, chunk(book, 2, 4), expected_checkpoint_sha256=saved["sha256"])
    with pytest.raises(ResearchError, match="SEQUENCE"):
        tactical.advance(saved, chunk(book, 1, 2), expected_checkpoint_sha256=saved["sha256"])


def test_future_tactical_or_core_sources_leave_earlier_reviews_and_economics_unchanged(base_records):
    signals, book = pair(base_records, count=3)
    declared = source((155, 150, 143, 155))
    before = tactical.replay(signals, book, declared, chunk_size=1)
    declared["records"][-1]["value"] = 999
    for record in signals["records"]:
        if record["series"] == "QQQ_PRICE" and record["observation_date"] == "2026-09-28":
            record["value"] = 999
    after = tactical.replay(signals, book, declared, chunk_size=2)
    assert [r["signal"] for r in before["rows"]] == [r["signal"] for r in after["rows"]]
    assert [r["tactical"] for r in before["rows"]] == [r["tactical"] for r in after["rows"]]
    for a, b in zip(before["rows"], after["rows"]):
        assert {k: v for k, v in a["account"]["payload"].items() if k != "previous_sha256"} == {
            k: v for k, v in b["account"]["payload"].items() if k != "previous_sha256"}


@pytest.mark.parametrize("field,value,error", [
    ("series", "VIX", "SERIES_OR_UNIT"), ("unit", "PERCENT", "SERIES_OR_UNIT"),
    ("value", None, "NUMBER"), ("value", 0, "NUMBER"),
    ("retrieved_at", "2026-09-21T19:00:00+00:00", "CHRONOLOGY"),
    ("observed_at", "2026-09-21T19:59:00+00:00", "INCOMPLETE_SESSION"),
])
def test_malformed_or_unavailable_source_declarations_are_rejected(field, value, error):
    declared = source((155,))
    declared["records"][0][field] = value
    with pytest.raises(ResearchError, match=error):
        tactical._source(declared)


def test_ambiguous_vintages_sampling_and_kind_cannot_be_silently_changed(base_records):
    declared = source((155,))
    declared["records"].append(deepcopy(declared["records"][0]))
    with pytest.raises(ResearchError, match="AMBIGUOUS"):
        tactical._source(declared)
    declared = source((155,))
    declared["sampling_model"] = "ALL_SOURCE_EVENTS"
    with pytest.raises(ResearchError, match="CONTRACT"):
        tactical._source(declared)
    signals, book = pair(base_records, count=1)
    declared = source((155,))
    declared["data_kind"] = "PROVIDED_FROZEN_INPUTS"
    with pytest.raises(ResearchError, match="KIND_MISMATCH"):
        tactical.begin(tactical.header_from_specs(signals, book, declared))


def test_loaded_skew_rules_are_bound_in_addition_to_engine_source(base_records, monkeypatch):
    signals, book = pair(base_records, count=1)
    checkpoint = tactical.begin(tactical.header_from_specs(signals, book, source((155,))))
    monkeypatch.setitem(tactical.SKEW_BRAKE, "trigger", 999)
    with pytest.raises(ResearchError, match="RULES_CHANGED"):
        tactical.advance(checkpoint, chunk(book, 0, 1), expected_checkpoint_sha256=checkpoint["sha256"])


def test_501_frames_use_new_bounded_adapter_without_lifting_original_limits():
    signals, book = long_pair()
    declared = source(())
    checkpoint = tactical.begin(tactical.header_from_specs(signals, book, declared))
    for index in range(0, 501, 128):
        result = tactical.advance(checkpoint, chunk(book, index, index + 128), expected_checkpoint_sha256=checkpoint["sha256"])
        checkpoint = result["checkpoint"]
        assert all(r["tactical"]["payload"]["effective_state"] == "UNKNOWN" for r in result["rows"])
    result = tactical.finish(checkpoint, expected_checkpoint_sha256=checkpoint["sha256"])["payload"]
    assert result["frame_count"] == 501
    assert all(result[key] is False for key in tactical.FLAGS)
    with pytest.raises(ResearchError, match="DECISIONS"):
        tactical.signal.replay(signals)
