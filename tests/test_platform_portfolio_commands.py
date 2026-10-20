"""Disposable financial management: full-group CAS, audit, rollback and RO preview."""
import copy
import json
from pathlib import Path
import sqlite3
import uuid

import pytest
import database
import platform_api_core as core
import platform_commands as commands
import platform_portfolio_commands as manage
from platform_api import AccessPolicy, create_app
from tests.test_platform_api import OWNER, ORIGIN, asgi, envelope, token, write_headers


@pytest.fixture(autouse=True)
def refresh(monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, "synchronize_portfolio_dependents", lambda *a, **k: {"status": "complete"})
    monkeypatch.setattr(sync, "synchronize_policy_dependents", lambda *a, **k: {"status": "complete"})


def save(value, guard=lambda _: {"test": True}):
    return commands.execute(OWNER, value, writes_enabled=True, new_record_guard=guard)


def metadata(ticker="NVDA"):
    return dict(ticker=ticker, concentration_group="SEMICONDUCTOR", risk_exposure_tags=[], classification_status="CONFIRMED")


def existing_group():
    result = core.record(OWNER, envelope(), writes_enabled=True)
    return {"kind": "TRADE_GROUP", "trade_group_id": result["receipt"]["facts"]["trade_group_id"]}


def request(code, target, body):
    current = manage.read_target(target)
    return dict(contract_version=1, command=code, request_id=str(uuid.uuid4()), target=target,
                expected_state_token=current["record_state"]["state_token"],
                expected_target_sha256=None if target == {"kind": "NEW"} else current["target_sha256"],
                confirmed=True, body=body)


def example(code):
    day = database.kst_today().isoformat()
    if code.startswith("TRADE_GROUP"):
        target = existing_group()
        body = {**envelope()["body"], "quantity": 3, "reason": "명세 확인 후 정정"} if code.endswith("REVISE") else {"reason": "중복 체결 취소"}
    elif code.startswith("CHECKPOINT"):
        target = dict(kind="TICKER_DATE", ticker="NVDA", as_of_date=day)
        body = dict(ticker="NVDA", as_of_date=day, quantity=2, cost_usd=80, cost_krw=180000)
        if code.endswith("REMOVE"):
            save(request("CHECKPOINT_SET", target, body))
            body = dict(ticker="NVDA", as_of_date=day, reason="명세 기준 재확인")
    elif code == "SATELLITE_METADATA_SET":
        target, body = dict(kind="TICKER", ticker="NVDA"), metadata()
    else:
        target = dict(kind="NEW")
        body = dict(trade={**envelope()["body"], "ticker": "NVDA", "trade_type": "SATELLITE", "new_deposit": False},
                    metadata=metadata(), expected_metadata_sha256=manage.read_target(dict(kind="TICKER", ticker="NVDA"))["target_sha256"])
    return request(code, target, body)


@pytest.mark.parametrize("code", sorted(manage.PORTFOLIO_COMMANDS))
def test_management_preview_is_pure_then_atomic_receipt_and_replay(temp_db, code):
    value = example(code)
    before = Path(temp_db.path).read_bytes()
    preview = manage.preview({k: v for k, v in value.items() if k not in {"contract_version", "request_id", "confirmed"}})
    assert preview["request"]["body"] == value["body"] and Path(temp_db.path).read_bytes() == before
    result = save(value)
    assert result["receipt"]["saved"] and result["refresh"]["status"] == "complete"
    receipt = core.get_receipt(OWNER, value["request_id"])
    assert receipt == result["receipt"]
    before = Path(temp_db.path).read_bytes()
    assert save(value, guard=lambda _: pytest.fail("replay must not inspect admission"))["replayed"]
    assert Path(temp_db.path).read_bytes() == before
    with database.db_session() as con:
        row = con.execute("SELECT before_json,after_json FROM platform_command_audit WHERE request_id=?", (value["request_id"],)).fetchone()
        assert json.loads(row[0]) == json.loads(core.canonical(preview["before"]))
        assert row[1] != row[0]


@pytest.mark.parametrize("code", sorted(manage.PORTFOLIO_COMMANDS))
def test_guard_expiry_rolls_back_facts_metadata_checkpoint_audit_and_revision(temp_db, code):
    value = example(code)
    before = Path(temp_db.path).read_bytes()
    calls = []
    def guard(con):
        calls.append(1)
        if len(calls) == 2:
            raise core.APIError("BACKUP_NOT_READY", "expired", 503)
        return {"test": True}
    with pytest.raises(core.APIError, match="expired"):
        save(value, guard)
    assert len(calls) == 2 and Path(temp_db.path).read_bytes() == before


