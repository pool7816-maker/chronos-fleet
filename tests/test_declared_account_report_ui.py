"""Actual Streamlit button flows with synthetic uploads and DB/network blocked."""
import socket
import sqlite3

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from research_observations import encode
from tests.test_declared_account_report import opening, followup, paired_followup, NOW

SCRIPT = ("import streamlit as st\nfrom ui.declared_account_report_panel import render_declared_account_report_panel\n"
          f"render_declared_account_report_panel(st, reviewed_at={NOW!r})\n")


class Upload:
    def __init__(self, value):
        self.raw = encode(value)
        self.size = len(self.raw)

    def getvalue(self):
        return self.raw


@pytest.fixture
def blocked(monkeypatch):
    def deny(*args, **kwargs): pytest.fail("passive/offline panel touched DB/network")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)


def test_empty_load_and_source_change_never_select_account_or_read_db(blocked):
    app = AppTest.from_string(SCRIPT).run(timeout=15)
    assert not app.exception and not app.metric and not app.get("file_uploader")
    assert app.radio(key="declared_report_opening_source").value == "UNSELECTED"
    app.radio(key="declared_report_opening_source").set_value("STORED_VERSION").run()
    assert not app.exception and app.button(key="declared_report_history_load")
    assert not app.selectbox and not app.metric


def test_explicit_calculation_and_changed_or_bad_upload_hides_previous_result(blocked, monkeypatch):
    files = {"declared_report_opening_upload": Upload(opening()), "declared_report_followup_upload": Upload(followup())}
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: files.get(kwargs["key"]))
    app = AppTest.from_string(SCRIPT).run(timeout=15)
    app.radio(key="declared_report_opening_source").set_value("REVIEW_FILE").run()
    assert not app.exception and not app.metric and app.button(key="declared_report_calculate").disabled
    app.checkbox(key="declared_report_confirm").check()
    app.button(key="declared_report_calculate").click().run(timeout=15)
    assert not app.exception and app.metric[0].value == "374.00"
    assert any("QQQ 비교 자료가 없어" in item.value for item in app.info)
    assert len(app.get("download_button")) == 3
    changed = followup()
    changed["sessions"][-1]["prices"]["QQQ"] = 103.
    files["declared_report_followup_upload"] = Upload(changed)
    app.run()
    assert not app.exception and not app.metric and len(app.get("download_button")) == 2
    app.button(key="declared_report_calculate").click().run()
    assert not app.exception and app.metric[0].value == "376.00"
    files["declared_report_followup_upload"] = Upload({"private-note": "not-a-followup"})
    app.button(key="declared_report_calculate").click().run()
    assert not app.exception and app.error and not app.metric
    assert "private-note" not in app.error[0].value


def test_missing_confirmation_lists_waiting_items_without_performance(blocked, monkeypatch):
    value = followup()
    value["confirmations"]["actual_costs_and_dates"] = False
    files = {"declared_report_opening_upload": Upload(opening()), "declared_report_followup_upload": Upload(value)}
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: files.get(kwargs["key"]))
    app = AppTest.from_string(SCRIPT).run(timeout=15)
    app.radio(key="declared_report_opening_source").set_value("REVIEW_FILE").run()
    app.checkbox(key="declared_report_confirm").check()
    app.button(key="declared_report_calculate").click().run()
    assert not app.exception and not app.metric and any("실제 비용" in item.value for item in app.info)


def test_qqq_reference_is_optional_and_an_oversized_replacement_hides_result(blocked, monkeypatch):
    files = {"declared_report_opening_upload": Upload(opening()), "declared_report_followup_upload": Upload(paired_followup())}
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: files.get(kwargs["key"]))
    app = AppTest.from_string(SCRIPT).run(timeout=15)
    app.radio(key="declared_report_opening_source").set_value("REVIEW_FILE").run()
    app.checkbox(key="declared_report_confirm").check()
    app.button(key="declared_report_calculate").click().run()
    assert not app.exception and any(item.label.startswith("QQQ+선언 현금") and item.value == "0.00" for item in app.metric)
    files["declared_report_followup_upload"].size = 4_000_001
    app.run()
    assert not app.exception and app.error and not app.metric and len(app.get("download_button")) == 2


def test_pinned_stored_selection_requires_click_and_never_uses_newest_implicitly(blocked, monkeypatch):
    import ui.declared_account_report_panel as panel
    calls = []
    version = {"request_id": "synthetic-version", "version": 2, "as_of_date": "2026-10-30", "recorded_at": NOW}
    monkeypatch.setattr(panel, "_stored_list", lambda: calls.append("list") or {"recent_versions": [version], "truncated": False})
    monkeypatch.setattr(panel, "_stored_version", lambda ident, now: calls.append(ident) or {"document": opening(), "storage": version})
    app = AppTest.from_string(SCRIPT).run(timeout=15)
    app.radio(key="declared_report_opening_source").set_value("STORED_VERSION").run()
    assert calls == []
    app.button(key="declared_report_history_load").click().run()
    assert calls == ["list"] and app.selectbox(key="declared_report_stored_id").value is None
    assert app.button(key="declared_report_stored_load").disabled
    app.selectbox(key="declared_report_stored_id").set_value("synthetic-version").run()
    assert calls == ["list"]
    app.button(key="declared_report_stored_load").click().run()
    assert calls == ["list", "synthetic-version"] and len(app.get("download_button")) == 2
    assert not app.exception and not app.metric
