"""Offline source conditions keep adjusted-production/holdings claims separate."""
from copy import deepcopy
from datetime import date, timedelta
import socket
import sqlite3

import pytest

from analyzers.execution_lineage import _is_xnys_session
from research_observations import ResearchError, digest
import v2_trend_defense_sources as trend
import v2_tactical_sources as skew
from tests.test_v2_account_stream import chunk
from tests.test_v2_signal_replay import base_records, record
from tests.test_v2_source_account_stream import pair, long_pair
from tests.test_v2_tactical_sources import source as skew_source


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("declared trend research must remain offline")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)


def prices(values=None):
    sessions, on = [], date(2026, 1, 1)
    while on <= date(2026, 9, 21):
        if _is_xnys_session(on):
            sessions.append(on)
        on += timedelta(days=1)
    values = list(range(1, 121)) if values is None else values
    return [record("QQQ_PRICE", on.isoformat(), value) for on, value in zip(sessions[-len(values):], values)]


def first_review(values):
    return trend._review(prices(values), "2026-09-21T20:03:00+00:00")


def falling_pair(records, count=3):
    signal, book = pair(records, count=count)
    for r in signal["records"]:
        if r["series"] == "QQQ_PRICE":
            r["value"] = 100 if r["observation_date"] in {"2026-09-21", "2026-09-22", "2026-09-23"} else 110
    return signal, book


def test_120_session_conditions_both_tiers_rounding_equality_and_normal():
    assert first_review(list(range(1, 121)))["payload"]["state"] == "NORMAL"
    one = first_review([80] * 60 + [110] * 59 + [100])["payload"]
    assert one["state"] == "CUTLOSS_1" and one["sma"]["60"]["broken"] and not one["sma"]["120"]["broken"]
    assert first_review([110] * 119 + [100])["payload"]["state"] == "CUTLOSS_2"
    # The declared comparator mirrors the rounded-SMA convention, not a
    # claim that adjusted Yahoo observations equal these raw prices.
    assert first_review([100] * 120)["payload"]["state"] == "CUTLOSS_2"
    rounded = first_review([100.004] * 119 + [100.002])["payload"]
    assert rounded["sma"]["120"]["mean"] > 100.002
    assert rounded["sma"]["120"]["rounded_2dp"] == 100
    assert rounded["state"] == "NORMAL"


def test_incomplete_missing_or_gapped_history_never_fabricates_release():
    short = trend._review(prices([110] * 119), "2026-09-21T20:03:00+00:00", "CUTLOSS_1")["payload"]
    assert short["state"] == "CUTLOSS_1" and short["effective_state"] == "UNKNOWN"
    assert short["sma"]["120"]["mean"] is None
    records = prices([110] * 121)
    del records[50]
    gap = trend._review(records, "2026-09-21T20:03:00+00:00", "CUTLOSS_2")["payload"]
    assert gap["window_observations"] == 120 and "QQQ_PRICE:SESSION_GAP" in gap["quality_issues"]
    assert gap["state"] == "CUTLOSS_2" and gap["effective_state"] == "UNKNOWN"
    stale = trend._review(prices()[:-1], "2026-09-21T20:03:00+00:00", "NORMAL")["payload"]
    assert "QQQ_PRICE:NOT_LAST_COMPLETED_SESSION" in stale["quality_issues"]


def test_late_release_and_retrieval_vintage_only_change_after_available_time():
    records = prices([110] * 119 + [100])
    revised = deepcopy(records[-1])
    revised.update(value=200, vintage="later-revision", released_at="2026-09-21T20:04:00+00:00",
                   retrieved_at="2026-09-21T20:05:00+00:00")
    records.append(revised)
    before = trend._review(records, "2026-09-21T20:03:00+00:00")
    after = trend._review(records, "2026-09-21T20:06:00+00:00", before["payload"]["state"])
    assert before["payload"]["state"] == "CUTLOSS_2" and after["payload"]["state"] == "NORMAL"
    assert before["payload"]["latest_source"]["vintage"] == "synthetic-v1"
    assert after["payload"]["latest_source"]["vintage"] == "later-revision"
    records[-1]["value"] = 300
    assert trend._review(records, "2026-09-21T20:03:00+00:00") == before


@pytest.mark.parametrize("values,expected", [([80] * 60 + [110] * 59 + [100], 25), ([110] * 119 + [100], 15)])
def test_source_condition_caps_are_canonical_and_holdings_independent(base_records, values, expected):
    _, book = pair(base_records, count=1)
    frame = book["foundation"]["frames"][0]
    before = deepcopy(frame)
    result = trend.apply_review(frame, first_review(values))
    assert result["signals"]["qld_cap_pct"] == expected
    assert result["signals"]["blocked_buy_tickers"] == ["QLD"]
    assert frame == before
    # No source-condition helper reads or invents a current QLD weight or a
    # production peacetime/guarded no-cut threshold.
    assert "current_qld" not in first_review(values)["payload"]


