"""Real disposable SQLite/ASGI: financial facts, namespace, audit and uncertain saves."""
from datetime import timedelta
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import uuid

import pytest
import database
import platform_api_core as core
import platform_commands as commands
from platform_api import AccessPolicy, create_app
from schema_migrations import MIGRATIONS, Migration, apply_migrations, inspect_schema
from tests.test_platform_api import OWNER, ORIGIN, asgi, envelope, token, write_headers
from tests.test_record_admission import installed, bundle


def admitted(_con):
    return {"synthetic_test_evidence": True}


@pytest.fixture(autouse=True)
def no_network_refresh(monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, "synchronize_portfolio_dependents", lambda *a, **k: {"status": "partial"})


def request(command="EXTERNAL_CASH_RECORD", **changes):
    today = database.kst_today().isoformat()
    body = {"date": today, "direction": "DEPOSIT", "amount_usd": 100, "fx_rate": 1350}
    if command == "AVAILABLE_CASH_CONFIRM":
        body = {"as_of_date": today, "available_cash_usd": 35, "adjustment_type": "RECONCILIATION"}
    if command == "DIVIDEND_RECORD":
        body = {"date": today, "source_ticker": "QQQM", "net_cash_usd": 9, "fx_rate": 1350,
                "gross_usd": 10, "withholding_usd": 1, "source_ref": "statement-1"}
    return {"contract_version": 1, "command": command, "request_id": str(uuid.uuid4()), "target": {"kind": "NEW"},
            "expected_state_token": token(), "expected_target_sha256": None, "confirmed": True, "body": body, **changes}


def save(value, **kwargs):
    return commands.execute(OWNER, value, writes_enabled=True, new_record_guard=admitted, **kwargs)


@pytest.mark.parametrize("command", ["EXTERNAL_CASH_RECORD", "AVAILABLE_CASH_CONFIRM", "DIVIDEND_RECORD"])
def test_facts_audit_receipt_effect_and_replay_are_separate(temp_db, command, monkeypatch):
    value = request(command); first = save(value)
    assert first["receipt"]["saved"] and first["refresh"]["status"] == "partial"
    assert temp_db.count("platform_command_receipt") == temp_db.count("platform_command_audit") == 1
    assert temp_db.count("platform_command_effect") == 2
    assert temp_db.count("platform_record_receipt") == 0
    assert core.get_receipt(OWNER, value["request_id"]) == first["receipt"]
    assert commands.get_effect(OWNER, value["request_id"])["status"] == "partial"
    before = Path(temp_db.path).read_bytes()
    # Replay does not revalidate today's date or stale backup, nor retry a derivative.
    monkeypatch.setattr(database, "kst_today", lambda: pytest.fail("replay must not calculate a new event"))
    result = commands.execute(OWNER, value, writes_enabled=True, new_record_guard=lambda _: pytest.fail("replay guard"))
    assert result["replayed"] and result["refresh"]["status"] == "NOT_RETRIED"
    assert Path(temp_db.path).read_bytes() == before


def test_real_external_cash_withdrawal_and_available_cash_not_duplicate_deposit(temp_db):
    save(request())
    withdrawal = request(); withdrawal["body"].update(direction="WITHDRAWAL", amount_usd=25, amount_krw=33750)
    save(withdrawal)
    confirmation = request("AVAILABLE_CASH_CONFIRM"); confirmation["body"]["available_cash_usd"] = 75
    result = save(confirmation)
    assert result["receipt"]["facts"]["ledger_adjustment_usd"] == 0 and temp_db.count("trades") == 2
    with database.db_session() as con:
        assert database.load_cash_ledger_evidence(connection=con)["ledger_cash_usd"] == 75


def test_dividend_net_only_and_unknown_gross_preserved(temp_db):
    value = request("DIVIDEND_RECORD"); value["body"].update(gross_usd=None, withholding_usd=None)
    receipt = save(value)["receipt"]
    assert receipt["facts"]["gross_usd"] is receipt["facts"]["withholding_usd"] is None
    with database.db_session() as con:
        row = con.execute("SELECT ticker,quantity,amount_krw,leg_type FROM trades").fetchone()
        assert row == ("CASH", 9, 12150, "DIVIDEND")
        after = json.loads(con.execute("SELECT after_json FROM platform_command_audit").fetchone()[0])
        assert after["facts"]["source_ref"] == "statement-1"


