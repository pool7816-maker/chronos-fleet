"""Transaction-bound tests using only isolated SQLite ledgers."""

from datetime import timedelta
import sqlite3
import uuid

import pytest

import broker_dividend_import as importer
import broker_dividend_import_schema as schema
from database import kst_today, save_dividend_in_transaction


ACCOUNT = "055e1eb7-d3bb-40d1-9235-22664a84fd26"
OWNER = "fixture@example.test"


def _day(offset=-3):
    return (kst_today() + timedelta(days=offset)).isoformat()


def source(**overrides):
    row = {"ticker": "QQQ", "net_cash_usd": "12.3400", "reported_fx_rate": "1350.00"}
    return {"day": _day(), "status": "READY_FOR_REVIEW", "account_scope_sha256": "a" * 64,
            "evidence_sha256": "b" * 64, "content_sha256": "c" * 64, "rows": [row, row.copy()],
            **overrides}


def prepare(con, value=None, **overrides):
    options = {"account_uuid": ACCOUNT, "first_day": _day(-4), "fx_policy": importer.FX_POLICY, **overrides}
    return importer.prepare(con, source() if value is None else value, **options)


def _receipt(con, request_id, *, command=importer.COMMAND):
    con.execute(
        "INSERT INTO platform_command_receipt VALUES(?,?,?,?,?,?,?,?,?,?)",
        (OWNER, request_id, command, "a" * 64, _day(), "{}", "a" * 64, "{}", "a" * 64, "a" * 64),
    )


def _commit(con, *, value=None):
    con.execute("BEGIN IMMEDIATE")
    plan = prepare(con, value)
    request_id = str(uuid.uuid4())
    facts = importer.apply(con, plan, principal=OWNER, request_id=request_id)
    _receipt(con, request_id)
    importer.bind_receipt(con, plan, facts, principal=OWNER, request_id=request_id)
    con.commit()
    return request_id, facts


def test_optional_migration_missing_is_closed_and_manual_path_remains_usable():
    with sqlite3.connect(":memory:") as con:
        importer.guard_manual_dividend(con, day=_day(), ticker="QQQ")
        with pytest.raises(ValueError, match="SCHEMA_REQUIRED"):
            prepare(con)


def test_equal_rows_preserved_with_distinct_ledger_links_and_exact_replay(temp_db):
    with temp_db.conn() as con:
        assert not schema.validate(con)
        request_id, facts = _commit(con)
        assert facts["row_count"] == 2 and facts["replayed"] is False
        assert len({row["trade_id"] for row in facts["rows"]}) == 2
        assert con.execute(
            "SELECT occurrence,source_ticker,net_usd_text,rate_text FROM broker_dividend_event ORDER BY occurrence"
        ).fetchall() == [(1, "QQQ", "12.34", "1350"), (2, "QQQ", "12.34", "1350")]
        assert con.execute("SELECT quantity,amount_krw,leg_type FROM trades").fetchall() == [
            (12.34, 16659, "DIVIDEND"), (12.34, 16659, "DIVIDEND"),
        ]
        con.execute("BEGIN IMMEDIATE")
        latest = prepare(con, source(evidence_sha256="d" * 64))
        assert latest["previous"] == {"principal": OWNER, "request_id": request_id}
        replay = importer.apply(con, latest, principal=OWNER, request_id=str(uuid.uuid4()))
        assert replay["replayed"] is True and replay["original_receipt"] == latest["previous"]
        assert con.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 2
        con.rollback()


def test_source_order_and_decimal_format_normalize_without_deduplication(temp_db):
    with temp_db.conn() as con:
        row, _ = source()["rows"]
        other = {**row, "ticker": "VT"}
        first = prepare(con, source(rows=[other, row, row]))
        second = prepare(con, source(rows=[row, {**row, "net_cash_usd": "12.34"}, other]))
        assert first["events_sha256"] == second["events_sha256"]
        assert first["plan_sha256"] == second["plan_sha256"]
        assert len(first["rows"]) == 3


@pytest.mark.parametrize(
    "overrides,options,error",
    [
        ({"status": "CHANGED_OR_INCOMPLETE"}, {}, "SOURCE_UNAVAILABLE"),
        ({"day": _day(0)}, {}, "DAY_INVALID"),
        ({}, {"first_day": _day(-2)}, "OUTSIDE_ENROLLMENT"),
        ({}, {"fx_policy": "UNCONFIRMED"}, "FX_POLICY_REQUIRED"),
        ({"rows": []}, {}, "ROW_COUNT"),
        ({"rows": [{"ticker": "QQQ", "net_cash_usd": "12.34", "reported_fx_rate": None}]}, {}, "AMOUNT_INVALID"),
    ],
)
def test_rejects_unverified_inputs_without_writing(temp_db, overrides, options, error):
    with temp_db.conn() as con:
        with pytest.raises(ValueError, match=error):
            prepare(con, source(**overrides), **options)
        assert con.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 0


