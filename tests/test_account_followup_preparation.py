"""Synthetic prices/records; unknown dates and costs never become no-event facts."""
from copy import deepcopy
import socket
import sqlite3

import pytest

import account_followup_preparation as prep
import declared_account_report as report
import platform_api_core as core
from research_observations import ResearchError, digest
from tests.test_declared_account_report import opening, NOW


def sources():
    result = {table: {"state": "AVAILABLE", "columns": list(columns), "rows": []}
              for table, columns in prep.COLUMNS.items()}
    result["portfolio_etf"]["rows"] = [[1, "2026-11-03", "QQQ", 101., "2026-11-02"],
                                        [2, "2026-11-04", "QQQ", 102., "2026-11-03"]]
    return result


def ready():
    return prep.prepare(opening(), "2026-11-03", NOW, sources())


def test_pure_draft_keeps_all_confirmations_false_and_does_not_calculate(monkeypatch):
    def deny(*args, **kwargs): pytest.fail("preparation performed IO")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    raw, doc = sources(), opening()
    before = deepcopy([doc, raw])
    value = prep.prepare(doc, "2026-11-03", NOW, raw)
    assert [doc, raw] == before and value["sha256"] == digest(value["payload"])
    body = value["payload"]
    assert body["state"] == "UNCONFIRMED_NO_RECORDED_EVENT_DRAFT"
    assert body["draft"]["confirmations"] == {key: False for key in report.CONFIRMATIONS}
    assert report.review(doc, body["draft"], NOW)["payload"]["account"] is None
    confirmed = prep.confirm_draft(doc, value, {key: True for key in report.CONFIRMATIONS}, NOW)
    calculated = report.review(doc, confirmed, NOW)["payload"]
    assert calculated["account"]["payload"]["replay"]["payload"]["net_investment_pnl_usd"] == 4.
    assert all(body[key] is False for key in ("account_events_complete", "prices_semantics_verified",
        "source_authenticity_certified", "db_writes", "external_network_used", "performance_tracking_started", "execution_authority"))


def test_opening_is_latest_completed_session_so_no_future_or_zero_return_is_created():
    from account_startpoint import review as review_opening
    doc = opening()
    doc["candidate"]["as_of_date"] = "2026-11-04"
    doc["candidate"]["pending"] = {"state": "NONE", "items": []}
    doc["review"] = review_opening(doc["candidate"], "2026-11-05T04:30:00+00:00")
    value = prep.prepare(doc, None, "2026-11-05T04:31:00+00:00", {})["payload"]
    assert value["state"] == "WAIT_NEXT_COMPLETED_SESSION"
    assert value["draft"] is None and value["sources"] == {} and value["required_sessions"] == []
    with pytest.raises(ResearchError, match="NO_COMPLETED_PERIOD"):
        prep.prepare(doc, "2026-11-05", "2026-11-05T04:31:00+00:00", {})


@pytest.mark.parametrize("problem,code", [
    ("missing", "PRICE_MISSING"), ("conflict", "PRICE_CONFLICT"),
    ("unknown-date", "INVALID_OR_UNKNOWN_PRICE_DATE"), ("future-price", "INVALID_OR_UNKNOWN_PRICE_DATE"),
    ("bad-value", "INVALID_OR_UNKNOWN_PRICE_DATE"), ("bad-ledger-date", "INVALID_LEDGER_DATE"),
    ("cash-row", "PERIOD_RECORDS_NEED_EVENT_REVIEW"), ("new-record", "SUBSEQUENT_RECORDS_NEED_REVIEW"),
    ("backdated-correction", "SUBSEQUENT_RECORDS_NEED_REVIEW"), ("bad-receipt-time", "INVALID_RECEIPT_TIME"),
    ("future-receipt", "FUTURE_RECEIPT"), ("old-schema", "UNAVAILABLE_SCHEMA")])
