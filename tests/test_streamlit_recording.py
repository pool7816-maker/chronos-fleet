"""Disposable API_ONLY installation; authenticated ASGI, no operating DB/network."""
from contextvars import Context
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
import database
import platform_api_core as core
import platform_portfolio_commands as manage
from platform_api import AccessPolicy, create_app
from streamlit_recording import (HTTPSAPI, Journal, RecordingClient, RecordingError,
                                 canonical, digest, require_local_ui)
from tests.test_platform_api import OWNER, ORIGIN, asgi, write_headers
from tests.test_record_admission import installed
from write_authority import legacy_interface, service_scope


class APITransport:
    def __init__(self, app):
        self.app, self.calls, self.lose_response = app, [], False
        self.headers = write_headers()
        self.fail_effect = False

    def __call__(self, path, body=None):
        self.calls.append((path, body))
        async def query_app(scope, receive, send):
            url = urlsplit(scope["path"])
            scope = {**scope, "path": url.path, "raw_path": url.path.encode(), "query_string": url.query.encode()}
            await self.app(scope, receive, send)
        # An HTTP server is a separate process/context from legacy_interface.
        status, _, raw = Context().run(lambda: asgi(query_app, path, "GET" if body is None else "POST",
                                                  self.headers, b"" if body is None else canonical(body).encode()))
        value = json.loads(raw)
        if (self.lose_response and path in {"/api/v1/commands", "/api/v1/records"}) or (self.fail_effect and path.endswith("/effects")):
            raise RecordingError("CONNECTION_UNCERTAIN")
        if status != 200:
            raise RecordingError(value["code"], value["message"])
        return value


@pytest.fixture
def client(installed, tmp_path):
    gate = SimpleNamespace(require_ready=lambda _: {"synthetic": True}, status=lambda: {"allowed": True})
    transport = APITransport(create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=True, backup_gate=gate))
    return RecordingClient(transport, Journal(tmp_path / "requests", "a" * 64))


def seed_trade(*, group=False):
    day = database.kst_today().isoformat()
    # Actual total is already correct; only the stored share count is wrong.
    legs = [{"date": day, "ticker": "BAC", "action": "BUY", "quantity": .3, "price": 40.,
             "amount_krw": 162000., "memo": "[INVEST] original raw memo", "leg_type": "ASSET"},
            {"date": day, "ticker": "CASH", "action": "SELL", "quantity": 121., "price": 1.,
             "amount_krw": 163350., "memo": "actual cash including fee", "leg_type": "AUTO_CASH"},
            {"date": day, "ticker": "CASH", "action": "BUY", "quantity": 121., "price": 1.,
             "amount_krw": 163350., "memo": "actual external funding", "leg_type": "EXTERNAL_CASH"}]
    with service_scope("API"), database.db_session(write=True) as con:
        if group:
            target = {"kind": "TRADE_GROUP", "trade_group_id": database.create_trade_group(con, legs)}
        else:
            first = legs[0]
            row = con.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo) VALUES(?,?,?,?,?,?,?)",
                              tuple(first[k] for k in ("date", "ticker", "action", "quantity", "price", "amount_krw", "memo")))
            target = {"kind": "LEGACY_TRADE", "trade_id": row.lastrowid}
            con.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo) VALUES(?, 'CASH','SELL',121,1,163350,'[자동현금동기화] BAC')", (day,))
    return target


def dividend():
    return {"date": database.kst_today().isoformat(), "source_ticker": "KMLM", "net_cash_usd": 9., "fx_rate": 1350.}