def test_min_union_preserve_stronger_caps_zero_and_skew_restrictions(base_records):
    _, book = pair(base_records, count=1)
    frame = book["foundation"]["frames"][0]
    frame["signals"].update(qld_cap_pct=10, blocked_buy_tickers=["RSSB"], contribution_park_fraction=.8,
                            risk_buys_blocked=True, data_ready=False)
    review = first_review([110] * 119 + [100])
    result = trend.apply_review(frame, review)
    assert result["signals"] == {**frame["signals"], "blocked_buy_tickers": ["QLD", "RSSB"]}
    frame["signals"]["qld_cap_pct"] = 0
    assert trend.apply_review(frame, review)["signals"]["qld_cap_pct"] == 0
    for field, bad in (("qld_cap_pct", -.1), ("qld_cap_pct", 101), ("data_ready", 1),
                       ("blocked_buy_tickers", ["QLD", "QLD"])):
        invalid = deepcopy(frame)
        invalid["signals"][field] = bad
        with pytest.raises(ResearchError):
            trend.apply_review(invalid, review)


def test_normal_is_exact_noop_and_unknown_only_closes_existing_gate(base_records):
    _, book = pair(base_records, count=1)
    frame = book["foundation"]["frames"][0]
    assert trend.apply_review(frame, first_review(list(range(1, 121)))) == frame
    unknown = trend._review([], frame["decision_at"], "CUTLOSS_1")
    assert trend.apply_review(frame, unknown) == {**frame, "signals": {**frame["signals"], "data_ready": False}}


@pytest.mark.parametrize("mode", sorted(skew.bridge.MODES))
def test_normal_composition_matches_original_six_core_skew_account_rows(base_records, mode):
    signal, book = pair(base_records, count=3)
    before = deepcopy((signal, book))
    declared = skew_source()
    old = skew.replay(signal, book, declared, mode=mode, chunk_size=2)
    new = trend.replay(signal, book, declared, mode=mode, chunk_size=1)
    assert [{k: v for k, v in row.items() if k != "trend"} for row in new["rows"]] == old["rows"]
    assert new["result"]["payload"]["tactical_result"] == old["result"]
    assert (signal, book) == before
    assert all(new["result"]["payload"][flag] is False for flag in trend.FLAGS)
    assert new["result"]["payload"]["hourglass_source_reconstruction"].startswith("NOT_IMPLEMENTED")


def test_cutloss_composes_with_active_skew_and_existing_costed_account_allocator(base_records):
    signal, book = falling_pair(base_records, count=1)
    book["foundation"]["frames"][0]["contribution_usd"] = 1000
    book["events"][0]["action"] = "CONTRIBUTION"
    original = deepcopy(book)
    output = trend.replay(signal, book, skew_source((155,)), mode="RUNTIME_CORE")
    row = output["rows"][0]
    assert row["trend"]["payload"]["state"] == "CUTLOSS_2"
    assert row["tactical"]["payload"]["effective_state"] == "ACTIVE"
    assert row["account"]["payload"]["plan"]["strategy_controls"]["forced_cash_usd"] == 500
    assert all(item["ticker"] != "QLD" for item in row["account"]["payload"]["plan"]["allocations"])
    # Flat pre-decision QQQ prices cannot initialize the methodology's
    # separate SMA120 persistence latch. Trend evidence must not lift it.
    persistence = trend.replay(signal, book, skew_source((155,)), mode="METHODOLOGY_PERSISTENCE")["rows"][0]
    assert not persistence["signal"]["payload"]["methodology_reference"]["fully_initialized"]
    assert persistence["account"]["payload"]["plan"]["state"] == "BLOCKED_DATA"
    assert book == original


def test_chunk_carry_release_and_external_checkpoint_pins(base_records):
    signal, book = falling_pair(base_records, count=4)
    declared = skew_source()
    expected = trend.replay(signal, book, declared, chunk_size=4)
    assert [r["trend"]["payload"]["state"] for r in expected["rows"]] == ["CUTLOSS_2"] * 3 + ["NORMAL"]
    assert trend.replay(signal, book, declared, chunk_size=1) == expected
    checkpoint = trend.begin(trend.header_from_specs(signal, book, declared))
    first = trend.advance(checkpoint, chunk(book, 0, 2), expected_checkpoint_sha256=checkpoint["sha256"])
    checkpoint = first["checkpoint"]
    assert checkpoint["payload"]["last_known_condition"] == "CUTLOSS_2"
    tail = trend.advance(deepcopy(checkpoint), chunk(book, 2, 4), expected_checkpoint_sha256=checkpoint["sha256"])
    assert first["rows"] + tail["rows"] == expected["rows"]
    assert trend.finish(tail["checkpoint"], expected_checkpoint_sha256=tail["checkpoint"]["sha256"]) == expected["result"]
    with pytest.raises(ResearchError, match="CHECKPOINT_CHANGED"):
        trend.advance(checkpoint, chunk(book, 2, 4), expected_checkpoint_sha256="0" * 64)
    changed = deepcopy(checkpoint)
    changed["payload"]["last_known_condition"] = "NORMAL"
    changed["sha256"] = digest(changed["payload"])
    with pytest.raises(ResearchError, match="CHECKPOINT_CHANGED"):
        trend.advance(changed, chunk(book, 2, 4), expected_checkpoint_sha256=checkpoint["sha256"])
    with pytest.raises(ResearchError, match="SEQUENCE"):
        trend.advance(checkpoint, chunk(book, 1, 2), expected_checkpoint_sha256=checkpoint["sha256"])


