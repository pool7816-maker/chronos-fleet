"""Real Streamlit event/rerun tests, synthetic API and an isolated request journal."""
from pathlib import Path
import socket
import sqlite3

from streamlit.testing.v1 import AppTest

from streamlit_recording import RecordingClient, Journal, digest, RecordingError
import ui.streamlit_recording_panel as panel


DIVIDEND_SCRIPT = "import streamlit as st\nfrom ui.streamlit_recording_panel import render_api_dividend_panel\nrender_api_dividend_panel(st)\n"
TRADE_SCRIPT = "import streamlit as st\nfrom ui.streamlit_recording_panel import render_api_trade_editor\nrender_api_trade_editor(st,1,'')\n"


class FakeAPI:
    def __init__(self): self.calls = []
    def __call__(self, path, body=None):
        self.calls.append((path, body))
        if path.startswith("/api/v1/manage/target"):
            return {"target": {"kind": "NEW"}, "target_sha256": "b" * 64, "record_state": {"state_token": "a" * 64}}
        if path == "/api/v1/command-preview":
            return {"request": body, "before": None, "after": body["body"], "notice": "검토"}
        if path == "/api/v1/commands":
            return {"receipt": {"saved": True, "request_id": body["request_id"], "request": body, "request_sha256": digest(body)}}
        return {"request_id": self.calls[-2][1]["request_id"], "status": "partial"}


def test_empty_load_and_rerun_make_no_database_network_or_journal(monkeypatch, tmp_path):
    def forbidden(*a, **k): raise AssertionError("Implicit I/O")
    monkeypatch.setattr(sqlite3, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(panel, "_client", forbidden)
    for script in (DIVIDEND_SCRIPT, TRADE_SCRIPT):
        app = AppTest.from_string(script).run(timeout=15)
        assert not app.exception
        app.run()
        assert not app.exception
    assert not list(tmp_path.iterdir())


def test_dividend_confirmation_is_bound_to_exact_preview_and_saved_once(monkeypatch, tmp_path):
    api = FakeAPI()
    client = RecordingClient(api, Journal(tmp_path / "requests", "a" * 64))
    monkeypatch.setattr(panel, "_client", lambda st: client)
    app = AppTest.from_string(DIVIDEND_SCRIPT).run(timeout=15)
    assert app.number_input(key="api_dividend_net").value is None
    assert app.number_input(key="api_dividend_fx").value is None
    assert not app.checkbox(key="api_dividend_tax_known").value
    app.text_input(key="api_dividend_ticker").set_value("KMLM")
    app.number_input(key="api_dividend_net").set_value(9.)
    app.number_input(key="api_dividend_fx").set_value(1350.)
    app.button(key="api_dividend_preview").click().run()
    assert not app.exception and len(api.calls) == 2
    confirm = next(c for c in app.checkbox if c.key.startswith("api_dividend_confirm_"))
    assert confirm.value is False and app.button(key="api_dividend_save").disabled
    confirm.check().run()
    app.number_input(key="api_dividend_net").set_value(10.).run()
    assert not app.exception and not [b for b in app.button if b.key == "api_dividend_save"]
    app.button(key="api_dividend_preview").click().run()
    confirm = next(c for c in app.checkbox if c.key.startswith("api_dividend_confirm_"))
    assert not confirm.value
    confirm.check().run()
    app.button(key="api_dividend_save").click().run()
    assert not app.exception and "기록 저장 완료" in app.success[0].value and "계산 반영 대기" in app.success[0].value
    assert app.button(key="api_dividend_preview").disabled
    app.run()
    assert sum(path == "/api/v1/commands" for path, _ in api.calls) == 1
    sent = next(body for path, body in api.calls if path == "/api/v1/commands")
    assert "gross_usd" not in sent["body"] and "withholding_usd" not in sent["body"]


def test_trade_editor_only_sends_changed_quantity_preserving_unselected_fields(monkeypatch, tmp_path):
    api = FakeAPI()
    real = api.__call__
    row = {"id": 1, "date": "2026-10-30", "ticker": "BAC", "action": "BUY", "quantity": .3,
           "price": 40., "amount_krw": 162000., "memo": "[INVEST] raw", "trade_group_id": None, "leg_type": None}
    def transport(path, body=None):
        if path.startswith("/api/v1/manage/target"):
            return {"target": {"kind": "LEGACY_TRADE", "trade_id": 1}, "value": {"rows": [row]},
                    "target_sha256": "b" * 64, "record_state": {"state_token": "a" * 64}}
        return real(path, body)
    client = RecordingClient(transport, Journal(tmp_path / "requests", "a" * 64))
    monkeypatch.setattr(panel, "_client", lambda st: client)
    app = AppTest.from_string(TRADE_SCRIPT).run(timeout=15)
    prefix = "api_trade_" + digest({"kind": "LEGACY_TRADE", "trade_id": 1})[:16]
    app.button(key=prefix + "_load").click().run()
    assert not app.exception
    quantity = next(w for w in app.number_input if w.label == "수량 (주)")
    quantity.set_value(3.)
    next(w for w in app.text_input if w.label == "정정 사유 메모").set_value("실제 수량 정정")
    app.button(key=prefix + "_preview").click().run()
    assert not app.exception
    body = api.calls[-1][1]["body"]
    assert body == {"changes": {"quantity": 3.}, "reason": "실제 수량 정정"}


def test_rejected_or_uncertain_save_requires_new_review_and_exposes_recovery(monkeypatch, tmp_path):
    api = FakeAPI()
    def fail(path, body=None):
        if path == "/api/v1/commands": raise RecordingError("CONNECTION_UNCERTAIN")
        return api(path, body)
    client = RecordingClient(fail, Journal(tmp_path / "requests", "a" * 64))
    monkeypatch.setattr(panel, "_client", lambda st: client)
    app = AppTest.from_string(DIVIDEND_SCRIPT).run(timeout=15)
    app.text_input(key="api_dividend_ticker").set_value("KMLM")
    app.number_input(key="api_dividend_net").set_value(9.)
    app.number_input(key="api_dividend_fx").set_value(1350.)
    app.button(key="api_dividend_preview").click().run()
    next(c for c in app.checkbox if c.key.startswith("api_dividend_confirm_")).check().run()
    app.button(key="api_dividend_save").click().run()
    assert not app.exception and app.error and client.journal.pending()
    app.run()
    assert not [b for b in app.button if b.key == "api_dividend_save"]
    app.button(key="api_dividend_preview").click().run()
    assert "미확인" in app.error[0].value


def test_page_routes_api_only_cases_through_panels_without_local_writes():
    import ast
    source = (Path(__file__).resolve().parents[1] / "pages/04_trades.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and ast.unparse(node.test) == "write_policy() != 'LEGACY'":
            names = {call.func.id for stmt in node.body for call in ast.walk(stmt)
                     if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)}
            found |= names & {"render_api_trade_editor", "render_api_dividend_panel"}
            assert not names & {"save_dividend", "update_trade", "delete_trade", "_sync_portfolio_after_ledger_change"}
    assert found == {"render_api_trade_editor", "render_api_dividend_panel"}
