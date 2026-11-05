"""Real Streamlit interactions against synthetic captures, with all IO blocked."""
from datetime import date
from copy import deepcopy
import socket
import sqlite3

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import ui.account_followup_preparation_panel as panel
from account_followup_preparation import prepare
from research_observations import ResearchError
from tests.test_account_followup_events import captured
from tests.test_declared_account_report import opening, NOW
from tests.test_declared_account_report_ui import SCRIPT, Upload


@pytest.fixture
def local(monkeypatch):
    def deny(*args, **kwargs): pytest.fail("structured preparation touched DB/network")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs:
        Upload(opening()) if kwargs["key"] == "declared_report_opening_upload" else None)
    calls = []
    prepared = captured()
    def read(doc, storage, end, at):
        calls.append(end)
        return prepared
    monkeypatch.setattr(panel, "_read", read)
    script = SCRIPT.replace(repr(NOW), f"st.session_state.get('test_reviewed_at', {NOW!r})")
    app = AppTest.from_string(script).run(timeout=15)
    app.radio(key="declared_report_opening_source").set_value("REVIEW_FILE").run()
    app.radio(key="declared_report_followup_source").set_value("LOCAL_DATABASE").run()
    app.date_input(key="declared_report_prepare_end").set_value(date(2026, 11, 3)).run()
    app.button(key="declared_report_prepare").click().run()
    return app, calls, prepared


def entered(local):
    app, calls, prepared = local
    app.button(key="declared_event_1_open").click().run()
    app.number_input(key="declared_event_1_count").set_value(1).run()
    app.selectbox(key="declared_event_1_0_kind").set_value("DIVIDEND").run()
    app.date_input(key="declared_event_1_0_DIVIDEND_date").set_value(date(2026, 11, 2))
    app.text_input(key="declared_event_1_0_DIVIDEND_evidence").set_value("broker:dividend-1")
    app.text_input(key="declared_event_1_0_DIVIDEND_ticker").set_value("QQQ")
    app.number_input(key="declared_event_1_0_DIVIDEND_gross_usd").set_value(5.)
    app.number_input(key="declared_event_1_0_DIVIDEND_withholding_usd").set_value(1.)
    app.date_input(key="declared_event_1_0_DIVIDEND_pay_date").set_value(date(2026, 11, 3)).run()
    for index in range(2):
        app.selectbox(key=f"declared_event_1_observation_{index}_disposition").set_value("LINK_EVENT").run()
        app.selectbox(key=f"declared_event_1_observation_{index}_event").set_value("event-001").run()
    assert not app.exception and not app.error and not app.metric and calls == ["2026-11-03"]
    assert len(app.checkbox) == 4 and all(not item.value for item in app.checkbox)
    return app, calls, prepared


def calculate(app):
    for item in app.checkbox: item.check()
    app.session_state["test_reviewed_at"] = "2026-11-04T23:00:01+00:00"
    app.run()
    app.checkbox(key="declared_report_confirm").check().run()
    app.button(key="declared_report_calculate").click().run()


def test_opening_and_editing_structured_review_performs_no_read_and_has_no_defaults(local):
    app, calls, _ = local
    assert not app.checkbox and not app.metric
    app.button(key="declared_event_1_open").click().run()
    assert app.number_input(key="declared_event_1_count").value is None
    assert all(item.value == "UNREVIEWED" for item in app.selectbox)
    app.number_input(key="declared_event_1_count").set_value(1).run()
    app.selectbox(key="declared_event_1_0_kind").set_value("BUY").run()
    assert all(item.value is None for item in app.date_input if item.key != "declared_report_prepare_end")
    assert all(item.value is None for item in app.number_input if item.key != "declared_event_1_count")
    assert not app.checkbox and not app.metric and calls == ["2026-11-03"]


def test_explicit_link_review_calculates_after_fresh_read_and_survives_passive_rerun(local):
    app, calls, _ = entered(local)
    calculate(app)
    assert not app.exception and not app.error and app.metric[0].value == "278.00"
    assert calls == ["2026-11-03", "2026-11-03"]
    app.run()
    assert not app.exception and app.metric[0].value == "278.00" and len(calls) == 2


def test_editing_a_cost_clears_confirmation_and_hides_previous_result(local):
    app, calls, _ = entered(local)
    calculate(app)
    app.number_input(key="declared_event_1_0_DIVIDEND_withholding_usd").set_value(2.).run()
    assert not app.metric and len(app.checkbox) == 4 and all(not item.value for item in app.checkbox)
    assert len(calls) == 2


def test_repreparing_resets_event_count_dispositions_and_completeness(local):
    app, calls, _ = entered(local)
    calculate(app)
    app.button(key="declared_report_prepare").click().run()
    app.button(key="declared_event_2_open").click().run()
    assert app.number_input(key="declared_event_2_count").value is None
    assert all(item.value == "UNREVIEWED" for item in app.selectbox)
    assert not app.checkbox and not app.metric and len(calls) == 3


@pytest.mark.parametrize("failure", ["changed", "read-failed"])
def test_changed_or_unreadable_source_hides_result_and_discards_preparation(local, monkeypatch, failure):
    app, calls, prepared = entered(local)
    if failure == "changed":
        raw = deepcopy(prepared["payload"]["sources"])
        raw["portfolio_etf"]["rows"][-1][3] += 1
        monkeypatch.setattr(panel, "_read", lambda doc, storage, end, at: prepare(doc, end, at, raw))
    else:
        def fail(*args, **kwargs): raise ResearchError("private-source-do-not-show")
        monkeypatch.setattr(panel, "_read", fail)
    calculate(app)
    assert not app.exception and app.error and not app.metric
    assert "private-source" not in app.error[0].value
    app.run()
    assert not app.number_input and not app.checkbox and not app.metric
