"""Actual Streamlit interactions; only explicit prepare/calculate clicks read."""
from datetime import date
import socket
import sqlite3

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import ui.account_followup_preparation_panel as panel
from account_followup_preparation import prepare
from research_observations import ResearchError
from tests.test_account_followup_preparation import sources
from tests.test_declared_account_report import opening, NOW
from tests.test_declared_account_report_ui import SCRIPT, Upload


@pytest.fixture
def local(monkeypatch):
    def deny(*args, **kwargs): pytest.fail("passive panel touched DB/network")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs:
        Upload(opening()) if kwargs["key"] == "declared_report_opening_upload" else None)
    calls = []
    def read(doc, storage, end, at):
        calls.append(end)
        return prepare(doc, end, at, sources())
    monkeypatch.setattr(panel, "_read", read)
    app = AppTest.from_string(SCRIPT).run(timeout=15)
    app.radio(key="declared_report_opening_source").set_value("REVIEW_FILE").run()
    app.radio(key="declared_report_followup_source").set_value("LOCAL_DATABASE").run()
    return app, calls


def prepared_app(local):
    app, calls = local
    app.date_input(key="declared_report_prepare_end").set_value(date(2026, 11, 3)).run()
    app.button(key="declared_report_prepare").click().run()
    assert not app.exception and calls == ["2026-11-03"] and not app.metric
    return app, calls


def check_and_calculate(app):
    for check in app.checkbox:
        check.check()
    app.run()
    app.checkbox(key="declared_report_confirm").check().run()
    app.button(key="declared_report_calculate").click().run()


def test_prepare_does_not_run_on_source_selection_date_change_or_rerun(local):
    app, calls = local
    assert not app.exception and calls == [] and app.button(key="declared_report_prepare").disabled
    app.date_input(key="declared_report_prepare_end").set_value(date(2026, 11, 3)).run()
    app.run()
    assert calls == [] and not app.metric


def test_confirmed_no_record_draft_calculates_only_after_fresh_read_and_reset(local):
    app, calls = prepared_app(local)
    assert len(app.checkbox) == 4 and all(not item.value for item in app.checkbox)
    check_and_calculate(app)
    assert not app.exception and calls == ["2026-11-03", "2026-11-03"]
    assert app.metric[0].value == "274.00"
    app.button(key="declared_report_prepare").click().run()
    assert not app.metric and len(app.checkbox) == 4 and all(not item.value for item in app.checkbox)


def test_changed_rows_during_review_hide_result_and_require_new_preparation(local, monkeypatch):
    app, calls = prepared_app(local)
    raw = sources()
    raw["portfolio_etf"]["rows"][-1][3] = 103.
    monkeypatch.setattr(panel, "_read", lambda doc, storage, end, at: prepare(doc, end, at, raw))
    check_and_calculate(app)
    assert not app.exception and app.error and not app.metric
    assert "바뀌었거나" in app.error[0].value


def test_recorded_cash_does_not_become_zero_cost_or_empty_events(local, monkeypatch):
    app, calls = local
    raw = sources()
    raw["trades"]["rows"] = [[3, "2026-11-02", "CASH", "BUY", 5., 1., 5., None, "DIVIDEND"]]
    monkeypatch.setattr(panel, "_read", lambda doc, storage, end, at: prepare(doc, end, at, raw))
    app.date_input(key="declared_report_prepare_end").set_value(date(2026, 11, 3)).run()
    app.button(key="declared_report_prepare").click().run()
    assert not app.exception and not app.checkbox and not app.metric
    assert any("사건·비용·날짜" in item.value for item in app.caption)


def test_failed_read_preserves_safe_message_without_private_details(local, monkeypatch):
    app, calls = prepared_app(local)
    def fail(*args, **kwargs): raise ResearchError("private-source-detail")
    monkeypatch.setattr(panel, "_read", fail)
    app.button(key="declared_report_prepare").click().run()
    assert not app.exception and app.error and not app.checkbox and not app.metric
    assert "private-source" not in app.error[0].value


def test_latest_completed_opening_shows_wait_without_reading_any_table(monkeypatch):
    from account_startpoint import review as review_opening
    doc = opening()
    doc["candidate"]["as_of_date"] = "2026-11-04"
    doc["candidate"]["pending"] = {"state": "NONE", "items": []}
    at = "2026-11-05T04:31:00+00:00"
    doc["review"] = review_opening(doc["candidate"], at)
    def deny(*args, **kwargs): pytest.fail("wait state touched IO")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(panel, "_read", deny)
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: Upload(doc))
    app = AppTest.from_string(SCRIPT.replace(NOW, at)).run(timeout=15)
    app.radio(key="declared_report_opening_source").set_value("REVIEW_FILE").run()
    app.radio(key="declared_report_followup_source").set_value("LOCAL_DATABASE").run()
    assert not app.exception and not app.metric and not app.date_input
    assert any("미국 거래일이 아직 마감되지 않아" in item.value for item in app.info)