@pytest.mark.parametrize("group", [False, True])
def test_bac_quantity_correction_preserves_real_totals_cash_ids_and_audit(client, group):
    target = seed_trade(group=group)
    with legacy_interface():
        context = client.target(target)
        before = context["value"]["rows"]
        with database.db_session() as con:
            assert con.execute("PRAGMA query_only").fetchone()[0] == 1
        with pytest.raises(PermissionError):
            with service_scope("API"):
                pytest.fail("Streamlit must never grant itself a writer channel")
        preview = client.preview("TRADE_GROUP_REVISE", {"changes": {"quantity": 3.}, "reason": "실제 체결 수량 정정"},
                                 target, context=context)
        result = client.submit(preview)
        assert result["receipt"]["saved"] and result["refresh"]["status"] == "partial"
        after = client.target(target)["value"]["rows"]
        expected = [dict(row) for row in before]
        expected[0]["quantity"] = 3.
        assert after == expected  # Includes original IDs, raw memo, amount, date, cash.
        with database.db_session() as con:
            audit = con.execute("SELECT before_json,after_json FROM platform_command_audit").fetchone()
            assert json.loads(audit[0])["rows"] == before
            assert json.loads(audit[1])["rows"] == after
            assert con.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == (3 if group else 2)
            if not group:
                assert con.execute("SELECT quantity,memo FROM trades WHERE ticker='CASH'").fetchone() == (121., "[자동현금동기화] BAC")


def test_linked_cash_only_changes_when_explicit_and_preserves_external_funding_constraint(client):
    target = seed_trade(group=True)
    body = {"changes": {"quantity": 3.}, "cash_changes": {"AUTO_CASH": {"quantity": 122., "amount_krw": 164700.}}, "reason": "확인"}
    with pytest.raises(RecordingError, match="EXTERNAL_CASH"):
        client.preview("TRADE_GROUP_REVISE", body, target)
    body["cash_changes"]["EXTERNAL_CASH"] = {"quantity": 122., "amount_krw": 164700.}
    result = client.submit(client.preview("TRADE_GROUP_REVISE", body, target))
    assert result["receipt"]["saved"]
    rows = client.target(target)["value"]["rows"]
    assert [(r["quantity"], r["amount_krw"]) for r in rows] == [(3., 162000.), (122., 164700.), (122., 164700.)]


def test_old_loaded_target_cannot_be_silently_rebased_onto_new_server_values(client):
    target = seed_trade()
    context = client.target(target)
    with service_scope("API"), database.db_session(write=True) as con:
        con.execute("UPDATE trades SET quantity=2 WHERE id=?", (target["trade_id"],))
    with pytest.raises(RecordingError) as exc:
        client.preview("TRADE_GROUP_REVISE", {"changes": {"quantity": 3.}, "reason": "확인"}, target, context=context)
    assert exc.value.code in {"STALE_RECORD_STATE", "STALE_TARGET"}
    assert not client.journal.directory.exists()


def test_dividend_readonly_preview_shared_validation_unknown_tax_and_saved_partial(client, installed):
    path = Path(installed["db_path"])
    before = path.read_bytes()
    preview = client.preview("DIVIDEND_RECORD", dividend(), {"kind": "NEW"})
    assert path.read_bytes() == before and not client.journal.directory.exists()
    assert preview["after"]["gross_usd"] is preview["after"]["withholding_usd"] is None
    with legacy_interface():
        result = client.submit(preview)
    assert result["receipt"]["saved"] and result["refresh"]["status"] == "partial"
    assert result["receipt"]["facts"]["gross_usd"] is None
    with database.db_session() as con:
        assert con.execute("SELECT ticker,action,quantity,amount_krw,leg_type FROM trades").fetchall() == [("CASH", "BUY", 9., 12150., "DIVIDEND")]


@pytest.mark.parametrize("change", [{"fx_rate": 0}, {"net_cash_usd": -1}, {"gross_usd": 10.},
                                   {"gross_usd": 10., "withholding_usd": 0.}, {"fx_rate": 1e308}, {"source_ticker": ""}])
def test_dividend_preview_invalid_values_never_mutate_or_stage(client, installed, change):
    before = Path(installed["db_path"]).read_bytes()
    with pytest.raises(RecordingError):
        client.preview("DIVIDEND_RECORD", {**dividend(), **change}, {"kind": "NEW"})
    assert Path(installed["db_path"]).read_bytes() == before and client.journal.pending() is None


