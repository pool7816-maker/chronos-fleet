"""Isolated source-to-API-to-ledger failure, retry, revision and cancellation tests."""
from copy import deepcopy
from datetime import timedelta
import json
import sqlite3
from types import SimpleNamespace
import uuid

import pytest

import broker_meritz_settlement as source
import broker_trade_import as importer
import broker_trade_import_schema as schema
import database
import platform_api_core as core
import platform_broker_trades as broker
import platform_commands as commands
from platform_api import AccessPolicy, create_app
from platform_portfolio_commands import preview
from tests.test_platform_api import OWNER, ORIGIN, asgi, token, write_headers

ACCOUNT = "055e1eb7-d3bb-40d1-9235-22664a84fd26"
REVIEW = "6b579baa-e15c-4e17-82b8-30b7281a7238"


def bundle(operation="BROKER_MERITZ_TRADE_IMPORT", *, quantity=2):
    trade_day = (database.kst_today() - timedelta(days=4)).isoformat()
    settlement_day = (database.kst_today() - timedelta(days=3)).isoformat()
    order = {"oder_date": trade_day.replace("-", ""), "oder_no": 7, "orgl_oder_no": 0,
             "iscd": "QQQ.OQ", "crcd": "USD", "seln_byov_clcd": "2", "oder_rctf_cncl_cls_code": "0",
             "cntg_dqty": str(quantity), "cntg_camt": str(quantity * 10), "cntg_crnc_prc": "10"}
    void = operation.endswith("VOID")
    cash = {"tr_date": settlement_day.replace("-", ""), "smcd": "255060", "iscd": "QQQ.OQ",
            "cncl_yn": "Y" if void else "N", "frcr_tr_amt": str(quantity * 10),
            "if_fee_excl_amt": str(quantity * 10), "frcr_tfam_nwrm": "100" if void else str(100 - quantity * 10)}
    rp = {"tr_date": cash["tr_date"], "smcd": "112050", "cncl_yn": "N", "frcr_tr_amt": "1"}
    return {"contract": source.CONTRACT, "account_uuid": ACCOUNT, "account_scope_sha256": "a" * 64,
            "ticker": "QQQ", "source_symbol": "QQQ.OQ", "order": order,
            "fills": [{**order, "cntg_no": 9}], "transactions": [cash, rp],
            "review": {"operation": operation, "basis": source.STATEMENT_BASIS, "currency": "USD",
                       "confirmed": True, "closed_day_complete": True, "symbol_confirmed": True,
                       "statement_sha256": "e" * 64, "root_order_day": trade_day, "root_order_no": 7,
                       "trade_day": trade_day, "settlement_day": settlement_day,
                       "cash_row_sha256": core.digest(cash), "fees_usd": "0", "net_cash_usd": str(quantity * 10),
                       "cash_before_usd": str(100 - quantity * 10) if void else "100",
                       "rp_basis": source.RP_BASIS, "rp_row_sha256s": sorted([core.digest(rp)])}}


def verify(value):
    return source.verify(value, today=database.kst_today().isoformat())


@pytest.fixture
def reviewed(temp_db, monkeypatch):
    import analyzers.mutation_sync as sync
    evidence = {"bundle": bundle(), "config": "b" * 64}

    def load(review_id):
        assert review_id == REVIEW
        value = evidence["bundle"]
        return verify(value), core.digest(value), evidence["config"]

    monkeypatch.setattr(broker, "_load", load)
    monkeypatch.setattr(sync, "synchronize_portfolio_dependents", lambda *a, **k: {"status": "partial"})
    return evidence


def draft(operation="BROKER_MERITZ_TRADE_IMPORT"):
    return {"command": operation, "target": {"kind": "NEW"}, "expected_state_token": token(),
            "expected_target_sha256": None, "body": {"review_id": REVIEW, "reason": "결제 명세 대조 완료"}}


