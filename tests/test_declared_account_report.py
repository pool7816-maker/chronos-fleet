"""Pinned review + subsequent facts. All account numbers are synthetic."""
from copy import deepcopy
import socket
import sqlite3

import pytest

import declared_account_report as report
from account_startpoint import review as opening_review
from research_observations import ResearchError, digest
from tests.test_account_startpoint import candidate, AT
from tests.test_usd_account_replay import event, REF

NOW = "2026-11-04T23:00:00+00:00"


def opening():
    value = candidate()
    return {"candidate": value, "review": opening_review(value, AT)}


def followup(document=None):
    document = document or opening()
    value = report.template(document, NOW)
    value.update(through_date="2026-11-03", sessions=[
        {"date": "2026-11-02", "prices": {"QQQ": 101.}, "price_source_sha256": REF,
         "events": [event("DEPOSIT", "deposit", amount_usd=100.)]},
        {"date": "2026-11-03", "prices": {"QQQ": 102.}, "price_source_sha256": REF, "events": []}],
        confirmations={key: True for key in report.CONFIRMATIONS})
    return value


def test_end_to_end_declared_report_reconciles_and_is_pure(monkeypatch):
    def deny(*args, **kwargs): pytest.fail("offline calculation touched DB/network")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    document, facts = opening(), followup()
    original = deepcopy([document, facts])
    result = report.review(document, facts, NOW)
    body = result["payload"]
    assert [document, facts] == original and result["sha256"] == digest(body)
    assert body["state"] == "CALCULATED_DECLARED_PERIOD_REPORT" and not body["issues"]
    book = body["account"]["payload"]["replay"]["payload"]
    assert book["opening"]["nav_usd"] == 270.
    assert book["rows"][-1]["nav_usd"] == 374.
    assert book["net_investment_pnl_usd"] == 4.
    assert body["period_attribution"]["payload"]["attributed_net_pnl_usd"] == 4.
    assert body["qqq_comparison"] is None and body["qqq_state"] == "NOT_SUPPLIED"
    assert all(body[key] is False for key in ("account_return_certified", "performance_tracking_started",
        "historical_initial_capital_reconstructed", "source_authenticity_certified", "production_connected",
        "db_writes", "external_network_used", "execution_authority"))


def test_template_never_fills_a_fake_day_or_actual_fee():
    document = opening()
    blank = report.template(document, NOW)
    assert blank["through_date"] is None and blank["sessions"] == [] and blank["qqq_reference"] is None
    result = report.review(document, blank, NOW)["payload"]
    assert len(result["issues"]) == 6 and result["account"] is result["period_attribution"] is None


@pytest.mark.parametrize("key", list(report.CONFIRMATIONS))
def test_each_confirmation_is_required_and_integer_is_not_boolean(key):
    facts = followup()
    facts["confirmations"][key] = False
    body = report.review(opening(), facts, NOW)["payload"]
    assert body["account"] is None and body["issues"][0]["code"] == key
    facts["confirmations"][key] = 1
    with pytest.raises(ResearchError, match="CONFIRMATION_TYPE"): report.review(opening(), facts, NOW)


@pytest.mark.parametrize("problem", ["changed-candidate", "changed-initial", "changed-review-hash", "changed-opening-pin",
    "unconfirmed-opening", "future-original-review", "future-frame", "end-mismatch", "gap", "missing-fee", "new-initial"])
def test_changed_future_ambiguous_or_incomplete_inputs_refuse_calculation(problem):
    document, facts = opening(), followup()
    if problem == "changed-candidate": document["candidate"]["cash_usd"] += 1
    elif problem == "changed-initial": document["review"]["payload"]["initial"]["cash_usd"] += 1
    elif problem == "changed-review-hash": document["review"]["sha256"] = "b" * 64
    elif problem == "changed-opening-pin": facts["startpoint_review_sha256"] = "b" * 64
    elif problem == "unconfirmed-opening":
        document["candidate"]["confirmations"]["reviewed"] = False
        document["review"] = opening_review(document["candidate"], AT)
    elif problem == "future-original-review": document["review"] = opening_review(document["candidate"], "2026-11-06T00:00:00+00:00")
    elif problem == "future-frame": facts["through_date"] = facts["sessions"][-1]["date"] = "2026-11-05"
    elif problem == "end-mismatch": facts["through_date"] = "2026-11-04"
    elif problem == "gap": facts["sessions"] = facts["sessions"][1:]
    elif problem == "missing-fee":
        facts["sessions"][0]["events"].append(event("SELL", "sale", ticker="QQQ", quantity=1., price_usd=101.,
                                                   fee_usd=None, settlement_date="2026-11-03"))
    else: facts["initial"] = document["review"]["payload"]["initial"]
    with pytest.raises((ResearchError, ValueError)): report.review(document, facts, NOW)


def paired_followup():
    facts = followup()
    reference = {"contract": "chronos.usd_account_replay.v1", "currency": "USD",
        "price_basis": "UNADJUSTED_CLOSE_WITH_EXPLICIT_ACTIONS", "flow_timing": "END_OF_DAY_AFTER_INTERNAL_EVENTS",
        "initial": {"date": "2026-10-30", "cash_usd": 70., "positions": {"QQQ": 2.}, "prices": {"QQQ": 100.},
                    "pending": [], "source_sha256": REF}, "sessions": deepcopy(facts["sessions"])}
    facts["qqq_reference"] = {"book": reference, "units": "WHOLE"}
    return facts


def test_optional_reference_enforces_equal_capital_flows_and_grid():
    facts = paired_followup()
    body = report.review(opening(), facts, NOW)["payload"]
    pair = body["qqq_comparison"]["payload"]
    assert pair["return_difference_pp"] == 0 and not pair["equal_cost_policy_certified"]
    assert not pair["benchmark_buy_hold_certified"]
    for problem in ("capital", "flow", "units", "price"):
        changed = deepcopy(facts)
        ref = changed["qqq_reference"]
        if problem == "capital": ref["book"]["initial"]["cash_usd"] += 1
        elif problem == "flow": ref["book"]["sessions"][0]["events"] = []
        elif problem == "units": ref["units"] = "UNCONFIRMED"
        else: ref["book"]["sessions"][0]["prices"]["SPY"] = 10.
        with pytest.raises(ResearchError): report.review(opening(), changed, NOW)