@pytest.mark.parametrize("command", ["EXTERNAL_CASH_RECORD", "AVAILABLE_CASH_CONFIRM", "DIVIDEND_RECORD"])
def test_ack_expiry_rolls_back_facts_audit_receipts_and_revision(temp_db, command):
    value = request(command); before = Path(temp_db.path).read_bytes(); calls = []
    def expire(con):
        calls.append(con.execute("SELECT COUNT(*) FROM trades").fetchone()[0])
        if len(calls) == 2:
            raise core.APIError("BACKUP_NOT_READY", "expired", 503)
        return admitted(con)
    with pytest.raises(core.APIError, match="expired"):
        commands.execute(OWNER, value, writes_enabled=True, new_record_guard=expire)
    assert len(calls) == 2 and calls[0] == 0 and calls[1] == 1
    assert Path(temp_db.path).read_bytes() == before and token() == value["expected_state_token"]


def test_old_and_new_request_ids_conflict_in_both_directions(temp_db):
    old = envelope(); core.record(OWNER, old, writes_enabled=True)
    new = request(request_id=old["request_id"])
    with pytest.raises(core.APIError) as error:
        save(new)
    assert error.value.code == "REQUEST_ID_REUSED"
    value = request(); save(value)
    with pytest.raises(core.APIError) as error:
        core.record(OWNER, envelope(request_id=value["request_id"]), writes_enabled=True)
    assert error.value.code == "REQUEST_ID_REUSED"
    assert temp_db.count("platform_record_receipt") == temp_db.count("platform_command_receipt") == 1


def test_namespace_triggers_and_audit_parent_work_even_with_foreign_keys_off(temp_db):
    saved = save(request())["receipt"]
    with database.db_session(write=True) as con:
        assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 0
        with pytest.raises(sqlite3.IntegrityError, match="NAMESPACE"):
            con.execute("INSERT INTO platform_record_receipt VALUES(?,?,?,?,?,?,?)",
                (OWNER, saved["request_id"], "CASH", "0"*64, "now", "{}", "0"*64))
        with pytest.raises(sqlite3.IntegrityError, match="RECEIPT_REQUIRED"):
            con.execute("INSERT INTO platform_command_effect VALUES(?,?,0,'PORTFOLIO','pending','now','{}',?)",
                        (OWNER, str(uuid.uuid4()), "0"*64))
    old = envelope(); core.record(OWNER, old, writes_enabled=True)
    with database.db_session(write=True) as con:
        with pytest.raises(sqlite3.IntegrityError, match="NAMESPACE"):
            con.execute("INSERT INTO platform_command_receipt VALUES(?,?,?,?,?,?,?,?,?,?)",
                (OWNER, old["request_id"], "EXTERNAL_CASH_RECORD", "0"*64, "now", "{}", "0"*64, "{}", "0"*64, "0"*64))


@pytest.mark.parametrize("table", ["platform_command_receipt", "platform_command_audit", "platform_command_effect"])
@pytest.mark.parametrize("operation", ["UPDATE", "DELETE"])
def test_command_history_cannot_be_overwritten(temp_db, table, operation):
    save(request())
    with database.db_session(write=True) as con:
        sql = f"DELETE FROM {table}" if operation == "DELETE" else f"UPDATE {table} SET principal=principal"
        with pytest.raises(sqlite3.IntegrityError, match="APPEND_ONLY"):
            con.execute(sql)


@pytest.mark.parametrize("table", ["platform_command_receipt", "platform_command_audit", "platform_command_effect", "platform_record_receipt"])
def test_replace_cannot_bypass_immutable_history_when_recursive_triggers_off(temp_db, table):
    save(request())
    core.record(OWNER, envelope(), writes_enabled=True)
    with database.db_session(write=True) as con:
        con.execute("PRAGMA recursive_triggers=OFF")
        with pytest.raises(sqlite3.IntegrityError, match="APPEND_ONLY"):
            con.execute(f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}")


