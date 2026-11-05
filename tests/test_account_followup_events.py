"""Synthetic explicit event declarations; never operational account facts."""
from copy import deepcopy
import socket
import sqlite3

import pytest

import account_followup_events as events
from account_followup_preparation import prepare
from declared_account_report import CONFIRMATIONS, review as report
from research_observations import ResearchError, digest
from tests.test_account_followup_preparation import sources
from tests.test_declared_account_report import opening, NOW


def captured(raw=None):
    raw = sources() if raw is None else raw
    raw["trades"]["rows"] = [[3, "2026-11-02", "CASH", "BUY", 4., 1., 4., None, "DIVIDEND"]]
    raw["platform_record_receipt"]["rows"] = [["receipt", "CASH", NOW, "a" * 64]]
    return prepare(opening(), "2026-11-03", NOW, raw)


def declared(kind="DIVIDEND", facts=None):
    return {"id": "event-001", "kind": kind, "date": "2026-11-02", "evidence": "broker:unique-event-1",
            "facts": facts or {"ticker": "QQQ", "gross_usd": 5., "withholding_usd": 1., "pay_date": "2026-11-03"}}


def inputs(prepared=None, value=None):
    prepared = captured() if prepared is None else prepared
    result = events.blank_inputs(prepared)
    result.update(event_count=1, events=[declared() if value is None else value])
    for item in result["observations"]:
        item.update(disposition="LINK_EVENT", event_id="event-001")
    return result


def confirmed_review(prepared, values):
    reviewed = events.review(opening(), prepared, values, NOW)
    draft = events.confirm_draft(opening(), reviewed, {key: True for key in CONFIRMATIONS}, NOW)
    return reviewed, report(opening(), draft, NOW)["payload"]


def test_observations_are_not_automatically_events_and_all_empty_states_require_review(monkeypatch):
    def deny(*args, **kwargs): pytest.fail("pure event preparation touched IO")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    prepared = captured()
    blank = events.blank_inputs(prepared)
    before = deepcopy([prepared, blank])
    body = events.review(opening(), prepared, blank, NOW)["payload"]
    assert [prepared, blank] == before and blank["event_count"] is None
    assert all(item["disposition"] == "UNREVIEWED" for item in blank["observations"])
    assert body["draft"] is None and not body["account_events_complete"]
    assert {item["code"] for item in body["issues"]} == {"EVENT_COUNT_UNREVIEWED", "OBSERVATION_UNREVIEWED"}
    blank["event_count"] = 0
    for item in blank["observations"]:
        item.update(disposition="IN_OPENING", memo="Independently checked against the selected closing balance")
    reviewed = events.review(opening(), prepared, blank, NOW)
    assert reviewed["payload"]["draft"]["confirmations"] == {key: False for key in CONFIRMATIONS}
    with pytest.raises(ResearchError, match="EXPLICIT_CONFIRMATION"):
        events.confirm_draft(opening(), reviewed, {key: False for key in CONFIRMATIONS}, NOW)


def test_ledger_and_receipt_link_to_one_dividend_without_double_counting():
    prepared = captured()
    values = inputs(prepared)
    reviewed, body = confirmed_review(prepared, values)
    replay = body["account"]["payload"]["replay"]["payload"]
    assert len(reviewed["payload"]["draft"]["sessions"][0]["events"]) == 1
    assert replay["costs_and_distributions"]["gross_distributions_usd"] == 5.
    assert replay["rows"][0]["cash_usd"] == 70. and replay["rows"][0]["receivable_usd"] == 4.
    assert replay["rows"][1]["cash_usd"] == 74. and replay["rows"][1]["receivable_usd"] == 0.
    assert replay["rows"][-1]["nav_usd"] == 278. and replay["net_investment_pnl_usd"] == 8.
    assert reviewed["payload"]["preparation"] == prepared
    assert reviewed["sha256"] == digest(reviewed["payload"])
    assert all(reviewed["payload"][key] is False for key in ("account_events_complete", "source_authenticity_certified",
        "performance_tracking_started", "db_writes", "external_network_used", "execution_authority"))


@pytest.mark.parametrize("field", ["fee_usd", "settlement_date", "quantity", "price_usd"])
def test_missing_trade_actuals_do_not_turn_into_zero_or_estimated_dates(field):
    prepared = captured()
    value = declared("BUY", {"ticker": "QQQ", "quantity": .1, "price_usd": 101.,
                             "fee_usd": 0., "settlement_date": "2026-11-03"})
    value["facts"][field] = None
    body = events.review(opening(), prepared, inputs(prepared, value), NOW)["payload"]
    assert body["draft"] is None and any(item["code"] == "EVENT_FACTS_MISSING" for item in body["issues"])
    assert value["facts"][field] is None


@pytest.mark.parametrize("field", ["date", "gross_usd", "withholding_usd", "pay_date"])
def test_dividend_requires_entitlement_payment_gross_and_actual_tax(field):
    prepared, value = captured(), declared()
    if field == "date": value[field] = None
    else: value["facts"][field] = None
    assert events.review(opening(), prepared, inputs(prepared, value), NOW)["payload"]["draft"] is None