def test_incomplete_conflicting_or_new_events_block_draft(problem, code):
    raw = sources()
    prices = raw["portfolio_etf"]["rows"]
    if problem == "missing": prices.pop()
    elif problem == "conflict": prices.append([3, "2026-11-04", "QQQ", 103., "2026-11-03"])
    elif problem == "unknown-date": prices[0][4] = None
    elif problem == "future-price": prices[0][4] = "2026-11-06"
    elif problem == "bad-value": prices[0][3] = 0.
    elif problem == "bad-ledger-date": raw["trades"]["rows"] = [[3, "unknown", "CASH", "BUY", 5., 1., 5., None, "DIVIDEND"]]
    elif problem == "cash-row": raw["trades"]["rows"] = [[3, "2026-11-02", "CASH", "BUY", 5., 1., 5., None, "DIVIDEND"]]
    elif problem == "new-record": raw["platform_record_receipt"]["rows"] = [["new", "TRADE", NOW, "a" * 64]]
    elif problem == "backdated-correction": raw["platform_command_receipt"]["rows"] = [["edit", "TRADE_GROUP_REVISE", NOW, "a" * 64]]
    elif problem == "bad-receipt-time": raw["platform_record_receipt"]["rows"] = [["bad", "CASH", "unknown", "a" * 64]]
    elif problem == "future-receipt": raw["platform_record_receipt"]["rows"] = [["future", "CASH", "2026-11-06T00:00:00+00:00", "a" * 64]]
    elif problem == "old-schema": raw["trades"]["state"] = "UNAVAILABLE_SCHEMA"
    value = prep.prepare(opening(), "2026-11-03", NOW, raw)["payload"]
    assert value["state"] == "NEEDS_SOURCE_OR_EVENT_REVIEW" and value["draft"] is None
    assert code in {item["code"] for item in value["issues"]}


def test_same_numeric_duplicates_are_all_preserved_and_never_select_a_winner():
    raw = sources()
    raw["portfolio_etf"]["rows"].append([3, "2026-11-04", "QQQ", 102., "2026-11-03"])
    value = prep.prepare(opening(), "2026-11-03", NOW, raw)["payload"]
    assert value["draft"]["sessions"][-1]["prices"]["QQQ"] == 102.
    assert value["price_candidates"][-1]["row_ids"] == [2, 3]
    assert len(value["price_candidates"][-1]["row_sha256"]) == 2
    assert not value["prices_semantics_verified"]


@pytest.mark.parametrize("end", [None, "2026-10-30", "2026-11-01", "2026-11-05", "2028-01-03"])
def test_end_must_be_explicit_later_completed_session_in_bounded_window(end):
    with pytest.raises(ResearchError): prep.prepare(opening(), end, NOW, sources())


@pytest.mark.parametrize("problem", ["unconfirmed", "integer-true", "changed-opening", "edited-preparation", "future-read"])
def test_confirmation_never_accepts_changed_or_implicit_facts(problem):
    document, prepared = opening(), ready()
    checks = {key: True for key in report.CONFIRMATIONS}
    if problem == "unconfirmed": checks["complete_account_events"] = False
    elif problem == "integer-true": checks["actual_costs_and_dates"] = 1
    elif problem == "changed-opening": document["candidate"]["cash_usd"] += 10
    elif problem == "edited-preparation":
        prepared["payload"]["draft"]["sessions"][0]["prices"]["QQQ"] = 500.
        prepared["sha256"] = digest(prepared["payload"])
    elif problem == "future-read":
        prepared["payload"]["read_at"] = "2026-11-06T00:00:00+00:00"
        prepared["sha256"] = digest(prepared["payload"])
    with pytest.raises(ResearchError): prep.confirm_draft(document, prepared, checks, NOW)


def test_snapshot_capture_is_read_only_and_missing_old_schema_is_not_an_empty_account(temp_db):
    with core.readonly_snapshot() as scope:
        value = prep.capture(scope.connection, opening(), "2026-11-03", NOW)
        assert scope.connection.execute("SELECT total_changes()").fetchone()[0] == 0
    assert value["payload"]["draft"] is None
    assert any(item["code"] == "PRICE_MISSING" for item in value["payload"]["issues"])
    con = sqlite3.connect(":memory:")
    try:
        with pytest.raises(ResearchError, match="OWNER_SNAPSHOT"):
            prep.capture(con, opening(), "2026-11-03", NOW)
        con.execute("BEGIN")
        value = prep.capture(con, opening(), "2026-11-03", NOW)["payload"]
        assert value["draft"] is None
        assert len([i for i in value["issues"] if i["code"] == "UNAVAILABLE_SCHEMA"]) == 4
    finally:
        con.close()


def test_row_size_and_total_byte_limits_fail_closed(monkeypatch):
    monkeypatch.setattr(prep, "MAX_ROWS", 1)
    with pytest.raises(ResearchError, match="SOURCE_SHAPE"):
        prep.prepare(opening(), "2026-11-03", NOW, sources())
    monkeypatch.setattr(prep, "MAX_BYTES", 10)
    with pytest.raises(ResearchError, match="SOURCE_LIMIT"):
        prep.prepare(opening(), "2026-11-03", NOW, sources())