def envelope(operation="BROKER_MERITZ_TRADE_IMPORT"):
    value = draft(operation)
    first = preview(value)
    value["body"]["expected_review_sha256"] = first["after"]["review_sha256"]
    return {**value, "request_id": str(uuid.uuid4()), "contract_version": 1, "confirmed": True}


def execute(value):
    return commands.execute(OWNER, value, writes_enabled=True, new_record_guard=lambda _: {"verified": True})


def test_statement_date_usd_balance_and_rp_binding_are_all_required():
    value = bundle()
    result = verify(value)
    assert result["trade_day"] != result["settlement_day"]
    assert result["amount_krw"] is None and result["krw_basis"] == "UNVERIFIED"
    for field, changed in (("confirmed", False), ("currency", "KRW"), ("closed_day_complete", False),
                           ("cash_before_usd", "99"), ("net_cash_usd", "19"), ("rp_row_sha256s", []),
                           ("basis", "BROKER_TRANSACTION_DATE")):
        altered = deepcopy(value)
        altered["review"][field] = changed
        with pytest.raises(ValueError, match="MERITZ_SETTLEMENT_"):
            verify(altered)


def test_identical_cash_rows_and_duplicate_fills_never_deduplicate():
    value = bundle()
    value["transactions"].append(deepcopy(value["transactions"][0]))
    with pytest.raises(ValueError, match="AMBIGUOUS"):
        verify(value)
    value = bundle()
    value["fills"].append(deepcopy(value["fills"][0]))
    with pytest.raises(ValueError, match="FILL_ID"):
        verify(value)


def test_order_cancel_does_not_cancel_settled_fills():
    value = bundle("BROKER_MERITZ_TRADE_VOID")
    value["order"]["oder_rctf_cncl_cls_code"] = "2"
    value["transactions"][0]["cncl_yn"] = "N"
    value["review"]["cash_row_sha256"] = core.digest(value["transactions"][0])
    with pytest.raises(ValueError, match="CASH_CANCELLATION"):
        verify(value)


def test_owner_api_atomic_receipt_two_dates_and_lost_response_retry(temp_db, reviewed, monkeypatch):
    value = envelope()
    app = create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=True,
                     backup_gate=SimpleNamespace(require_ready=lambda _: {"verified": True}))
    status, _, raw = asgi(app, "/api/v1/commands", "POST", write_headers(), json.dumps(value).encode())
    assert status == 200
    first = json.loads(raw)
    assert len(first["receipt"]["facts"]["rows"]) == 2
    with temp_db.conn() as con:
        assert not schema.validate(con)
        rows = con.execute("SELECT date,ticker,action,quantity,amount_krw,leg_type FROM trades ORDER BY id").fetchall()
        assert rows == [(verify(reviewed["bundle"])["trade_day"], "QQQ", "BUY", 2, None, "ASSET"),
                        (verify(reviewed["bundle"])["settlement_day"], "CASH", "SELL", 20, None, "AUTO_CASH")]
        assert con.execute("SELECT COUNT(*) FROM broker_trade_version").fetchone()[0] == 1
    monkeypatch.setattr(broker, "_load", lambda _: (_ for _ in ()).throw(ValueError("source now unavailable")))
    replay = commands.execute(OWNER, value, writes_enabled=True,
                              new_record_guard=lambda _: (_ for _ in ()).throw(AssertionError("must not retry admission")))
    assert replay["replayed"] and replay["receipt"] == first["receipt"]
    assert core.get_receipt(OWNER, value["request_id"]) == first["receipt"]
    assert temp_db.count("trades") == 2


def test_second_request_for_same_event_is_blocked(temp_db, reviewed):
    execute(envelope())
    with pytest.raises(core.APIError, match="BROKER_TRADE_ALREADY_RECORDED"):
        preview(draft())
    assert temp_db.count("trades") == 2


def test_recreated_enrollment_cannot_duplicate_an_already_linked_account(temp_db, reviewed):
    execute(envelope())
    reviewed["bundle"]["account_uuid"] = str(uuid.uuid4())
    with pytest.raises(core.APIError, match="BROKER_TRADE_ENROLLED_ACCOUNT_CHANGED"):
        preview(draft())
    assert temp_db.count("trades") == 2 and temp_db.count("broker_trade_version") == 1


