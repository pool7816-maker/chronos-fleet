"""Same authenticated writer from read-only Streamlit; disposable actual SQLite."""
from copy import deepcopy
import json
import socket
import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

import database
from streamlit_recording import RecordingError, digest, RecordingClient, Journal
from tests.test_streamlit_recording import client
from tests.test_record_admission import installed
import ui.streamlit_recording_panel as panel


def trade():
    return dict(date=database.kst_today().isoformat(), ticker="QQQM", action="BUY", trade_type="INVEST",
                quantity=2., price_usd=100., fee_usd=0., fx_rate=1350., new_deposit=False, memo="actual synthetic fill")


@pytest.fixture(autouse=True)
def no_network_refresh(monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, "synchronize_portfolio_dependents", lambda *a, **k: {"status":"partial"})
    monkeypatch.setattr(sync, "synchronize_policy_dependents", lambda *a, **k: {"status":"complete"})


def counts():
    with database.db_session() as con:
        return tuple(con.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                     for table in ("trades", "platform_record_receipt", "platform_command_receipt", "platform_command_audit"))


def test_new_trade_preview_is_readonly_and_response_loss_recovers_exact_v12_once(client):
    before = counts()
    from write_authority import legacy_interface
    with legacy_interface():
        preview = client.preview_trade(trade())
        assert counts() == before and len(preview["after"]["rows"]) == 2
        assert preview["after"]["rows"][1]["quantity"] == 200.
        client.transport.lose_response = True
        with pytest.raises(RecordingError): client.submit(preview)
        pending = client.journal.pending()
        assert pending["operation"] == "TRADE" and "command" not in pending and "contract_version" not in pending
        assert counts() == (2, 1, 0, 0)
        client.transport.lose_response = False
        saved = client.recover(resend=True, expected_request=pending)
        assert saved["receipt"]["request"] == pending and client.journal.pending() is None
        assert counts() == (2, 1, 0, 0)


@pytest.mark.parametrize("change", [{"fee_usd":None}, {"new_deposit":True,"trade_type":"REBAL"}, {"quantity":0}, {"fx_rate":0}])
def test_new_trade_unknown_fee_invalid_facts_never_stage_or_write(client, change):
    before = counts()
    with pytest.raises(RecordingError) as error:
        client.preview_trade({**trade(), **change})
    assert error.value.code == "INVALID_RECORD" and counts() == before and client.journal.pending() is None


@pytest.mark.parametrize("command,body", [
    ("EXTERNAL_CASH_RECORD", {"direction":"DEPOSIT","amount_usd":100.,"fx_rate":1350.}),
    ("AVAILABLE_CASH_CONFIRM", {"available_cash_usd":0.,"adjustment_type":"RECONCILIATION"}),
])
def test_cash_preview_and_commit_share_validation_and_receipt_contract(client, command, body):
    body = {("date" if command == "EXTERNAL_CASH_RECORD" else "as_of_date"):database.kst_today().isoformat(), **body}
    before = counts()
    preview = client.preview(command, body, {"kind":"NEW"})
    assert counts() == before
    saved = client.submit(preview)
    assert saved["receipt"]["saved"] and counts()[2:] == (1, 1)
    assert saved["receipt"]["request"]["body"] == body
    if command == "EXTERNAL_CASH_RECORD":
        assert preview["after"]["amount_krw"] == 135000.
    else:
        assert preview["after"]["ledger_adjustment_usd"] == 0.


def test_manual_observation_keeps_unknown_provenance_and_one_audited_value(client):
    day = database.kst_today().isoformat()
    provenance = dict(observation_date=None, publication_at=None, retrieved_at=None, source_ref=None, unknown_reason="원본 시각 미확인")
    body = dict(date=day, keyword="Bull-Bear Spread", value=0., provenance=provenance)
    target = dict(kind="INDICATOR_DATE", date=day, keyword=body["keyword"])
    result = client.submit(client.preview("MANUAL_OBSERVATION_SET", body, target))
    assert result["receipt"]["saved"] and counts() == (0, 0, 1, 1)
    state = client.target(target)["value"]
    assert state["provenance"] == provenance and state["rows"][0]["value"] == 0.


def test_record_preview_keeps_owner_origin_and_readonly_authority(client):
    from platform_api import AccessPolicy, create_app
    from tests.test_platform_api import OWNER, ORIGIN, asgi, write_headers
    import platform_api_core as core
    with database.db_session() as con:
        token=core.record_state(con)["state_token"]
    request={"operation":"TRADE","body":trade(),"expected_state_token":token}
    app=create_app(AccessPolicy(OWNER,ORIGIN),writes_enabled=False)
    for headers, expected in ((write_headers(),200),([],401),([h for h in write_headers() if h[0] != b'origin'],403)):
        status,_,_=asgi(app,"/api/v1/record-preview","POST",headers,json.dumps(request).encode())
        assert status==expected
    assert counts()==(0,0,0,0)


@pytest.mark.parametrize("render", ["render_api_trade_panel(st)", "render_api_external_cash_panel(st)",
    "render_api_available_cash_panel(st,'isolated')", "render_api_manual_panel(st,'Bull-Bear Spread')"])