def test_failed_effect_write_keeps_committed_receipt_and_pending_state(temp_db, monkeypatch):
    original = commands._effect
    def fail(con, principal, request_id, status, result):
        if status != "pending":
            raise RuntimeError("effect storage unavailable")
        return original(con, principal, request_id, status, result)
    monkeypatch.setattr(commands, "_effect", fail)
    value = request(); result = save(value)
    assert result["receipt"]["saved"] and result["refresh"]["reason"] == "EFFECT_STATUS_UNAVAILABLE"
    assert core.get_receipt(OWNER, value["request_id"]) == result["receipt"]
    assert commands.get_effect(OWNER, value["request_id"])["status"] == "pending"


@pytest.mark.parametrize("command,change", [
    ("EXTERNAL_CASH_RECORD", {"direction": "INVALID"}), ("EXTERNAL_CASH_RECORD", {"amount_usd": True}),
    ("EXTERNAL_CASH_RECORD", {"amount_krw": 1}), ("EXTERNAL_CASH_RECORD", {"fx_rate": float("inf")}),
    ("DIVIDEND_RECORD", {"gross_usd": 15}), ("DIVIDEND_RECORD", {"withholding_usd": None}),
    ("DIVIDEND_RECORD", {"withholding_usd": -1}), ("DIVIDEND_RECORD", {"source_ticker": "CASH"}),
    ("AVAILABLE_CASH_CONFIRM", {"as_of_date": "2020-01-01"}),
    ("AVAILABLE_CASH_CONFIRM", {"available_cash_usd": -1}),
])
def test_invalid_business_inputs_leave_no_financial_or_audit_rows(temp_db, command, change):
    value = request(command); value["body"].update(change); before = Path(temp_db.path).read_bytes()
    with pytest.raises(core.APIError) as error:
        save(value)
    assert error.value.code == "INVALID_COMMAND" and Path(temp_db.path).read_bytes() == before


def test_stale_token_unconfirmed_and_missing_admission_do_not_write(temp_db):
    stale = request(); save(request())
    with pytest.raises(core.APIError) as error:
        save(stale)
    assert error.value.code == "STALE_RECORD_STATE"
    with pytest.raises(core.APIError):
        save(request(confirmed=False))
    with pytest.raises(core.APIError) as error:
        commands.execute(OWNER, request(), writes_enabled=True)
    assert error.value.code == "BACKUP_NOT_READY" and temp_db.count("platform_command_receipt") == 1


def test_adding_an_unimplemented_domain_code_cannot_fall_through_to_cash_or_dividend(temp_db, monkeypatch):
    import record_taxonomy
    monkeypatch.setitem(record_taxonomy.COMMAND_TYPES, "FUTURE_COMMAND", "미구현")
    monkeypatch.setitem(record_taxonomy.EXTERNAL_CASH_DIRECTIONS, "FUTURE_DIRECTION", "미구현")
    first = request("DIVIDEND_RECORD"); first["command"] = "FUTURE_COMMAND"
    second = request(); second["body"]["direction"] = "FUTURE_DIRECTION"
    for value in (first, second):
        with pytest.raises(core.APIError) as error:
            save(value)
        assert error.value.code == "INVALID_COMMAND"
    assert temp_db.count("trades") == temp_db.count("platform_command_receipt") == 0


@pytest.mark.parametrize("empty_at", [1, 2])
def test_missing_admission_evidence_at_either_boundary_rolls_back(temp_db, empty_at):
    value = request(); before = Path(temp_db.path).read_bytes(); calls = []
    def guard(con):
        calls.append(1)
        return None if len(calls) == empty_at else admitted(con)
    with pytest.raises(core.APIError) as error:
        commands.execute(OWNER, value, writes_enabled=True, new_record_guard=guard)
    assert error.value.code == "BACKUP_NOT_READY" and Path(temp_db.path).read_bytes() == before