def test_commit_then_response_loss_survives_new_client_and_recovers_without_duplicate(client):
    preview = client.preview("DIVIDEND_RECORD", dividend(), {"kind": "NEW"})
    client.transport.lose_response = True
    with pytest.raises(RecordingError):
        client.submit(preview)
    pending = client.journal.pending()
    assert pending["body"] == dividend()
    replacement = RecordingClient(client.transport, Journal(client.journal.directory, client.journal.binding))
    with pytest.raises(RecordingError) as exc:
        replacement.submit(preview)
    assert exc.value.code == "PENDING_REQUEST"
    result = replacement.recover()
    assert result["receipt"]["request_id"] == pending["request_id"] and replacement.journal.pending() is None
    with database.db_session() as con:
        assert con.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 1


def test_exact_resend_uses_same_id_even_after_backup_outage(client):
    preview = client.preview("DIVIDEND_RECORD", dividend(), {"kind": "NEW"})
    client.transport.lose_response = True
    with pytest.raises(RecordingError):
        client.submit(preview)
    first_id = client.journal.pending()["request_id"]
    client.transport.lose_response = False
    client.transport.fail_effect = True
    def unavailable(_):
        raise core.APIError("BACKUP_NOT_READY", "expired", 503)
    client.transport.app = create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=True,
                                      backup_gate=SimpleNamespace(require_ready=unavailable))
    # The second call is an exact committed replay; no new financial event.
    result = client.recover(resend=True)
    assert result["receipt"]["request_id"] == first_id and result["refresh"]["status"] == "partial"
    assert [body["request_id"] for path, body in client.transport.calls if path == "/api/v1/commands"] == [first_id, first_id]
    with database.db_session() as con:
        assert con.execute("SELECT COUNT(*) FROM platform_command_receipt").fetchone()[0] == 1


def test_backup_gate_and_auth_refuse_saves_without_local_bypass(client, installed):
    preview = client.preview("DIVIDEND_RECORD", dividend(), {"kind": "NEW"})
    def deny(_):
        raise core.APIError("BACKUP_NOT_READY", "expired", 503)
    gate = SimpleNamespace(require_ready=deny)
    client.transport.app = create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=True, backup_gate=gate)
    with pytest.raises(RecordingError) as exc:
        client.submit(preview)
    assert exc.value.code == "BACKUP_NOT_READY" and client.journal.pending() is None
    client.transport.headers = [(k, v) for k, v in write_headers() if k != b"origin"]
    with pytest.raises(RecordingError) as exc:
        client.submit(preview)
    assert exc.value.code == "WRITE_ORIGIN_REQUIRED"
    with database.db_session() as con:
        assert con.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 0


def test_receipt_mismatch_never_clears_pending_and_journal_failure_never_denies_saved_receipt(client, monkeypatch):
    preview = client.preview("DIVIDEND_RECORD", dividend(), {"kind": "NEW"})
    real = client.transport
    def bad(path, body=None):
        value = real(path, body)
        if path == "/api/v1/commands":
            value["receipt"]["request"]["body"]["net_cash_usd"] = 99
        return value
    client.transport = bad
    with pytest.raises(RecordingError) as exc:
        client.submit(preview)
    assert exc.value.code == "RECEIPT_MISMATCH" and client.journal.pending()
    client.transport = real
    monkeypatch.setattr(client.journal, "finish", lambda *a, **k: (_ for _ in ()).throw(OSError("private details")))
    result = client.recover()
    assert result["receipt"]["saved"] and result["journal_warning"] and client.journal.pending()


def test_foreign_or_corrupt_journal_blocks_new_financial_posts(client):
    preview = client.preview("DIVIDEND_RECORD", dividend(), {"kind": "NEW"})
    client.transport.lose_response = True
    with pytest.raises(RecordingError):
        client.submit(preview)
    replacement = RecordingClient(client.transport, Journal(client.journal.directory, "foreign"))
    with pytest.raises(RecordingError) as exc:
        replacement.journal.pending()
    assert exc.value.code == "JOURNAL_INTEGRITY"
    next(client.journal.directory.glob("*.request.json")).write_text("[]", encoding="utf-8")
    with pytest.raises(RecordingError):
        client.journal.pending()