def test_future_price_mutations_cannot_change_past_conditions_plans_or_fills(base_records):
    signal, book = falling_pair(base_records, count=3)
    before = trend.replay(signal, book, skew_source(), chunk_size=1)
    for r in signal["records"]:
        if r["series"] == "QQQ_PRICE" and r["observation_date"] == "2026-09-28":
            r["value"] = 999
    after = trend.replay(signal, book, skew_source(), chunk_size=2)
    for a, b in zip(before["rows"], after["rows"]):
        assert a["trend"] == b["trend"] and a["signal"] == b["signal"] and a["tactical"] == b["tactical"]
        assert {k: v for k, v in a["account"]["payload"].items() if k != "previous_sha256"} == {
            k: v for k, v in b["account"]["payload"].items() if k != "previous_sha256"}


@pytest.mark.parametrize("field,value,error", [
    ("unit", "USD_ADJUSTED_CLOSE", "UNIT"), ("value", 0, "POSITIVE"),
    ("released_at", "2027-01-01T20:01:00+00:00", "ACCOUNT_SOURCE_CHRONOLOGY"),
    ("observed_at", "2026-09-21T19:59:00+00:00", "INCOMPLETE_SESSION"),
])
def test_invalid_price_basis_future_or_incomplete_sessions_fail_closed(base_records, field, value, error):
    signal, book = pair(base_records, count=1)
    item = next(r for r in signal["records"] if r["series"] == "QQQ_PRICE" and r["observation_date"] == "2026-09-21")
    item[field] = value
    with pytest.raises(ResearchError, match=error):
        trend.begin(trend.header_from_specs(signal, book, skew_source()))


def test_account_basis_comparison_duplicates_and_loaded_rules_are_bound(base_records, monkeypatch):
    signal, book = pair(base_records, count=1)
    header = trend.header_from_specs(signal, book, skew_source())
    changed = deepcopy(header)
    changed["comparison_model"] = "CLOSE_GT_UNROUNDED_SMA"
    with pytest.raises(ResearchError, match="CONTRACT_OR_PRICE_BASIS"):
        trend.begin(changed)
    changed = deepcopy(header)
    changed["tactical"]["core"]["account"]["account"]["foundation"]["price_semantics"] = "ADJUSTED_TOTAL_RETURN"
    with pytest.raises(ResearchError, match="ACCOUNT_PRICE_BASIS"):
        trend.begin(changed)
    duplicate = deepcopy(signal)
    duplicate["records"].append(deepcopy(next(r for r in signal["records"] if r["series"] == "QQQ_PRICE")))
    with pytest.raises(ResearchError, match="AMBIGUOUS"):
        trend.begin(trend.header_from_specs(duplicate, book, skew_source()))
    checkpoint = trend.begin(header)
    monkeypatch.setitem(trend._caps(), "cutloss_1", .99)
    # The existing child's loaded-policy identity can reject this mutation
    # before the outer trend-specific rules check; both must fail closed.
    with pytest.raises(ResearchError, match="RULES_CHANGED|ENGINE_CHANGED"):
        trend.advance(checkpoint, chunk(book, 0, 1), expected_checkpoint_sha256=checkpoint["sha256"])


def test_changed_loaded_core_price_basis_cannot_be_relabelled_as_unadjusted(base_records, monkeypatch):
    signal, book = pair(base_records, count=1)
    header = trend.header_from_specs(signal, book, skew_source())
    monkeypatch.setitem(trend.signal.SERIES, "QQQ_PRICE", ("DAILY", "USD_ADJUSTED_CLOSE"))
    with pytest.raises(ResearchError, match="CORE_PRICE_BASIS"):
        trend.begin(header)


def test_501_bounded_path_does_not_change_original_500_limit_or_claim_valid_observations():
    signal, book = long_pair()
    checkpoint = trend.begin(trend.header_from_specs(signal, book, skew_source(())))
    for index in range(0, 501, 128):
        output = trend.advance(checkpoint, chunk(book, index, index + 128), expected_checkpoint_sha256=checkpoint["sha256"])
        checkpoint = output["checkpoint"]
        assert all(row["account"]["payload"]["plan"]["state"] == "BLOCKED_DATA" for row in output["rows"])
    result = trend.finish(checkpoint, expected_checkpoint_sha256=checkpoint["sha256"])["payload"]
    assert result["frame_count"] == 501 and all(result[flag] is False for flag in trend.FLAGS)
    with pytest.raises(ResearchError, match="DECISIONS"):
        trend.signal.replay(signal)