def test_real_bound_backup_gate_supplies_verifiable_private_evidence(temp_db, bundle):
    gate, _, _ = bundle
    value = request("DIVIDEND_RECORD")
    saved = commands.execute(OWNER, value, writes_enabled=True, new_record_guard=gate.require_ready)
    assert saved["receipt"]["saved"]
    with database.db_session() as con:
        evidence = gate.require_ready(con)
        stored = con.execute("SELECT admission_evidence_sha256 FROM platform_command_receipt").fetchone()[0]
    assert stored == core.digest(evidence) and len(evidence["ack_sha256"]) == 64
    assert "evidence" not in gate.status()  # Health/status never discloses private proof details.


def test_command_routes_use_same_auth_and_backup_boundaries(temp_db):
    gate = SimpleNamespace(require_ready=admitted)
    app = create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=True, backup_gate=gate)
    value = request()
    status, _, data = asgi(app, "/api/v1/commands", "POST", write_headers(), json.dumps(value).encode())
    assert status == 200 and json.loads(data)["receipt"]["saved"]
    status, _, data = asgi(app, "/api/v1/receipts/" + value["request_id"] + "/effects")
    assert status == 200 and json.loads(data)["status"] == "partial"
    status, _, _ = asgi(app, "/api/v1/commands", "POST", body=json.dumps(request()).encode())
    assert status == 403
    denied = create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=True)
    status, _, _ = asgi(denied, "/api/v1/commands", "POST", write_headers(), json.dumps(request()).encode())
    assert status == 503 and temp_db.count("platform_command_receipt") == 1


def test_v12_stays_readable_and_optional_13_failure_preserves_old_file(temp_db, tmp_path, monkeypatch):
    path = tmp_path / "v12.db"; sqlite3.connect(path).close()
    monkeypatch.setattr(database, "DB_PATH", str(path)); database.init_db()
    apply_migrations(backup=False, migrations=MIGRATIONS[:12])
    with database.db_session() as con:
        state = core._capability(con)
        assert state["record_receipts_available"] and not state["command_receipts_available"]
    before = path.read_bytes()
    with pytest.raises(core.APIError) as error:
        save(request())
    assert error.value.code == "OPTIONAL_MIGRATION_REQUIRED" and path.read_bytes() == before
    import command_receipt_schema as schema
    def fail(con):
        schema.apply(con)
        raise RuntimeError("injected migration failure")
    broken = Migration(13, schema.NAME, schema.SQL, fail, schema.validate, False)
    with pytest.raises(RuntimeError, match="injected"):
        apply_migrations(backup=False, migrations=(*MIGRATIONS[:12], broken))
    assert path.read_bytes() == before and inspect_schema().compatible


def test_optional_13_preserves_existing_tables_receipts_and_migrations(temp_db, tmp_path, monkeypatch):
    import server_backup
    path = tmp_path / "upgrade.db"; sqlite3.connect(path).close()
    monkeypatch.setattr(database, "DB_PATH", str(path)); database.init_db()
    apply_migrations(backup=False, migrations=MIGRATIONS[:12])
    old_request = envelope(); old_receipt = core.record(OWNER, old_request, writes_enabled=True)["receipt"]
    with database.db_session() as con:
        before = server_backup.inventory(con)["tables"]
        migrations = con.execute("SELECT * FROM schema_migrations ORDER BY version").fetchall()
    apply_migrations(backup=False, migrations=MIGRATIONS[:13])
    with database.db_session() as con:
        after = server_backup.inventory(con)["tables"]
        assert {name: value for name, value in before.items() if name != "schema_migrations"} == {
            name: after[name] for name in before if name != "schema_migrations"}
        assert con.execute("SELECT * FROM schema_migrations WHERE version<=12 ORDER BY version").fetchall() == migrations
        assert set(after) - set(before) == {"platform_command_receipt", "platform_command_audit", "platform_command_effect"}
        assert all(after[name]["rows"] == 0 for name in set(after) - set(before))
    assert core.get_receipt(OWNER, old_request["request_id"]) == old_receipt
