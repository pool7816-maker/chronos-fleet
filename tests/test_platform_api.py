"""Real SQLite/ASGI boundaries; no listener, production file or external calls."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid

import pytest
import database
import decision_journal
import platform_api_core as core
from platform_api import AccessPolicy, create_app
from schema_migrations import MIGRATIONS, apply_migrations, inspect_schema

OWNER = "owner@example.com"
ORIGIN = "https://chronos.example.ts.net"


def token():
    with database.db_session() as con:
        return core.record_state(con)["state_token"]


def envelope(operation="TRADE", **changes):
    body = {"date":database.kst_today().isoformat(),"ticker":"QQQM","action":"BUY",
        "quantity":2,"price_usd":100,"fee_usd":1,"fx_rate":1350,"trade_type":"INVEST","new_deposit":True}
    if operation=="CASH":
        body = {"date":database.kst_today().isoformat(),"cash_usd":0,"adjustment_type":"RECONCILIATION"}
    if operation=="DECISION":
        body = {"decision_date":database.kst_today().isoformat(),"intention":"HOLD",
            "timing":"CONTEMPORANEOUS","topic":"actions","thesis":"공개된 자료와 내 판단을 구분해 기록"}
    return {"request_id":str(uuid.uuid4()),"operation":operation,"expected_state_token":token(),
        "confirmed":True,"body":body,**changes}


@pytest.fixture(autouse=True)
def no_refresh_network(monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync,"synchronize_portfolio_dependents",lambda *a,**k:{"status":"partial","reason":"TEST_PENDING"})


@pytest.mark.parametrize("operation",["TRADE","CASH","DECISION"])
def test_receipt_and_record_atomic_idempotent_and_private(temp_db,operation,monkeypatch):
    request = envelope(operation)
    first = core.record(OWNER,request,writes_enabled=True)
    assert first["receipt"]["saved"] and not first["replayed"]
    # Same ID must still replay after calendar/day/state changes; do not validate a new event first.
    monkeypatch.setattr(decision_journal,"_clock",lambda:datetime.fromisoformat("2030-01-01T12:00:00+09:00"))
    second = core.record(OWNER,request,writes_enabled=True)
    assert second["replayed"] and first["receipt"]==second["receipt"]==core.get_receipt(OWNER,request["request_id"])
    assert temp_db.count("platform_record_receipt")==1
    assert temp_db.count("decision_event")== (1 if operation=="DECISION" else 0)
    assert temp_db.count("trades")== (3 if operation=="TRADE" else 0)
    with pytest.raises(core.APIError,match="저장 확인서가 없습니다"):
        core.get_receipt("someone@example.com",request["request_id"])


def test_record_uses_cash_legs_actual_fees_and_shared_type(temp_db):
    result = core.record(OWNER,envelope(),writes_enabled=True)
    with database.db_session() as con:
        rows = con.execute("SELECT ticker,action,quantity,amount_krw,leg_type,trade_group_id FROM trades ORDER BY id").fetchall()
    assert [r[:5] for r in rows]==[("QQQM","BUY",2.0,270000.0,"ASSET"),
        ("CASH","SELL",201.0,271350.0,"AUTO_CASH"),("CASH","BUY",201.0,271350.0,"EXTERNAL_CASH")]
    assert {r[5] for r in rows}=={result["receipt"]["facts"]["trade_group_id"]}
    assert result["refresh"]["status"]=="partial"
    assert result["receipt"]["derived_state_at_commit"]=="PENDING_REFRESH"


def test_changed_id_payload_rejected_and_legitimate_new_identical_trade_allowed(temp_db):
    request=envelope(); core.record(OWNER,request,writes_enabled=True)
    request["body"]["quantity"]=3
    with pytest.raises(core.APIError) as error:
        core.record(OWNER,request,writes_enabled=True)
    assert error.value.code=="REQUEST_ID_REUSED"
    request["body"]["quantity"]=2
    request.update(request_id=str(uuid.uuid4()),expected_state_token=token())
    core.record(OWNER,request,writes_enabled=True)
    assert temp_db.count("trades")==6 and temp_db.count("platform_record_receipt")==2


@pytest.mark.parametrize("operation",["TRADE","CASH","DECISION"])
def test_stale_screen_rejected_even_zero_cash_change_or_journal_only(temp_db,operation):
    stale=envelope()
    core.record(OWNER,envelope(operation),writes_enabled=True)
    with pytest.raises(core.APIError) as error:
        core.record(OWNER,stale,writes_enabled=True)
    assert error.value.code=="STALE_RECORD_STATE" and temp_db.count("platform_record_receipt")==1


@pytest.mark.parametrize("operation",["TRADE","CASH","DECISION"])
def test_receipt_insert_failure_rolls_back_facts_and_revision(temp_db,operation):
    before=token()
    with database.db_session(write=True) as con:
        con.execute("CREATE TRIGGER fail_receipt BEFORE INSERT ON platform_record_receipt "
                    "BEGIN SELECT RAISE(ABORT,'injected receipt failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        core.record(OWNER,envelope(operation),writes_enabled=True)
    assert temp_db.count("trades")==temp_db.count("decision_event")==temp_db.count("platform_record_receipt")==0
    assert temp_db.count("manual_indicators")==0 and token()==before


def test_commit_failure_rolls_back_receipt_and_never_refreshes(temp_db,monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync,"synchronize_portfolio_dependents",lambda *a,**k:pytest.fail("refresh before commit"))
    @contextmanager
    def failing_session():
        con=database.get_connection()
        try:
            con.execute("BEGIN IMMEDIATE"); yield con
            raise sqlite3.OperationalError("injected commit failure")
        finally:
            con.rollback(); con.close()
    monkeypatch.setattr(decision_journal,"_write_session",failing_session)
    with pytest.raises(sqlite3.OperationalError):
        core.record(OWNER,envelope(),writes_enabled=True)
    assert temp_db.count("trades")==temp_db.count("platform_record_receipt")==0


def test_two_devices_same_request_only_one_commit(temp_db):
    request=envelope()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:core.record(OWNER,request,writes_enabled=True),range(2)))
    assert sorted(r["replayed"] for r in results)==[False,True]
    assert results[0]["receipt"]==results[1]["receipt"]
    assert temp_db.count("trades")==3 and temp_db.count("platform_record_receipt")==1


def test_two_devices_different_requests_same_old_state_conflict(temp_db):
    requests=[envelope(),envelope()]
    def call(request):
        try:
            return core.record(OWNER,request,writes_enabled=True)
        except core.APIError as exc:
            return exc.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(call,requests))
    assert sum(isinstance(r,dict) for r in results)==1 and "STALE_RECORD_STATE" in results
    assert temp_db.count("platform_record_receipt")==1


def test_partial_refresh_never_inserts_again_or_retries_derivatives(temp_db,monkeypatch):
    import analyzers.mutation_sync as sync
    calls=[]
    def fail(*a,**k):
        calls.append(1); raise RuntimeError("sensitive internal details")
    monkeypatch.setattr(sync,"synchronize_portfolio_dependents",fail)
    request=envelope(); saved=core.record(OWNER,request,writes_enabled=True)
    assert saved["receipt"]["saved"] and saved["refresh"]["status"]=="partial"
    assert "sensitive" not in json.dumps(saved)
    assert core.record(OWNER,request,writes_enabled=True)["replayed"] and len(calls)==1


def test_caught_derivative_errors_not_exposed_in_response(temp_db,monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync,"synchronize_portfolio_dependents",lambda *a,**k:
        {"status":"partial","portfolio":{"error":"private SQL/path"}})
    result=core.record(OWNER,envelope(),writes_enabled=True)
    assert result["receipt"]["saved"] and result["refresh"]["status"]=="partial"
    assert "private SQL/path" not in core.canonical(result)


def test_cash_receipt_carries_confirmed_balance_and_zero_is_real(temp_db):
    request=envelope("CASH"); request["body"]["cash_usd"]=125
    first=core.record(OWNER,request,writes_enabled=True)
    assert first["receipt"]["facts"]["ledger_after_usd"]==125
    second=core.record(OWNER,envelope("CASH"),writes_enabled=True)
    assert second["receipt"]["facts"]["ledger_after_usd"]==0
    assert second["receipt"]["facts"]["ledger_adjustment_usd"]==-125
    assert temp_db.count("trades")==2


def test_optional_v12_ddl_failure_preserves_v11(temp_db,monkeypatch,tmp_path):
    from schema_migrations import Migration
    import api_receipt_schema
    path=tmp_path/"v11-to-v12.db"; sqlite3.connect(path).close()
    monkeypatch.setattr(database,"DB_PATH",str(path))
    database.init_db(); apply_migrations(backup=False,migrations=MIGRATIONS[:11])
    before=path.read_bytes()
    def fail(con):
        api_receipt_schema.apply(con)
        raise RuntimeError("injected v12 failure")
    broken=Migration(12,api_receipt_schema.NAME,api_receipt_schema.SQL,fail,api_receipt_schema.validate,False)
    with pytest.raises(RuntimeError,match="injected v12 failure"):
        apply_migrations(backup=False,migrations=(*MIGRATIONS[:11],broken))
    assert path.read_bytes()==before and inspect_schema().compatible


def test_schema_guard_tampering_blocks_api_records(temp_db):
    with database.db_session(write=True) as con:
        con.execute("DROP TRIGGER platform_record_receipt_no_update")
    with pytest.raises(core.APIError) as error:
        core.record(OWNER,envelope(),writes_enabled=True)
    assert error.value.code=="INCOMPATIBLE_SCHEMA" and temp_db.count("trades")==0


def test_v11_reads_compatible_missing_optional_does_not_create_schema(tmp_path,monkeypatch):
    path=tmp_path/"v11.db"; sqlite3.connect(path).close()
    monkeypatch.setenv("CHRONOS_ALLOW_LOCAL_DB","1"); monkeypatch.setattr(database,"DB_PATH",str(path))
    database.init_db(); apply_migrations(backup=False,migrations=MIGRATIONS[:11])
    before=hashlib.sha256(path.read_bytes()).hexdigest()
    with core.readonly_snapshot() as scope:
        capability=core._capability(scope.connection)
        assert capability["schema_version"]==11 and not capability["record_receipts_available"]
    with pytest.raises(core.APIError) as error:
        core.record(OWNER,envelope(),writes_enabled=True)
    assert error.value.code=="OPTIONAL_MIGRATION_REQUIRED" and inspect_schema().compatible
    assert hashlib.sha256(path.read_bytes()).hexdigest()==before
    old=[]
    with database.db_session() as con:
        old=con.execute("SELECT * FROM schema_migrations ORDER BY version").fetchall()
    apply_migrations(backup=False)
    with database.db_session() as con:
        assert con.execute("SELECT * FROM schema_migrations WHERE version<=11 ORDER BY version").fetchall()==old
    with database.db_session() as con:
        assert core._capability(con)["record_receipts_available"]


def test_missing_database_never_created_and_invalid_revision_not_zero(temp_db,monkeypatch):
    with database.db_session(write=True) as con:
        con.execute("DELETE FROM trades_revision")
    with core.readonly_snapshot() as scope:
        with pytest.raises(decision_journal.JournalUnavailable):
            core.record_state(scope.connection)
    missing=Path(temp_db.path).with_name("missing.db")
    monkeypatch.setattr(database,"DB_PATH",str(missing))
    with pytest.raises(Exception):
        with core.readonly_snapshot(): pass
    assert not missing.exists()


def test_briefing_is_one_snapshot_and_empty_not_failed_zero(temp_db,monkeypatch):
    before=hashlib.sha256(Path(temp_db.path).read_bytes()).hexdigest()
    trim = {"state":"UNAVAILABLE","reason":"판정 근거 확인 필요","rows":[]}
    monkeypatch.setattr(core,"_packet",lambda:{"portfolio":{"trim_judgment":trim}})
    result=core.read_briefing()
    assert result["atomic_database_snapshot"] and not result["external_network_used"]
    assert result["portfolio_trim"]==trim
    assert result["trades"]["state"]=="EMPTY" and result["decisions"]["state"]=="EMPTY"
    assert result["portfolio"]["found"] is False
    assert hashlib.sha256(Path(temp_db.path).read_bytes()).hexdigest()==before
    def swallow():
        try: database.get_connection().execute("SELECT * FROM missing_input")
        except sqlite3.Error: pass
        return {}
    monkeypatch.setattr(core,"_packet",swallow)
    from decision_snapshot import SnapshotError
    with pytest.raises(SnapshotError): core.read_briefing()


def test_concurrent_ledger_change_cannot_mix_snapshot(temp_db):
    with database.db_session() as con: con.execute("PRAGMA journal_mode=WAL")
    with core.readonly_snapshot() as scope:
        initial=core.record_state(scope.connection)
        con=sqlite3.connect(temp_db.path)
        try:
            con.execute("INSERT INTO trades(date,ticker,action,quantity,price) VALUES(?,?,?,?,?)",
                (database.kst_today().isoformat(),"QQQM","BUY",1,100)); con.commit()
        finally: con.close()
        assert core.record_state(scope.connection)==initial
        assert scope.connection.execute("SELECT COUNT(*) FROM trades").fetchone()[0]==0
    assert token()!=initial["state_token"]


def test_real_engine_read_on_empty_db_has_no_external_fallback(temp_db,monkeypatch):
    import requests
    import yfinance
    def forbid(*a,**k): pytest.fail("API snapshot must not download")
    monkeypatch.setattr(requests.Session,"request",forbid)
    monkeypatch.setattr(yfinance,"download",forbid)
    before=Path(temp_db.path).read_bytes()
    result=core.read_briefing()
    assert result["packet"] and result["portfolio"]["found"] is False
    assert result["capability"]["schema_version"]==MIGRATIONS[-1].version
    assert Path(temp_db.path).read_bytes()==before


@pytest.mark.parametrize("change",[{"confirmed":False},{"body":{"arbitrary_sql":"DROP TABLE trades"}},
    {"operation":"ORDER"},{"request_id":"bad"},{"expected_state_token":"bad"}])
def test_invalid_or_unconfirmed_request_no_write(temp_db,change):
    with pytest.raises(core.APIError): core.record(OWNER,envelope(**change),writes_enabled=True)
    assert temp_db.count("platform_record_receipt")==temp_db.count("trades")==0


def test_default_writes_disabled_and_receipt_immutable(temp_db):
    request=envelope()
    with pytest.raises(core.APIError) as error: core.record(OWNER,request)
    assert error.value.code=="WRITES_DISABLED"
    core.record(OWNER,request,writes_enabled=True)
    with database.db_session(write=True) as con:
        for sql in ("DELETE FROM platform_record_receipt","UPDATE platform_record_receipt SET operation='CASH'"):
            with pytest.raises(sqlite3.IntegrityError): con.execute(sql)


def asgi(app,path="/api/v1/health",method="GET",headers=None,body=b"",client="127.0.0.1"):
    pairs=[(b"host",b"chronos.example.ts.net"),(b"tailscale-user-login",OWNER.encode())] if headers is None else headers
    scope={"type":"http","asgi":{"version":"3.0"},"http_version":"1.1","method":method,
        "scheme":"http","path":path,"raw_path":path.encode(),"query_string":b"","root_path":"",
        "headers":pairs,"client":(client,1234),"server":("127.0.0.1",8765)}
    messages=[]
    async def run():
        sent=False
        response_complete=asyncio.Event()
        async def receive():
            nonlocal sent
            if not sent: sent=True; return {"type":"http.request","body":body,"more_body":False}
            await response_complete.wait()
            return {"type":"http.disconnect"}
        async def send(message):
            messages.append(message)
            if message["type"]=="http.response.body" and not message.get("more_body",False):
                response_complete.set()
        await app(scope,receive,send)
    asyncio.run(run())
    starts=[m for m in messages if m["type"]=="http.response.start"]
    assert len(starts)==1
    data=b"".join(m.get("body",b"") for m in messages if m["type"]=="http.response.body")
    return starts[0]["status"],dict(starts[0]["headers"]),data


def write_headers():
    return [(b"host",b"chronos.example.ts.net"),(b"tailscale-user-login",OWNER.encode()),
        (b"origin",ORIGIN.encode()),(b"content-type",b"application/json"),(b"x-chronos-confirm",b"record")]


def test_factory_and_health_no_db_network_or_implicit_activation(monkeypatch):
    monkeypatch.setattr(database,"get_connection",lambda:pytest.fail("startup DB I/O"))
    app=create_app(); assert asgi(app)[0]==503
    app=create_app(AccessPolicy(OWNER,ORIGIN)); status,headers,body=asgi(app)
    assert status==200 and json.loads(body)["database_verified"] is False
    assert headers[b"cache-control"]==b"no-store" and not json.loads(body)["writes_enabled"]


def test_briefing_attaches_broker_observation_only_for_authorized_reads(monkeypatch):
    import broker_current_portfolio
    import broker_refresh
    calls = []
    ledger = {"portfolio": {"found": True}, "atomic_database_snapshot": True}
    current = {"status": "CURRENT", "positions": [{"symbol": "TEST", "quantity": "1.23"}], "cash": []}
    marker = {"status": "AVAILABLE", "key": "a" * 64}

    def read_marker(**kwargs):
        assert kwargs == {"include_ledger": True}
        calls.append("refresh")
        return marker

    def read_broker():
        calls.append("broker")
        return current

    monkeypatch.setattr(core, "read_briefing", lambda: ledger)
    monkeypatch.setattr(broker_current_portfolio, "load_current_portfolio", read_broker)
    monkeypatch.setattr(broker_refresh, "read_refresh_marker", read_marker)
    app = create_app(AccessPolicy(OWNER, ORIGIN))
    assert asgi(app, "/api/v1/briefing", headers=[])[0] == 401
    assert calls == []
    status, headers, body = asgi(app, "/api/v1/briefing")
    assert status == 200 and headers[b"cache-control"] == b"no-store"
    assert json.loads(body) == {**ledger, "broker_current_portfolio": current, "broker_refresh": marker}
    assert calls == ["refresh", "broker"] and "broker_current_portfolio" not in ledger


def test_broker_activity_is_owner_only_and_bounded(monkeypatch):
    import ui.broker_activity_panel as panel

    row = {"provider": "toss", "day": "2026-11-10", "source": "토스 환전 통화별 관측",
           "basis": "결제일(KST)", "kind": "FX", "state": "통화별 환전 관측",
           "ticker": None, "action": "EXCHANGE_IN", "currency": "USD",
           "quantity": None, "price": None, "amount": "10", "net": "10", "krw": None}
    activity = {"rows": [{**row, "amount": str(index)} for index in range(31)],
                "through": row["day"], "published_at": "2026-11-11T01:00:00+09:00", "current": False}
    reads = []

    def load_activity():
        reads.append(True)
        return activity

    monkeypatch.setattr(panel, "load_broker_activity", load_activity)
    app = create_app(AccessPolicy(OWNER, ORIGIN))
    assert asgi(app, "/api/v1/broker-activity", headers=[])[0] == 401
    assert reads == []
    status, headers, body = asgi(app, "/api/v1/broker-activity")
    assert status == 200 and headers[b"cache-control"] == b"no-store"
    result = json.loads(body)
    assert result["through"] == row["day"] and result["current"] is False
    assert result["matched_count"] == 31 and len(result["rows"]) == 30
    assert result["rows"][-1]["보고 금액"] == "29.00"
    assert result["rows"][-1]["일자 기준"] == "결제일(KST)"
    assert reads == [True]

@pytest.mark.parametrize("headers,client",[([],"127.0.0.1"),
    ([(b"host",b"chronos.example.ts.net"),(b"tailscale-user-login",b"intruder")],"127.0.0.1"),
    (None,"100.100.100.100"),(None,"192.168.0.2"),
    ([(b"host",b"wrong"),(b"tailscale-user-login",OWNER.encode())],"127.0.0.1"),
    ([(b"host",b"chronos.example.ts.net"),(b"tailscale-user-login",OWNER.encode()),(b"tailscale-user-login",OWNER.encode())],"127.0.0.1")])
def test_peer_owner_host_and_duplicate_identity_checked(headers,client):
    assert asgi(create_app(AccessPolicy(OWNER,ORIGIN)),headers=headers,client=client)[0]==401


@pytest.mark.parametrize("omit",[b"origin",b"content-type",b"x-chronos-confirm"])
def test_csrf_guard_precedes_body_db_or_write(temp_db,omit):
    headers=[h for h in write_headers() if h[0]!=omit]
    assert asgi(create_app(AccessPolicy(OWNER,ORIGIN),writes_enabled=True),"/api/v1/records","POST",headers)[0]==403
    assert temp_db.count("platform_record_receipt")==0


def test_http_record_retry_receipt_errors_and_limits(temp_db,monkeypatch):
    from types import SimpleNamespace
    gate=SimpleNamespace(require_ready=lambda con:None,status=lambda:{"allowed":True})
    app=create_app(AccessPolicy(OWNER,ORIGIN),writes_enabled=True,backup_gate=gate); request=envelope()
    args=(app,"/api/v1/records","POST",write_headers(),core.canonical(request).encode())
    status,headers,body=asgi(*args); assert status==200 and json.loads(body)["receipt"]["saved"]
    assert asgi(*args)[0]==200 and temp_db.count("trades")==3
    assert asgi(app,"/api/v1/receipts/"+request["request_id"])[0]==200
    assert asgi(app,"/api/v1/records","POST",write_headers(),b'{"body":1,"body":2}')[0]==422
    assert asgi(app,"/api/v1/records","POST",write_headers(),b'{"body":NaN}')[0]==422
    assert asgi(app,"/api/v1/records","POST",write_headers(),b"x"*65537)[0]==413
    assert asgi(app,"/unknown")[1][b"cache-control"]==b"no-store"
    monkeypatch.setattr(core,"read_briefing",lambda:(_ for _ in ()).throw(RuntimeError("private SQL/path")))
    status,headers,body=asgi(app,"/api/v1/briefing")
    assert status==503 and b"private" not in body and b"no-store"==headers[b"cache-control"]


def test_asgi_helper_waits_for_response_completion_before_disconnect():
    from starlette.responses import StreamingResponse

    async def chunks():
        await asyncio.sleep(0.01)
        yield b"app"

    async def streaming_app(scope, receive, send):
        await StreamingResponse(chunks(), media_type="text/html")(scope, receive, send)

    status, headers, body = asgi(streaming_app, "/app/")
    assert status == 200 and body == b"app" and headers[b"content-type"].startswith(b"text/html")