@pytest.mark.parametrize("problem", ["duplicate-observation", "missing-observation", "foreign-observation",
    "two-events-per-observation", "duplicate-event-id", "duplicate-economic-id", "excluded-with-link"])
def test_ambiguous_duplicate_and_foreign_links_cannot_create_extra_movements(problem):
    prepared = captured()
    values = inputs(prepared)
    if problem == "duplicate-observation": values["observations"].append(deepcopy(values["observations"][0]))
    elif problem == "missing-observation": values["observations"].pop()
    elif problem == "foreign-observation": values["observations"][0]["reference"] = "f" * 64
    elif problem == "two-events-per-observation": values["observations"][0]["event_id"] = ["event-001", "event-002"]
    elif problem in ("duplicate-event-id", "duplicate-economic-id"):
        extra = declared()
        if problem == "duplicate-economic-id": extra["id"] = "event-002"
        values["events"].append(extra)
        values["event_count"] = 2
    else: values["observations"][0].update(disposition="IN_OPENING", memo="already included")
    if problem == "two-events-per-observation":
        assert events.review(opening(), prepared, values, NOW)["payload"]["draft"] is None
    else:
        with pytest.raises(ResearchError): events.review(opening(), prepared, values, NOW)


def test_exclusion_requires_a_reason_and_cannot_clear_missing_prices_or_schema():
    raw = sources()
    raw["portfolio_etf"]["rows"].pop()
    prepared = captured(raw)
    values = events.blank_inputs(prepared)
    values["event_count"] = 0
    for item in values["observations"]: item["disposition"] = "REVIEWED_CONTEXT"
    body = events.review(opening(), prepared, values, NOW)["payload"]
    assert {item["code"] for item in body["issues"]} == {"OBSERVATION_REASON_REQUIRED", "PRICE_MISSING"}
    for item in values["observations"]: item["memo"] = "Checked source supports the opening, no new fact"
    body = events.review(opening(), prepared, values, NOW)["payload"]
    assert body["draft"] is None and body["issues"][0]["code"] == "PRICE_MISSING"


def test_new_holding_needs_explicit_daily_prices_and_evidence_without_source_reads():
    prepared = captured()
    value = declared("BUY", {"ticker": "SPY", "quantity": 1., "price_usd": 10., "fee_usd": 0.,
                              "settlement_date": "2026-11-03"})
    values = inputs(prepared, value)
    partial = events.review(opening(), prepared, values, NOW)["payload"]
    assert partial["draft"] is None
    assert partial["required_additional_prices"] == [{"date": "2026-11-02", "ticker": "SPY"},
                                                      {"date": "2026-11-03", "ticker": "SPY"}]
    values["additional_prices"] = [{**slot, "price_usd": 11. + index, "evidence": "broker:unadjusted-close-" + slot["date"]}
                                    for index, slot in enumerate(partial["required_additional_prices"])]
    reviewed, body = confirmed_review(prepared, values)
    assert reviewed["payload"]["draft"]["sessions"][0]["events"][0]["fee_usd"] == 0.
    assert body["account"]["payload"]["replay"]["payload"]["rows"][-1]["nav_usd"] == 276.
    values["additional_prices"][0]["evidence"] = ""
    assert events.review(opening(), prepared, values, NOW)["payload"]["draft"] is None


@pytest.mark.parametrize("incomplete", ["price", "evidence", "neither"])
def test_duplicate_additional_price_slot_is_rejected_even_when_first_entry_is_incomplete(incomplete):
    prepared = captured()
    value = declared("BUY", {"ticker": "SPY", "quantity": 1., "price_usd": 10., "fee_usd": 0.,
                              "settlement_date": "2026-11-03"})
    values = inputs(prepared, value)
    first = {"date": "2026-11-02", "ticker": "SPY", "price_usd": 11., "evidence": "broker:close"}
    if incomplete == "price": first["price_usd"] = None
    elif incomplete == "evidence": first["evidence"] = ""
    values["additional_prices"] = [first, {"date": "2026-11-02", "ticker": "SPY", "price_usd": 12., "evidence": "other:close"}]
    with pytest.raises(ResearchError, match="PRICE_DUPLICATE_OR_BINDING"):
        events.review(opening(), prepared, values, NOW)


def test_unobserved_actual_event_requires_explicit_evidence_instead_of_empty_capture_inference():
    prepared = prepare(opening(), "2026-11-03", NOW, sources())
    values = inputs(prepared, declared("DEPOSIT", {"amount_usd": 10.}))
    reviewed, body = confirmed_review(prepared, values)
    assert reviewed["payload"]["inputs"]["observations"] == []
    assert body["account"]["payload"]["replay"]["payload"]["external_flow_total_usd"] == 10.
    assert not reviewed["payload"]["account_events_complete"]