def test_revision_and_void_preserve_all_receipts_and_only_current_legs(temp_db, reviewed):
    first = execute(envelope())["receipt"]
    reviewed["bundle"] = bundle("BROKER_MERITZ_TRADE_REVISE", quantity=3)
    revised = execute(envelope("BROKER_MERITZ_TRADE_REVISE"))["receipt"]
    assert revised["facts"]["revision"] == 2
    with temp_db.conn() as con:
        assert con.execute("SELECT ticker,quantity FROM trades ORDER BY id").fetchall() == [("QQQ", 3), ("CASH", 30)]
        assert importer.head(con, ACCOUNT, verify(reviewed["bundle"])["event_key"]) == revised["facts"]
    reviewed["bundle"] = bundle("BROKER_MERITZ_TRADE_VOID", quantity=3)
    voided = execute(envelope("BROKER_MERITZ_TRADE_VOID"))["receipt"]
    assert voided["facts"]["revision"] == 3
    assert temp_db.count("trades") == temp_db.count("broker_trade_link") == 0
    assert temp_db.count("broker_trade_version") == temp_db.count("platform_command_receipt") == 3
    assert core.get_receipt(OWNER, first["request_id"]) == first
    assert core.get_receipt(OWNER, revised["request_id"]) == revised


def test_change_before_final_commit_rolls_back_everything(temp_db, reviewed, monkeypatch):
    value = envelope()
    bind = importer.bind_receipt

    def changed(*args, **kwargs):
        bind(*args, **kwargs)
        reviewed["config"] = "f" * 64

    monkeypatch.setattr(importer, "bind_receipt", changed)
    with pytest.raises(core.APIError) as error:
        execute(value)
    assert error.value.code == "BROKER_TRADE_STALE_REVIEW"
    assert all(temp_db.count(table) == 0 for table in
               ("trades", "broker_trade_link", "broker_trade_version", "platform_command_receipt", "platform_command_audit"))


def test_legacy_record_and_checkpoint_are_not_imported_again(temp_db, reviewed):
    value = verify(reviewed["bundle"])
    with temp_db.conn() as con:
        con.execute("INSERT INTO trades(date,ticker,action,quantity,price) VALUES(?,?,?,?,?)",
                    (value["trade_day"], "QQQ", "BUY", 2, 10))
    with pytest.raises(core.APIError, match="LEGACY_OVERLAP"):
        preview(draft())
    with temp_db.conn() as con:
        con.execute("DELETE FROM trades")
        con.execute("INSERT INTO position_checkpoint(ticker,as_of_date,quantity,cost_usd) VALUES(?,?,?,?)",
                    ("QQQ", value["settlement_day"], 2, 10))
    with pytest.raises(core.APIError, match="CHECKPOINT_OVERLAP"):
        preview(draft())


def test_active_legs_and_source_versions_reject_manual_edit_or_delete(temp_db, reviewed):
    execute(envelope())
    with temp_db.conn() as con:
        for sql in ("UPDATE trades SET quantity=100", "DELETE FROM trades",
                    "UPDATE broker_trade_version SET revision=2", "DELETE FROM broker_trade_version"):
            with pytest.raises(sqlite3.IntegrityError):
                con.execute(sql)


def test_stale_review_and_unbalanced_native_costs_fail_closed(temp_db, reviewed):
    value = envelope()
    reviewed["config"] = "f" * 64
    with pytest.raises(core.APIError) as error:
        execute(value)
    assert error.value.code == "BROKER_TRADE_STALE_REVIEW"
    verified = verify(reviewed["bundle"])
    verified["fees_usd"] = "1"
    with temp_db.conn() as con, pytest.raises(ValueError, match="NET_AMOUNT_MISMATCH"):
        importer.prepare(con, verified, source_sha256="a" * 64, reason="fixture")
    assert temp_db.count("trades") == 0
