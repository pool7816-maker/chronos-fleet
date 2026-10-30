from copy import deepcopy
import json
import sqlite3

import pytest

from analyzers import account_performance_coverage as coverage


START, END = "2026-10-01", "2026-10-05"


@pytest.fixture
def con():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE trades(date TEXT,ticker TEXT,action TEXT,quantity REAL,price REAL,
                            amount_krw REAL,trade_group_id TEXT,leg_type TEXT);
        CREATE TABLE position_checkpoint(ticker TEXT,as_of_date TEXT,quantity REAL,cost_krw REAL,cost_usd REAL);
        CREATE TABLE portfolio_etf(id INTEGER,date TEXT,ticker TEXT,price REAL,price_asof TEXT);
    """)
    yield db
    db.close()


def seed(con):
    con.executemany("INSERT INTO trades VALUES(?,?,?,?,?,?,?,?)", [
        ("2026-09-01", "CASH", "BUY", 100, 1, 135000, "a", "EXTERNAL_CASH"),
        (START, "QQQ", "BUY", 1, 50, 67500, "b", "ASSET"),
        (START, "CASH", "SELL", 50, 1, 67500, "b", "AUTO_CASH"),
        ("2026-10-02", "CASH", "BUY", 1, 1, 1350, None, "DIVIDEND"),
        ("2026-10-05", "CASH", "BUY", 2, 1, None, "c", "RECONCILIATION_EXTERNAL"),
        ("2026-10-06", "CASH", "BUY", 999, 1, None, "d", "EXTERNAL_CASH"),
    ])
    con.execute("INSERT INTO position_checkpoint VALUES('QQQ','2026-09-30',2,1,1)")
    con.executemany("INSERT INTO portfolio_etf VALUES(?,?,?,?,?)", [
        (1, START, "QQQ", 50, START),
        (2, "2026-10-02", "QQQ", 51, "2026-10-02"),
        (3, "2026-10-05", "QQQ", 52, "2026-10-05"),
    ])
    con.commit()
    con.execute("PRAGMA query_only=ON")
    con.execute("BEGIN")


def requirements(result):
    return {r["code"]: r for r in result["requirements"]}


def test_same_snapshot_does_not_write_classify_internal_cash_as_external_or_certify(con):
    seed(con)
    before = con.total_changes
    result = coverage.capture(con, START, END)
    req = requirements(result)
    assert con.in_transaction and con.total_changes == before
    ledger = req["LEDGER"]["observed"]
    assert ledger["rows_through_end"] == 5 and ledger["rows_in_window"] == 4
    assert ledger["pre_window_rows"] == 1 and ledger["invalid_trade_rows"] == 0
    assert req["EXTERNAL_FLOWS"]["observed"] == {
        "explicit_rows": 1, "reconciliation_rows": 1, "auto_cash_is_external_flow": False}
    assert req["OPENING_BALANCES"]["observed"]["checkpoint_rows_at_or_before_start"] == 1
    assert req["DIVIDENDS"]["observed"]["net_cash_rows"] == 1
    assert req["COSTS"]["observation_state"] == "NOT_REVIEWED"
    assert req["PRICES"]["observed"]["ticker_coverage"][0]["missing_window_sessions"] == 0
    assert all(m["state"] == "BLOCKED" and m["value"] is None for m in result["metrics"])
    assert all(r["state"] == "UNVERIFIED" for r in result["requirements"])
    assert not result["account_return_certified"] and not result["external_network_used"]
    assert result["source_sha256"] == coverage.capture(con, START, END)["source_sha256"]
    assert "QQQ_MATCH" not in result["metrics"][0]["unverified_requirements"]


def test_no_rows_is_not_no_events_and_absent_schema_is_not_zero(con):
    con.execute("BEGIN")
    empty = requirements(coverage.capture(con, START, END))
    assert empty["EXTERNAL_FLOWS"]["observation_state"] == "NO_ROWS_OBSERVED"
    assert empty["EXTERNAL_FLOWS"]["state"] == "UNVERIFIED"
    con.rollback()
    con.execute("DROP TABLE trades")
    con.execute("BEGIN")
    missing = requirements(coverage.capture(con, START, END))
    assert missing["LEDGER"]["observation_state"] == "UNAVAILABLE_SCHEMA"
    assert missing["LEDGER"]["observed"] == {}


def test_price_inventory_reuses_original_date_classifier_and_keeps_conflicts(con):
    seed(con)
    con.rollback()
    con.execute("PRAGMA query_only=OFF")
    con.execute("DELETE FROM portfolio_etf")
    con.executemany("INSERT INTO portfolio_etf VALUES(?,?,?,?,?)", [
        (1, START, "QQQ", 50, None),
        (2, "2026-10-02", "QQQ", 51, "2026-10-02"),
        (3, "2026-10-05", "QQQ", 52, "2026-10-02"),
        (4, "2026-10-05", "QQQ", 53, "2026-10-06"),
        (5, "2026-10-05", "QQQ", 54, "2026-10-04"),
        (6, "2026-10-05", "QQQ", -1, END),
    ])
    con.commit()
    con.execute("BEGIN")
    p = requirements(coverage.capture(con, START, END))["PRICES"]["observed"]["ticker_coverage"][0]
    assert p["stored_rows"] == 6 and p["unique_known_sessions"] == 1
    assert p["duplicate_price_dates"] == p["conflicting_price_dates"] == 1
    assert p["missing_window_sessions"] == 2
    assert p["classifications"] == {"UNKNOWN_OR_INVALID_PRICE_ASOF": 1,
        "KNOWN_DATE_ORIGINAL_LINEAGE_UNVERIFIED": 2, "FUTURE_PRICE_ASOF": 1,
        "NON_TRADING_SESSION": 1, "INVALID_PRICE_VALUE": 1}
    assert not p["original_lineage_certified"]


def test_unknown_legacy_cash_bad_dates_and_values_are_not_silently_accepted(con):
    con.executemany("INSERT INTO trades VALUES(?,?,?,?,?,?,?,?)", [
        (START, "CASH", "BUY", 1, 1, None, None, None),
        (START, "QQQ", "BUY", -1, 1, None, None, "ASSET"),
        ("not-a-date", "QQQ", "BUY", 1, 1, None, None, "ASSET"),
    ])
    result = coverage.capture(con, START, END)
    ledger = requirements(result)["LEDGER"]["observed"]
    assert ledger["unclassified_cash_rows"] == 1 and ledger["invalid_trade_rows"] == 1
    assert result["malformed_date_rows"]["trades"] == 1


def test_hash_binds_checkpoint_flow_classification_and_price_date_changes(con):
    seed(con)
    original = coverage.capture(con, START, END)["source_sha256"]
    con.rollback()
    con.execute("PRAGMA query_only=OFF")
    for statement in ["UPDATE position_checkpoint SET cost_usd=3",
                      "UPDATE trades SET leg_type='RECONCILIATION' WHERE leg_type='EXTERNAL_CASH'",
                      "UPDATE portfolio_etf SET price_asof=NULL WHERE id=3"]:
        con.execute(statement)
        changed = coverage.capture(con, START, END)["source_sha256"]
        assert changed != original
        original = changed


def test_requires_owner_transaction_and_does_not_open_one(con):
    with pytest.raises(coverage.CoverageUnavailable, match="OWNER_TRANSACTION"):
        coverage.capture(con, START, END)
    result = coverage.read_coverage(con, START, END)
    assert result["state"] == "UNAVAILABLE" and not con.in_transaction
    assert not result["account_return_certified"]


@pytest.mark.parametrize("start,end", [(END, START), ("2026-99-01", END), ("2010-01-01", END)])
def test_invalid_or_oversized_window_never_invents_coverage(con, start, end):
    con.execute("BEGIN")
    with pytest.raises(ValueError):
        coverage.capture(con, start, end)


@pytest.mark.parametrize("limit,expected", [("MAX_ROWS", "SOURCE_SIZE_LIMIT"), ("MAX_BYTES", "SOURCE_SIZE_LIMIT")])
def test_bounded_source_scan(con, monkeypatch, limit, expected):
    seed(con)
    monkeypatch.setattr(coverage, limit, 1)
    with pytest.raises(coverage.CoverageUnavailable, match=expected):
        coverage.capture(con, START, END)
    assert coverage.read_coverage(con, START, END)["state"] == "UNAVAILABLE"


def test_pure_contract_rejects_nonfinite_nested_or_unavailable_rows():
    raw = {"schemas": {t: "AVAILABLE" for t in coverage.COLUMNS}, "rows": {t: [] for t in coverage.COLUMNS}}
    assert coverage.review(raw, START, END)["state"] == "BLOCKED"
    for value in [float("inf"), {"raw": "bad"}, True]:
        bad = deepcopy(raw)
        bad["rows"]["trades"] = [[START, "QQQ", "BUY", value, 1, None, None, "ASSET"]]
        with pytest.raises(coverage.CoverageUnavailable):
            coverage.review(bad, START, END)
    bad = deepcopy(raw)
    bad["schemas"]["trades"] = "UNAVAILABLE_SCHEMA"
    bad["rows"]["trades"] = [[None] * 8]
    with pytest.raises(coverage.CoverageUnavailable):
        coverage.review(bad, START, END)


def test_capture_never_loads_memos_or_creation_times(con):
    con.execute("ALTER TABLE trades ADD COLUMN memo TEXT")
    con.execute("ALTER TABLE trades ADD COLUMN created_at TEXT")
    con.execute("INSERT INTO trades(date,ticker,action,quantity,price,leg_type,memo,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (START, "QQQ", "BUY", 1, 1, "ASSET", "PRIVATE MEMO", "PRIVATE TIME"))
    text = json.dumps(coverage.capture(con, START, END))
    assert "PRIVATE" not in text and "created_at" not in text