def test_group_revise_recomputes_all_legs_and_keeps_asset_identity(temp_db):
    value = example("TRADE_GROUP_REVISE")
    rows = manage.read_target(value["target"])["value"]["rows"]
    asset_id, auto_id = rows[0]["id"], rows[1]["id"]
    value["body"].update(quantity=3, price_usd=20, fee_usd=2, fx_rate=1400, new_deposit=False)
    save(value)
    rows = manage.read_target(value["target"])["value"]["rows"]
    assert [r["id"] for r in rows] == [asset_id, auto_id]
    assert [(r["ticker"], r["quantity"], r["amount_krw"]) for r in rows] == [("QQQM", 3, 84000), ("CASH", 62, 86800)]
    value = request("TRADE_GROUP_REVISE", value["target"], {**value["body"], "new_deposit": True})
    save(value)
    rows = manage.read_target(value["target"])["value"]["rows"]
    assert len(rows) == 3 and rows[2]["leg_type"] == "EXTERNAL_CASH" and rows[2]["quantity"] == 62
    value = request("TRADE_GROUP_REVISE", value["target"], {**value["body"], "new_deposit": False, "action": "SELL"})
    save(value)
    rows = manage.read_target(value["target"])["value"]["rows"]
    assert len(rows) == 2 and rows[1]["action"] == "BUY" and rows[1]["quantity"] == 58


def test_group_void_does_not_erase_old_receipt_or_decision_link_history(temp_db):
    import decision_journal as journal
    target = existing_group()
    row = manage.read_target(target)["value"]["rows"][0]
    decision = envelope("DECISION"); decision["body"]["intention"] = "BUY"
    event = core.record(OWNER, decision, writes_enabled=True)["receipt"]["facts"]["event_id"]
    # Use the real decision service: the historical trade snapshot survives deletion.
    with database.db_session() as con:
        trade = journal._trade(con, row["id"])
    journal.change_trade_link(event_id=event, trade_id=row["id"], operation="LINK", expected_trade_sha256=journal.digest(trade))
    with database.db_session() as con:
        before = con.execute("SELECT * FROM decision_trade_link").fetchall()
    save(request("TRADE_GROUP_VOID", target, {"reason": "중복 그룹 취소"}))
    with database.db_session() as con:
        assert con.execute("SELECT * FROM decision_trade_link").fetchall() == before
    assert temp_db.count("trades") == 0 and temp_db.count("platform_record_receipt") == 2


def test_malformed_group_and_reconciliation_are_not_partially_voided(temp_db):
    target = existing_group()
    with database.db_session(write=True) as con:
        con.execute("DELETE FROM trades WHERE trade_group_id=? AND leg_type='AUTO_CASH'", (target["trade_group_id"],))
    value = request("TRADE_GROUP_VOID", target, {"reason": "검증"})
    before = Path(temp_db.path).read_bytes()
    with pytest.raises(core.APIError) as error:
        save(value)
    assert error.value.code == "INVALID_COMMAND" and Path(temp_db.path).read_bytes() == before


def test_legacy_row_never_guesses_or_mutates_memo_matched_cash(temp_db):
    with database.db_session(write=True) as con:
        for tk, action, memo in [("NVDA", "BUY", "과거 거래"), ("CASH", "SELL", "[자동현금동기화]")]:
            con.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo) VALUES(?,?,?,?,?,?,?)",
                        (database.kst_today().isoformat(), tk, action, 1, 100, 135000, memo))
    target = {"kind": "LEGACY_TRADE", "trade_id": 1}
    value = request("TRADE_GROUP_REVISE", target, {**envelope()["body"], "fee_usd": 0, "new_deposit": False, "reason": "단일 행 정정"})
    save(value)
    save(request("TRADE_GROUP_VOID", target, {"reason": "단일 행 취소"}))
    with database.db_session() as con:
        assert con.execute("SELECT ticker,memo FROM trades").fetchall() == [("CASH", "[자동현금동기화]")]


def test_metadata_compare_and_swap_is_independent_of_trade_revision(temp_db):
    value = example("SATELLITE_METADATA_SET")
    save(copy.deepcopy(value))
    assert token() == value["expected_state_token"]
    value["request_id"] = str(uuid.uuid4())
    with pytest.raises(core.APIError) as error:
        save(value)
    assert error.value.code == "STALE_TARGET"
    assert temp_db.count("satellite_asset_metadata_history") == 1


