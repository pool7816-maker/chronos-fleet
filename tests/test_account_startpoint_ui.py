"""Standalone Streamlit preview with no operating inputs or persistence."""
from datetime import date
import socket
import sqlite3

from streamlit.testing.v1 import AppTest


SCRIPT = "import streamlit as st\nfrom ui.account_startpoint_panel import render_account_startpoint_panel\nrender_account_startpoint_panel(st,reviewed_at='2026-11-03T00:00:00+00:00')\n"


def test_initial_load_empty_and_review_does_not_invent_zero_or_touch_db(monkeypatch):
    def deny(*a,**k):raise AssertionError("DB/network forbidden")
    monkeypatch.setattr(sqlite3,"connect",deny); monkeypatch.setattr(socket.socket,"connect",deny)
    app=AppTest.from_string(SCRIPT).run(timeout=15)
    assert not app.exception and not app.metric and not app.get("download_button")
    assert app.number_input(key="startpoint_cash").value is None
    assert app.date_input(key="startpoint_date").value is None
    app.button(key="startpoint_review").click().run()
    assert not app.exception and len(app.info)==6 and not app.metric


def test_explicit_cash_only_preview_then_changed_input_invalidates_output(monkeypatch):
    def deny(*a,**k):raise AssertionError("DB/network forbidden")
    monkeypatch.setattr(sqlite3,"connect",deny); monkeypatch.setattr(socket.socket,"connect",deny)
    app=AppTest.from_string(SCRIPT).run(timeout=15)
    app.date_input(key="startpoint_date").set_value(date(2026,10,30))
    app.number_input(key="startpoint_cash").set_value(150.)
    app.radio(key="startpoint_holding_state").set_value("CASH_ONLY")
    app.radio(key="startpoint_pending_state").set_value("NONE")
    app.radio(key="startpoint_source_kind").set_value("USER_DECLARED")
    for key in ("cash","close","scope","reviewed"):app.checkbox(key="startpoint_check_"+key).check()
    app.button(key="startpoint_review").click().run(timeout=15)
    assert not app.exception and app.metric[0].value=="150.00"
    assert len(app.get("download_button"))==1 and "저장되지" in app.success[0].value
    app.number_input(key="startpoint_cash").set_value(200.).run()
    assert not app.exception and not app.metric and not app.get("download_button")


def test_taxonomy_widgets_and_itemized_inputs_use_structured_fields():
    app=AppTest.from_string(SCRIPT).run(timeout=15)
    app.radio(key="startpoint_holding_state").set_value("ITEMIZED").run()
    app.radio(key="startpoint_pending_state").set_value("ITEMIZED").run()
    assert not app.exception
    assert app.number_input(key="startpoint_quantity_0").value is None
    assert app.selectbox(key="startpoint_pending_kind_0").value=="UNCONFIRMED"
    assert app.date_input(key="startpoint_due_0").value is None
