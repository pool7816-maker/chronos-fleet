"""Actual Streamlit clicks: selected hints only, no passive DB/HTTP work."""
from datetime import date
import socket
import sqlite3

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import ui.account_followup_preparation_panel as panel
import ui.account_followup_receipt_hints_panel as hint_panel
from tests.test_account_followup_receipt_hints import stored
from tests.test_declared_account_report import opening
from tests.test_declared_account_report_ui import SCRIPT, Upload


@pytest.fixture
def local(stored, monkeypatch):
    def create(known=True):
        item = stored(known=known)
        def deny(*args, **kwargs): pytest.fail("passive hints touched DB/network")
        monkeypatch.setattr(sqlite3, "connect", deny)
        monkeypatch.setattr(socket.socket, "connect", deny)
        monkeypatch.setattr(st, "file_uploader", lambda *a, **k:
            Upload(opening()) if k["key"] == "declared_report_opening_upload" else None)
        calls = []
        def read_source(*args):
            calls.append("prepare")
            return item["prepared"]
        def read_hint(*args):
            calls.append("hint")
            return item["hint"]
        def revalidate(*args):
            calls.append("revalidate")
            return item["prepared"]
        monkeypatch.setattr(panel, "_read", read_source)
        monkeypatch.setattr(hint_panel, "read_hint", read_hint)
        monkeypatch.setattr(hint_panel, "revalidate", revalidate)
        app = AppTest.from_string(SCRIPT).run(timeout=15)
        app.radio(key="declared_report_opening_source").set_value("REVIEW_FILE").run()
        app.radio(key="declared_report_followup_source").set_value("LOCAL_DATABASE").run()
        app.date_input(key="declared_report_prepare_end").set_value(date(2026, 11, 3)).run()
        app.button(key="declared_report_prepare").click().run()
        app.button(key="declared_event_1_open").click().run()
        app.number_input(key="declared_event_1_count").set_value(1).run()
        return app, calls, item
    return create


def select(app, item):
    app.selectbox(key="declared_event_1_receipt_selection").set_value(item["reference"]).run()
    app.selectbox(key="declared_event_1_receipt_target").set_value(0).run()


def test_passive_selection_and_rerun_do_not_read_or_create_an_event(local):
    app, calls, item = local()
    assert app.selectbox(key="declared_event_1_receipt_selection").value is None
    assert app.selectbox(key="declared_event_1_receipt_target").value is None
    assert app.button(key="declared_event_1_receipt_apply").disabled
    select(app, item)
    app.run()
    assert calls == ["prepare"] and app.selectbox(key="declared_event_1_0_kind").value == "UNREVIEWED"
    assert not app.exception and not app.metric and not app.checkbox


@pytest.mark.parametrize("known", [True, False])
def test_explicit_click_fills_only_known_fields_and_never_entitlement_or_confirmation(local, known):
    app, calls, item = local(known)
    select(app, item)
    app.button(key="declared_event_1_receipt_apply").click().run()
    assert not app.exception and not app.error and calls == ["prepare", "hint"]
    assert app.selectbox(key="declared_event_1_0_kind").value == "DIVIDEND"
    assert app.date_input(key="declared_event_1_0_DIVIDEND_date").value is None
    assert app.date_input(key="declared_event_1_0_DIVIDEND_pay_date").value == date(2026, 11, 2)
    assert app.text_input(key="declared_event_1_0_DIVIDEND_ticker").value == "QQQ"
    assert app.number_input(key="declared_event_1_0_DIVIDEND_gross_usd").value == (5. if known else None)
    assert app.number_input(key="declared_event_1_0_DIVIDEND_withholding_usd").value == (1. if known else None)
    assert not app.checkbox and not app.metric
    assert all(value.value == "UNREVIEWED" for value in app.selectbox if "_disposition" in value.key)
    app.run()
    assert calls == ["prepare", "hint"]


def test_user_edits_and_used_receipt_are_never_overwritten_or_read_again(local):
    app, calls, item = local()
    select(app, item)
    app.selectbox(key="declared_event_1_0_kind").set_value("DIVIDEND").run()
    app.number_input(key="declared_event_1_0_DIVIDEND_gross_usd").set_value(99.).run()
    assert app.button(key="declared_event_1_receipt_apply").disabled and calls == ["prepare"]
    assert app.number_input(key="declared_event_1_0_DIVIDEND_gross_usd").value == 99.


def test_used_source_cannot_seed_a_second_event_and_manual_edits_survive_reruns(local):
    app, calls, item = local()
    select(app, item)
    app.button(key="declared_event_1_receipt_apply").click().run()
    app.number_input(key="declared_event_1_0_DIVIDEND_gross_usd").set_value(6.).run()
    app.number_input(key="declared_event_1_count").set_value(2).run()
    app.selectbox(key="declared_event_1_receipt_target").set_value(1).run()
    assert app.button(key="declared_event_1_receipt_apply").disabled
    assert calls == ["prepare", "hint"] and app.number_input(key="declared_event_1_0_DIVIDEND_gross_usd").value == 6.
    assert app.selectbox(key="declared_event_1_1_kind").value == "UNREVIEWED" and not app.metric


def test_completed_user_review_keeps_four_checks_false_then_calculates_after_revalidation(local):
    app, calls, item = local()
    select(app, item)
    app.button(key="declared_event_1_receipt_apply").click().run()
    app.date_input(key="declared_event_1_0_DIVIDEND_date").set_value(date(2026, 11, 2)).run()
    for index in range(2):
        app.selectbox(key=f"declared_event_1_observation_{index}_disposition").set_value("LINK_EVENT").run()
        app.selectbox(key=f"declared_event_1_observation_{index}_event").set_value("event-001").run()
    assert len(app.checkbox) == 4 and all(not value.value for value in app.checkbox)
    for value in app.checkbox: value.check()
    app.run()
    app.checkbox(key="declared_report_confirm").check().run()
    app.button(key="declared_report_calculate").click().run()
    assert not app.exception and not app.error and app.metric[0].value == "278.00"
    assert calls == ["prepare", "hint", "revalidate"]
    app.number_input(key="declared_event_1_0_DIVIDEND_withholding_usd").set_value(2.).run()
    assert not app.metric and len(app.checkbox) == 4 and all(not value.value for value in app.checkbox)


def test_failed_explicit_hint_read_discards_preparation_without_exposing_private_details(local, monkeypatch):
    app, calls, item = local()
    select(app, item)
    def fail(*args): raise ValueError("private-original-receipt")
    monkeypatch.setattr(hint_panel, "read_hint", fail)
    app.button(key="declared_event_1_receipt_apply").click().run()
    assert not app.exception and app.error and not app.metric
    assert "private-original" not in app.error[0].value
    app.run()
    assert not app.number_input and not app.checkbox