def test_empty_panels_and_reruns_perform_no_db_or_network_io(monkeypatch, render):
    def deny(*a, **k): raise AssertionError("implicit I/O")
    monkeypatch.setattr(sqlite3, "connect", deny); monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(panel, "_client", deny)
    script = "import streamlit as st\nfrom ui.streamlit_recording_panel import *\n" + render
    app = AppTest.from_string(script).run(timeout=15)
    assert not app.exception
    app.run()
    assert not app.exception and not [v for v in app.button if v.key.endswith("_save")]
    for widget in app.number_input:
        assert widget.value is None


def test_trade_ui_requires_actual_zero_fee_and_input_change_cancels_confirmation(monkeypatch, tmp_path):
    calls = []
    def transport(path, body=None):
        calls.append((path, body))
        if path.startswith("/api/v1/manage/target"):
            return {"target":{"kind":"NEW"}, "record_state":{"state_token":"a"*64}}
        if path == "/api/v1/record-preview":
            return {"request":deepcopy(body), "before":None, "after":body["body"], "notice":"검토"}
        pytest.fail("no save authorized")
    monkeypatch.setattr(panel, "_client", lambda st: RecordingClient(transport, Journal(tmp_path / "requests", "a"*64)))
    app = AppTest.from_string("import streamlit as st\nfrom ui.streamlit_recording_panel import render_api_trade_panel\nrender_api_trade_panel(st)").run()
    app.text_input(key="api_new_trade_ticker").set_value("QQQM")
    app.selectbox(key="api_new_trade_action").set_value("BUY")
    app.selectbox(key="api_new_trade_type").set_value("INVEST")
    for key, value in (("quantity",2.),("price",100.),("fx",1350.)):
        app.number_input(key="api_new_trade_"+key).set_value(value)
    app.run()
    assert app.button(key="api_new_trade_preview").disabled and not calls
    assert not app.checkbox(key="api_new_trade_deposit").value
    app.number_input(key="api_new_trade_fee").set_value(0.)
    app.button(key="api_new_trade_preview").click().run()
    assert not app.exception and not app.button(key="api_new_trade_preview").disabled
    confirm = next(c for c in app.checkbox if c.key.startswith("api_new_trade_confirm_"))
    assert not confirm.value
    confirm.check().run()
    app.number_input(key="api_new_trade_quantity").set_value(3.).run()
    assert not app.exception and not [b for b in app.button if b.key == "api_new_trade_save"]


def test_reviewed_startpoint_ui_saves_only_append_only_candidate_inside_expander(client, monkeypatch):
    from datetime import date, datetime
    import platform_startpoint_commands as start
    monkeypatch.setattr(start,"now_utc",lambda:datetime.fromisoformat("2026-11-03T00:00:00+00:00"))
    monkeypatch.setattr(panel,"_client",lambda st:client)
    script="import streamlit as st\nfrom ui.account_startpoint_panel import render_account_startpoint_panel\nrender_account_startpoint_panel(st,reviewed_at='2026-11-03T00:00:00+00:00',enable_storage=True)"
    app=AppTest.from_string(script).run()
    assert not app.exception and client.transport.calls==[]
    app.date_input(key="startpoint_date").set_value(date(2026,10,30))
    app.number_input(key="startpoint_cash").set_value(100.)
    app.radio(key="startpoint_holding_state").set_value("CASH_ONLY")
    app.radio(key="startpoint_pending_state").set_value("NONE")
    app.radio(key="startpoint_source_kind").set_value("USER_DECLARED")
    for key in ("cash","close","scope","reviewed"):app.checkbox(key="startpoint_check_"+key).check()
    app.button(key="startpoint_review").click().run()
    assert not app.exception and counts()==(0,0,0,0)
    app.button(key="api_startpoint_preview").click().run()
    assert not app.exception and counts()==(0,0,0,0)
    next(c for c in app.checkbox if c.key.startswith("api_startpoint_confirm_")).check().run()
    app.button(key="api_startpoint_save").click().run()
    assert not app.exception and counts()==(0,0,1,1) and "별도 계산 없음" in app.success[-1].value
    app.button(key="api_startpoint_history_load").click().run()
    assert not app.exception and len(app.selectbox(key="api_startpoint_history_id").options)==1


def test_manual_partial_timestamp_is_not_silently_discarded(monkeypatch):
    from datetime import date
    def deny(*a,**k):pytest.fail("partial timestamp must not request a preview")
    monkeypatch.setattr(panel,"_client",deny)
    prefix="api_manual_"+digest("ISM_MANUFACTURING")[:12]
    script="import streamlit as st\nfrom ui.streamlit_recording_panel import render_api_manual_panel\nrender_api_manual_panel(st,'ISM_MANUFACTURING')"
    app=AppTest.from_string(script).run()
    app.number_input(key=prefix+"_value").set_value(50.)
    app.text_input(key=prefix+"_unknown").set_value("공개 시각 미확인")
    app.date_input(key=prefix+"_publication_at_date").set_value(date(2026,10,30)).run()
    assert not app.exception and app.warning and app.button(key=prefix+"_preview").disabled