@pytest.mark.parametrize("change", [{"classification_status": "anything"}, {"concentration_group": "New group"},
                                  {"risk_exposure_tags": ["new tag"]}, {"ticker": "QQQM"}])
def test_new_categories_and_policy_asset_reclassification_fail_closed(temp_db, change):
    value = example("SATELLITE_METADATA_SET")
    value["body"].update(change)
    with pytest.raises(core.APIError):
        save(value)
    assert temp_db.count("satellite_asset_metadata") == temp_db.count("platform_command_receipt") == 0


def test_satellite_trade_and_history_failure_roll_back_together(temp_db):
    value = example("SATELLITE_TRADE_RECORD")
    with database.db_session(write=True) as con:
        con.execute("CREATE TRIGGER fail_metadata_history BEFORE INSERT ON satellite_asset_metadata_history BEGIN SELECT RAISE(ABORT,'fixture'); END")
    before = Path(temp_db.path).read_bytes()
    with pytest.raises(sqlite3.IntegrityError):
        save(value)
    assert Path(temp_db.path).read_bytes() == before


def test_zero_checkpoint_and_removal_differ_and_legacy_wrappers_share_adapter(temp_db):
    day = database.kst_today().isoformat()
    target = dict(kind="TICKER_DATE", ticker="NVDA", as_of_date=day)
    save(request("CHECKPOINT_SET", target, dict(ticker="NVDA", as_of_date=day, quantity=0)))
    current = manage.read_target(target)["value"]["checkpoint"]
    assert current["quantity"] == 0 and current["cost_usd"] is current["cost_krw"] is None
    save(request("CHECKPOINT_REMOVE", target, dict(ticker="NVDA", as_of_date=day, reason="기준점 제거")))
    assert manage.read_target(target)["value"]["checkpoint"] is None


def test_policy_scope_does_not_rebuild_holdings_and_group_uses_executed_price(temp_db, monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, "synchronize_portfolio_dependents", lambda *a, **k: pytest.fail("metadata does not rebuild holdings"))
    result = save(example("SATELLITE_METADATA_SET"))
    assert result["refresh"]["scope"] == "POLICY"
    seen = []
    monkeypatch.setattr(sync, "synchronize_portfolio_dependents", lambda day, **kw: seen.append((day, kw)) or {"status": "complete"})
    save(example("TRADE_GROUP_REVISE"))
    assert seen[-1][1]["executed_prices"]["QQQM"] == (100, database.kst_today().isoformat())


def test_readonly_preview_transport_and_paging_authentication(temp_db):
    target = existing_group()
    app = create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=False)
    headers = write_headers()
    value = request("TRADE_GROUP_VOID", target, {"reason": "preview"})
    value = {k: v for k, v in value.items() if k not in {"contract_version", "request_id", "confirmed"}}
    before = Path(temp_db.path).read_bytes()
    status, _, result = asgi(app, "/api/v1/command-preview", "POST", headers, json.dumps(value).encode())
    assert status == 200 and json.loads(result)["after"] == {"rows": []}
    assert Path(temp_db.path).read_bytes() == before
    status, _, _ = asgi(app, "/api/v1/command-preview", "POST", [(k, b"https://other.example" if k == b"origin" else v) for k, v in headers], json.dumps(value).encode())
    assert status == 403
    listing = manage.list_trades({})
    assert listing["limit"] == 50 and len(listing["items"]) == listing["matched_count"] == 1
    assert len(listing["items"][0]["value"]["rows"]) == 3


def test_stable_paging_filters_whole_groups_and_an_asset_not_inserted_first(temp_db):
    day = database.kst_today().isoformat()
    with database.db_session(write=True) as con:
        for i in range(55):
            legs, _, _ = core.trade_legs({**envelope()["body"], "ticker": "NVDA", "new_deposit": False})
            database.create_trade_group(con, list(reversed(legs)))
    first = manage.list_trades({"ticker": "NVDA", "start": day, "end": day})
    second = manage.list_trades({"ticker": "NVDA", "offset": "50"})
    assert first["matched_count"] == second["matched_count"] == 55
    assert len(first["items"]) == 50 and len(second["items"]) == 5
    assert first["next_offset"] == 50 and second["next_offset"] is None
    ids = [item["target"]["trade_group_id"] for item in first["items"]+second["items"]]
    assert len(set(ids)) == 55 and all(len(item["value"]["rows"]) == 2 for item in first["items"])


