"""Exercise the broker day through the existing authenticated command boundary."""

from datetime import timedelta
import json
from types import SimpleNamespace
import uuid

import pytest

import broker_dividend_import
import broker_toss_dividend_source
import database
import platform_api_core as core
import platform_broker_dividends as broker
import platform_commands as commands
from platform_api import AccessPolicy, create_app
from platform_portfolio_commands import preview
from tests.test_platform_api import OWNER, ORIGIN, asgi, token, write_headers


@pytest.fixture
def reviewed(temp_db, monkeypatch):
    import analyzers.mutation_sync as sync

    day = (database.kst_today() - timedelta(days=3)).isoformat()
    evidence = {"pointer": b"verified-pointer"}
    source = {"day": day, "status": "READY_FOR_REVIEW", "account_scope_sha256": "a" * 64,
              "content_sha256": "b" * 64, "evidence_sha256": "c" * 64,
              "collection_pointer_sha256": broker.state._hash(evidence["pointer"]),
              "rows": [{"ticker": "TEST", "net_cash_usd": "3.5", "reported_fx_rate": "1300"}] * 2}
    policy = {"contract": broker.CONTRACT, "enabled": True, "account_uuid": str(uuid.uuid4()),
              "account_scope_sha256": source["account_scope_sha256"], "first_day": day,
              "reviewed_day": day, "content_sha256": source["content_sha256"],
              "fx_policy": broker_dividend_import.FX_POLICY}
    monkeypatch.setattr(broker, "_enrollment", lambda: policy.copy())
    monkeypatch.setattr(broker.state, "_root", lambda root, private: root)
    monkeypatch.setattr(broker.state, "_read_pointer", lambda root: evidence["pointer"])
    monkeypatch.setattr(broker_toss_dividend_source, "load_dividend_day", lambda day: source.copy())
    monkeypatch.setattr(sync, "synchronize_portfolio_dependents", lambda *a, **k: {"status": "partial"})
    return day, evidence, source


def _draft(day):
    return {"command": broker.COMMAND, "target": {"kind": "NEW"}, "body": {"day": day},
            "expected_state_token": token(), "expected_target_sha256": None}


def _bound(draft, result):
    return {**draft, "body": {**draft["body"], "expected_review_sha256": result["after"]["review_sha256"]}}


def _envelope(bound):
    return {**bound, "contract_version": 1, "request_id": str(uuid.uuid4()), "confirmed": True}


def _post(app, route, value, *, headers=None):
    status, _, raw = asgi(app, route, "POST", headers or write_headers(), json.dumps(value).encode())
    return status, json.loads(raw)


def test_owner_command_stores_one_atomic_day_and_replays_same_request(temp_db, reviewed):
    app = create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=True,
                     backup_gate=SimpleNamespace(require_ready=lambda _: {"verified": True}))
    day, _, _ = reviewed
    draft = _draft(day)
    headers = [(name, b"intruder" if name == b"tailscale-user-login" else value) for name, value in write_headers()]
    assert _post(app, "/api/v1/command-preview", draft, headers=headers)[0] == 401
    status, result = _post(app, "/api/v1/command-preview", draft)
    assert status == 200 and result["request"] == draft
    assert len(result["after"]["rows"]) == 2 and temp_db.count("trades") == 0
    bound = _bound(draft, result)
    assert _post(app, "/api/v1/command-preview", bound)[1]["request"] == bound
    value = _envelope(bound)
    status, result = _post(app, "/api/v1/commands", value)
    assert status == 200 and result["receipt"]["facts"]["row_count"] == 2
    assert temp_db.count("trades") == temp_db.count("broker_dividend_event") == 2
    assert temp_db.count("broker_dividend_day") == temp_db.count("platform_command_receipt") == 1
    assert _post(app, "/api/v1/commands", value)[1]["replayed"] is True
    status, result = _post(app, "/api/v1/commands", _envelope({**bound, "expected_state_token": token()}))
    assert status == 409 and result["code"] == "BROKER_DAY_ALREADY_RECORDED"
    assert temp_db.count("trades") == 2


def test_changed_evidence_before_commit_rolls_back_ledger_and_receipts(temp_db, reviewed, monkeypatch):
    day, evidence, _ = reviewed
    draft = _draft(day)
    value = _envelope(_bound(draft, preview(draft)))
    bind = broker_dividend_import.bind_receipt

    def source_changed(*args, **kwargs):
        bind(*args, **kwargs)
        evidence["pointer"] = b"different"

    monkeypatch.setattr(broker_dividend_import, "bind_receipt", source_changed)
    with pytest.raises(core.APIError) as error:
        commands.execute(OWNER, value, writes_enabled=True, new_record_guard=lambda _: {"verified": True})
    assert error.value.code == "BROKER_DAY_UNVERIFIED"
    assert all(temp_db.count(table) == 0 for table in
               ("trades", "platform_command_receipt", "platform_command_audit", "broker_dividend_day",
                "broker_dividend_event"))


def test_unbound_write_or_changed_review_is_rejected(temp_db, reviewed):
    draft = _draft(reviewed[0])
    with pytest.raises(core.APIError) as missing:
        commands.execute(OWNER, _envelope(draft), writes_enabled=True, new_record_guard=lambda _: {"verified": True})
    assert missing.value.code == "INVALID_COMMAND"
    with pytest.raises(core.APIError) as changed:
        preview({**draft, "body": {**draft["body"], "expected_review_sha256": "0" * 64}})
    assert changed.value.code == "BROKER_DAY_UNVERIFIED"
    assert temp_db.count("trades") == 0


def test_schema_14_can_keep_manual_command_and_cannot_open_optional_batch(temp_db, reviewed):
    from schema_migrations import inspect_schema

    with temp_db.conn() as con:
        from broker_fx_schema import STATEMENTS as fx
        for statement in reversed(fx):
            parts=statement.split()
            con.execute(f"DROP {parts[1]} {parts[2]}")
        con.execute("DELETE FROM schema_migrations WHERE version=18")
        from broker_toss_trade_schema import STATEMENTS as toss
        for statement in reversed(toss):
            parts=statement.split()
            con.execute(f"DROP {parts[1]} {parts[2]}")
        con.execute('DELETE FROM schema_migrations WHERE version=17')
        from broker_trade_import_schema import STATEMENTS
        for statement in reversed(STATEMENTS):
            parts = statement.split()
            con.execute(f"DROP {parts[1]} {parts[2]}")
        con.execute("DELETE FROM schema_migrations WHERE version=16")
        for trigger in ("broker_dividend_trade_no_update", "broker_dividend_trade_no_delete",
                        "broker_dividend_trade_no_replace"):
            con.execute(f"DROP TRIGGER {trigger}")
        con.execute("DROP TABLE broker_dividend_event")
        con.execute("DROP TABLE broker_dividend_day")
        con.execute("DELETE FROM schema_migrations WHERE version=15")
    status = inspect_schema()
    assert status.compatible and status.current_version == 14 and status.pending_versions == (15, 16,17,18)
    with pytest.raises(core.APIError) as error:
        preview(_draft(reviewed[0]))
    assert error.value.code == "OPTIONAL_MIGRATION_REQUIRED"
    manual = {**_draft(reviewed[0]), "command": "DIVIDEND_RECORD",
              "body": {"date": reviewed[0], "source_ticker": "TEST", "net_cash_usd": 3.5, "fx_rate": 1300}}
    assert preview(manual)["after"]["net_cash_usd"] == 3.5