def test_final_cas_rejects_changed_ledger_and_uncertain_auth_denial_keeps_original_request(client):
    target = seed_trade()
    context = client.target(target)
    preview = client.preview("TRADE_GROUP_REVISE", {"changes": {"quantity": 3.}, "reason": "정정"}, target, context=context)
    with service_scope("API"), database.db_session(write=True) as con:
        con.execute("UPDATE trades SET quantity=2 WHERE id=?", (target["trade_id"],))
    with pytest.raises(RecordingError) as exc:
        client.submit(preview)
    assert exc.value.code in {"STALE_RECORD_STATE", "STALE_TARGET"} and client.journal.pending() is None
    preview = client.preview("DIVIDEND_RECORD", dividend(), {"kind": "NEW"})
    client.transport.lose_response = True
    with pytest.raises(RecordingError):
        client.submit(preview)
    pending = client.journal.pending()
    client.transport.lose_response = False
    client.transport.headers = [(key, b"intruder" if key == b"tailscale-user-login" else value) for key, value in write_headers()]
    with pytest.raises(RecordingError) as exc:
        client.recover(resend=True)
    assert exc.value.code == "UNAUTHORIZED" and client.journal.pending() == pending


def test_installed_client_binds_same_host_database_and_runtime_config_without_io(client, installed, monkeypatch, tmp_path):
    import host_config
    import server_runtime
    config = {"schema_version": 2, "owner_login": OWNER, "origin": ORIGIN, "port": 8765,
              "db_path": installed["db_path"], "writes_enabled": True}
    monkeypatch.setattr(server_runtime, "load", lambda: dict(config))
    created = RecordingClient.installed()
    expected = __import__("hashlib").sha256(json.dumps(config, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert created.transport.expected_config_sha256 == expected
    assert not created.journal.directory.exists()
    calls = []
    def wrong_runtime(path, body=None):
        calls.append(path)
        return {"service": "chronos.platform.api.v1", "runtime": {"contract": "chronos.server_instance.v1", "config_sha256": "f" * 64}}
    monkeypatch.setattr(created.transport, "_request", wrong_runtime)
    with pytest.raises(RecordingError) as exc:
        created.transport("/api/v1/commands", {"anything": "must not reach server"})
    assert exc.value.code == "SERVER_BINDING_MISMATCH" and calls == ["/api/v1/health"]
    config["db_path"] = str(tmp_path / "other.db")
    with pytest.raises(RecordingError):
        RecordingClient.installed()
    config["db_path"] = installed["db_path"]
    monkeypatch.setenv("CHRONOS_FORCE_READ_ONLY", "1")
    with pytest.raises(RecordingError):
        RecordingClient.installed()


def test_saved_outcome_corruption_blocks_future_records(client):
    result = client.submit(client.preview("DIVIDEND_RECORD", dividend(), {"kind": "NEW"}))
    path = client.journal.directory / (result["receipt"]["request_id"] + ".outcome.json")
    value = json.loads(path.read_text(encoding="utf-8"))
    value["receipt"]["request"]["body"]["net_cash_usd"] = 99
    path.write_text(canonical(value), encoding="utf-8")
    with pytest.raises(RecordingError) as exc:
        client.journal.pending()
    assert exc.value.code == "JOURNAL_INTEGRITY"


@pytest.mark.parametrize("resend", [False, True])
def test_stale_recovery_screen_cannot_operate_on_another_tabs_new_request(client, resend):
    first = client.preview("DIVIDEND_RECORD", dividend(), {"kind": "NEW"})
    client.transport.lose_response = True
    with pytest.raises(RecordingError):
        client.submit(first)
    displayed_request = client.journal.pending()
    client.recover(expected_request=displayed_request)  # Another tab resolves the first.
    second = client.preview("DIVIDEND_RECORD", {**dividend(), "net_cash_usd": 10.}, {"kind": "NEW"})
    with pytest.raises(RecordingError):
        client.submit(second)
    new_request = client.journal.pending()
    before_calls = len(client.transport.calls)
    with pytest.raises(RecordingError) as exc:
        client.recover(resend=resend, expected_request=displayed_request)
    assert exc.value.code == "PENDING_CHANGED" and len(client.transport.calls) == before_calls
    assert client.journal.pending() == new_request


def test_reviewed_target_and_preview_are_bound_to_the_same_installation(client, tmp_path):
    target = seed_trade()
    loaded = client.target(target)
    body = {"changes": {"quantity": 3.}, "reason": "정정"}
    preview = client.preview("TRADE_GROUP_REVISE", body, target, context=loaded)
    replacement = RecordingClient(client.transport, Journal(tmp_path / "another-installation", "different-binding"))
    before_calls = len(client.transport.calls)
    with pytest.raises(RecordingError) as exc:
        replacement.preview("TRADE_GROUP_REVISE", body, target, context=loaded)
    assert exc.value.code == "PREVIEW_BINDING_MISMATCH"
    with pytest.raises(RecordingError) as exc:
        replacement.submit(preview)
    assert exc.value.code == "PREVIEW_BINDING_MISMATCH"
    assert len(client.transport.calls) == before_calls and not replacement.journal.directory.exists()


def test_malformed_effect_does_not_turn_a_verified_financial_save_into_failure(client):
    real = client.transport
    def malformed(path, body=None):
        if path.endswith("/effects"):
            return {"request_id": "wrong", "status": []}
        return real(path, body)
    client.transport = malformed
    result = client.submit(client.preview("DIVIDEND_RECORD", dividend(), {"kind": "NEW"}))
    assert result["receipt"]["saved"] and result["refresh"]["status"] == "partial"
    assert client.journal.pending() is None


@pytest.mark.parametrize("address,headers,cors,xsrf", [
    ("0.0.0.0", {"Host": "localhost:8501", "Origin": "http://localhost:8501"}, True, True),
    ("127.0.0.1", {"Host": "evil.example", "Origin": "http://evil.example"}, True, True),
    ("127.0.0.1", {"Host": "127.0.0.1:8501", "Origin": "http://evil.example"}, True, True),
    ("127.0.0.1", {"Host": "127.0.0.1:8501", "Origin": "http://127.0.0.1:8501", "X-Forwarded-For": "evil"}, True, True),
    ("127.0.0.1", {"Host": "localhost:8501", "Origin": "http://localhost:8501"}, False, True),
    ("127.0.0.1", {"Host": "localhost:8501", "Origin": "http://localhost:8501"}, True, False),
])
def test_bridge_requires_actual_loopback_listener_and_local_websocket_origin(address, headers, cors, xsrf):
    with pytest.raises(RecordingError):
        require_local_ui(address, headers, cors=cors, xsrf=xsrf)


def test_https_transport_never_forges_identity_uses_tls_no_redirect_proxy_or_raw_error(monkeypatch):
    import requests
    calls = []
    class FakeResponse:
        status_code = 200
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def iter_content(self, _): yield b'{"ok":true}'
    class FakeSession:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def request(self, method, url, **kwargs):
            calls.append((self.trust_env, method, url, kwargs))
            return FakeResponse()
    monkeypatch.setattr(requests, "Session", FakeSession)
    assert HTTPSAPI(ORIGIN)("/api/v1/commands", {"x": 1}) == {"ok": True}
    trust, method, url, options = calls[0]
    assert trust is False and method == "POST" and url == ORIGIN + "/api/v1/commands"
    assert options["verify"] is True and options["allow_redirects"] is False
    assert "tailscale-user-login" not in {key.lower() for key in options["headers"]}
    assert options["headers"]["Origin"] == ORIGIN and options["headers"]["X-Chronos-Confirm"] == "record"
    def fail(*a, **k): raise requests.ConnectionError("secret private response")
    monkeypatch.setattr(FakeSession, "request", fail)
    with pytest.raises(RecordingError) as exc:
        HTTPSAPI(ORIGIN)("/api/v1/health")
    assert "secret" not in str(exc.value) and ORIGIN not in str(exc.value)