def test_same_day_event_order_and_explicit_future_settlement_are_preserved():
    prepared = captured()
    sell = declared("SELL", {"ticker": "QQQ", "quantity": 1., "price_usd": 101., "fee_usd": 0.,
                             "settlement_date": "2026-11-05"})
    split = {"id": "event-002", "kind": "SPLIT", "date": "2026-11-02", "evidence": "broker:split-1",
             "facts": {"ticker": "QQQ", "ratio": 2.}}
    values = inputs(prepared, sell)
    values.update(event_count=2, events=[sell, split])
    reviewed, body = confirmed_review(prepared, values)
    row = body["account"]["payload"]["replay"]["payload"]
    assert row["rows"][-1]["positions"]["QQQ"] == 2.
    assert row["ending_pending"][0]["settlement_date"] == "2026-11-05"
    assert [event["kind"] for event in reviewed["payload"]["draft"]["sessions"][0]["events"]] == ["SELL", "SPLIT"]
    values["events"].reverse()
    _, reversed_body = confirmed_review(prepared, values)
    assert reversed_body["account"]["payload"]["replay"]["payload"]["rows"][-1]["positions"]["QQQ"] == 3.


@pytest.mark.parametrize("problem", ["future-event", "holiday-event", "past-settlement", "holiday-payment",
    "negative-fee", "tax-over-gross", "missing-evidence", "boolean-number", "invalid-id"])
def test_invalid_or_future_facts_fail_closed(problem):
    prepared, value = captured(), declared()
    if problem == "future-event": value["date"] = "2026-11-05"
    elif problem == "holiday-event": value["date"] = "2026-11-01"
    elif problem == "past-settlement": value["facts"]["pay_date"] = "2026-10-30"
    elif problem == "holiday-payment": value["facts"]["pay_date"] = "2026-11-07"
    elif problem == "tax-over-gross": value["facts"]["withholding_usd"] = 6.
    elif problem == "missing-evidence": value["evidence"] = ""
    elif problem == "boolean-number": value["facts"]["gross_usd"] = True
    elif problem == "invalid-id": value["id"] = "bad ID"
    else: value["facts"]["withholding_usd"] = -1.
    if problem == "missing-evidence":
        assert events.review(opening(), prepared, inputs(prepared, value), NOW)["payload"]["draft"] is None
    else:
        with pytest.raises(ResearchError): events.review(opening(), prepared, inputs(prepared, value), NOW)


@pytest.mark.parametrize("problem", ["opening", "source", "edited-draft", "edited-input", "future-read", "future-review"])
def test_all_outputs_bind_original_source_opening_actual_inputs_and_review_time(problem):
    doc, prepared = opening(), captured()
    reviewed = events.review(doc, prepared, inputs(prepared), NOW)
    if problem == "opening": doc["candidate"]["cash_usd"] += 1
    elif problem == "source":
        inner = reviewed["payload"]["preparation"]
        inner["payload"]["sources"]["trades"]["rows"][0][4] += 1
        inner["sha256"] = digest(inner["payload"])
    elif problem == "edited-draft": reviewed["payload"]["draft"]["sessions"][0]["events"] = []
    elif problem == "edited-input": reviewed["payload"]["inputs"]["events"][0]["facts"]["gross_usd"] += 1
    elif problem == "future-read": reviewed["payload"]["preparation"]["payload"]["read_at"] = "2026-11-06T00:00:00+00:00"
    else: reviewed["payload"]["reviewed_at"] = "2026-11-06T00:00:00+00:00"
    reviewed["sha256"] = digest(reviewed["payload"])
    with pytest.raises(ResearchError):
        events.confirm_draft(doc, reviewed, {key: True for key in CONFIRMATIONS}, NOW)


def test_bounded_inputs_and_reference_counts_fail_closed(monkeypatch):
    prepared = captured()
    values = inputs(prepared)
    monkeypatch.setattr(events, "MAX_INPUT_BYTES", 10)
    with pytest.raises(ResearchError, match="INPUT_LIMIT"): events.review(opening(), prepared, values, NOW)
    monkeypatch.setattr(events, "MAX_OBSERVATIONS", 1)
    with pytest.raises(ResearchError, match="OBSERVATION_LIMIT"): events.blank_inputs(prepared)


@pytest.mark.parametrize("kind, facts", [
    ("SELL", {"ticker": "QQQ", "quantity": 1., "price_usd": 101., "fee_usd": 1., "settlement_date": "2026-11-03"}),
    ("SPLIT", {"ticker": "QQQ", "ratio": 2.}), ("FEE", {"amount_usd": 1.}),
    ("TAX", {"amount_usd": 1.}), ("DEPOSIT", {"amount_usd": 10.}), ("WITHDRAWAL", {"amount_usd": 10.})])
def test_supported_event_taxonomy_reuses_existing_pure_engine(kind, facts):
    prepared = captured()
    _, body = confirmed_review(prepared, inputs(prepared, declared(kind, facts)))
    assert body["state"] == "CALCULATED_DECLARED_PERIOD_REPORT"
    assert body["account"]["payload"]["replay"]["payload"]["rows"][-1]["nav_usd"] > 0