def test_same_day_source_change_and_link_change_are_not_replays(temp_db):
    with temp_db.conn() as con:
        _commit(con)
        with pytest.raises(ValueError, match="CHANGED_DAY"):
            prepare(con, source(content_sha256="d" * 64))
        # Recreate the guard after simulating corruption in the disposable DB.
        con.execute("DROP TRIGGER broker_dividend_trade_no_update")
        con.execute("UPDATE trades SET quantity=99")
        con.execute(next(sql for sql in schema.STATEMENTS
                         if sql.startswith("CREATE TRIGGER broker_dividend_trade_no_update ")))
        with pytest.raises(ValueError, match="LINK_INTEGRITY"):
            prepare(con)


def test_manual_overlap_blocks_both_directions_but_other_ticker_is_usable(temp_db):
    with temp_db.conn() as con:
        con.execute("BEGIN IMMEDIATE")
        save_dividend_in_transaction(con, _day(-2), "QQQ", 1, 1400)
        with pytest.raises(ValueError, match="LEGACY_OVERLAP"):
            prepare(con)
        con.rollback()
        _commit(con)
        with pytest.raises(ValueError, match="ALREADY_LINKED"):
            importer.guard_manual_dividend(con, day=_day(-2), ticker="QQQ")
        importer.guard_manual_dividend(con, day=_day(-2), ticker="VT")


def test_unknown_legacy_memo_blocks_import(temp_db):
    with temp_db.conn() as con:
        con.execute("BEGIN IMMEDIATE")
        save_dividend_in_transaction(con, _day(-2), "VT", 1, 1400)
        con.execute("UPDATE trades SET memo=''")
        with pytest.raises(ValueError, match="LEGACY_OVERLAP"):
            prepare(con)
        con.rollback()


def test_second_boundary_rollback_removes_facts_receipt_and_links(temp_db):
    with temp_db.conn() as con:
        con.execute("BEGIN IMMEDIATE")
        plan = prepare(con)
        request_id = str(uuid.uuid4())
        facts = importer.apply(con, plan, principal=OWNER, request_id=request_id)
        _receipt(con, request_id)
        importer.bind_receipt(con, plan, facts, principal=OWNER, request_id=request_id)
        con.rollback()
        for table in ("trades", "broker_dividend_day", "broker_dividend_event", "platform_command_receipt"):
            assert con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_link_requires_matching_receipt_and_cannot_be_replaced(temp_db):
    with temp_db.conn() as con:
        con.execute("BEGIN IMMEDIATE")
        plan = prepare(con)
        request_id = str(uuid.uuid4())
        facts = importer.apply(con, plan, principal=OWNER, request_id=request_id)
        _receipt(con, request_id, command="DIVIDEND_RECORD")
        with pytest.raises(sqlite3.IntegrityError, match="RECEIPT_REQUIRED"):
            importer.bind_receipt(con, plan, facts, principal=OWNER, request_id=request_id)
        con.rollback()
        _commit(con)
        with pytest.raises(sqlite3.IntegrityError, match="APPEND_ONLY"):
            con.execute("INSERT OR REPLACE INTO broker_dividend_day SELECT * FROM broker_dividend_day")
        with pytest.raises(sqlite3.IntegrityError, match="APPEND_ONLY"):
            con.execute("DELETE FROM broker_dividend_event")


def test_linked_trades_immutable_even_without_fk_or_recursive_triggers(temp_db):
    with temp_db.conn() as con:
        con.execute("PRAGMA foreign_keys=OFF")
        con.execute("PRAGMA recursive_triggers=OFF")
        _, facts = _commit(con)
        linked = facts["rows"][0]["trade_id"]
        with pytest.raises(sqlite3.IntegrityError, match="LINKED_TRADE"):
            con.execute("UPDATE trades SET memo='changed' WHERE id=?", (linked,))
        with pytest.raises(sqlite3.IntegrityError, match="LINKED_TRADE"):
            con.execute("DELETE FROM trades WHERE id=?", (linked,))
        with pytest.raises(sqlite3.IntegrityError, match="LINKED_TRADE"):
            con.execute("INSERT OR REPLACE INTO trades SELECT * FROM trades WHERE id=?", (linked,))
        manual = save_dividend_in_transaction(con, _day(-2), "VT", 1, 1400)["trade_id"]
        con.execute("UPDATE trades SET memo='[배당] VT revised' WHERE id=?", (manual,))
        assert con.execute("DELETE FROM trades WHERE id=?", (manual,)).rowcount == 1
        assert con.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 2