def test_typed_target_hash_and_satellite_combined_metadata_hash_are_required(temp_db):
    value = example("CHECKPOINT_SET")
    value["expected_target_sha256"] = None
    with pytest.raises(core.APIError) as error:
        save(value)
    assert error.value.code == "INVALID_COMMAND"
    value = example("SATELLITE_TRADE_RECORD")
    save(example("SATELLITE_METADATA_SET"))
    with pytest.raises(core.APIError) as error:
        save(value)
    assert error.value.code == "STALE_TARGET" and temp_db.count("trades") == 0


@pytest.mark.parametrize("command,change", [
    ("TRADE_GROUP_VOID", {"reason": ""}), ("TRADE_GROUP_REVISE", {"fee_usd": -1}),
    ("CHECKPOINT_SET", {"quantity": True}), ("CHECKPOINT_SET", {"cost_usd": False}),
    ("CHECKPOINT_SET", {"quantity": 1e308, "cost_usd": 1e308}),
    ("CHECKPOINT_SET", {"as_of_date": "2099-01-01"}),
    ("SATELLITE_METADATA_SET", {"risk_exposure_tags": "AI_CAPEX"}),
    ("SATELLITE_METADATA_SET", {"risk_exposure_tags": [False]}),
    ("SATELLITE_METADATA_SET", {"external_evaluation_asof": False}),
    ("SATELLITE_METADATA_SET", {"external_evaluation_ref": 123}),
])
def test_invalid_management_input_is_rejected_before_any_mutation(temp_db, command, change):
    value = example(command)
    value["body"].update(change)
    before = Path(temp_db.path).read_bytes()
    with pytest.raises(core.APIError) as error:
        save(value)
    assert error.value.code == "INVALID_COMMAND" and Path(temp_db.path).read_bytes() == before


def test_existing_nonstandard_taxonomy_and_evaluation_date_are_preserved_only_for_that_ticker(temp_db):
    with database.db_session(write=True) as con:
        database.upsert_satellite_asset_metadata(con, ticker="NVDA", concentration_group="예전 그룹",
            risk_exposure_tags=["예전 태그"], classification_status="CONFIRMED")
        con.execute("UPDATE satellite_asset_metadata SET external_evaluation_asof='작년 말' WHERE ticker='NVDA'")
    target = {"kind": "TICKER", "ticker": "NVDA"}
    loaded = manage.read_target(target)
    assert {o["code"] for o in loaded["groups"]} >= {"예전 그룹"}
    body = {**metadata(), "concentration_group": "예전 그룹", "risk_exposure_tags": ["예전 태그"], "external_evaluation_asof": "작년 말"}
    save(request("SATELLITE_METADATA_SET", target, body))
    loaded = manage.read_target(target)
    assert loaded["value"]["metadata"]["external_evaluation_asof"] == "작년 말"
    target = {"kind": "TICKER", "ticker": "AMD"}
    with pytest.raises(core.APIError):
        save(request("SATELLITE_METADATA_SET", target, {**body, "ticker": "AMD"}))


def test_receipt_storage_failure_rolls_back_group_and_checkpoint(temp_db):
    value = example("TRADE_GROUP_REVISE")
    with database.db_session(write=True) as con:
        con.execute("CREATE TRIGGER fail_command_receipt BEFORE INSERT ON platform_command_receipt BEGIN SELECT RAISE(ABORT,'fixture'); END")
    before = Path(temp_db.path).read_bytes()
    with pytest.raises(sqlite3.IntegrityError):
        save(value)
    assert Path(temp_db.path).read_bytes() == before


def test_new_synthetic_classification_option_cannot_reclassify_a_new_strategic_asset(temp_db, monkeypatch):
    import strategy_registry
    monkeypatch.setattr(strategy_registry, "destination_strategic_tickers", lambda: {"NVDA"})
    with pytest.raises(core.APIError, match="정책 자산"):
        save(example("SATELLITE_METADATA_SET"))


def test_concurrent_group_edits_cannot_both_commit_from_the_same_preview(temp_db):
    from concurrent.futures import ThreadPoolExecutor
    first = example("TRADE_GROUP_REVISE")
    second = copy.deepcopy(first)
    second["request_id"] = str(uuid.uuid4()); second["body"]["quantity"] = 4
    def attempt(value):
        try:
            return save(value)["receipt"]["saved"]
        except core.APIError as exc:
            return exc.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, [first, second]))
    assert True in results and "STALE_RECORD_STATE" in results
    assert temp_db.count("platform_command_receipt") == 1
