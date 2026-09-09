"""BUBBLE_Z future writes preserve truthful (possibly unknown) provenance."""
from datetime import date
import json
import sqlite3

import pytest

import database
from analyzers import bubble_zscore, period_analytics


@pytest.fixture
def bubble_snapshot(monkeypatch):
    monkeypatch.setattr(period_analytics, "kst_today", lambda: date(2026, 9, 8))
    monkeypatch.setattr(period_analytics, "get_quadrant_snapshot", lambda **kw: {
        "growth": 0.1, "inflation": 0.2, "quadrant": "test", "phase_primary": "test"})
    monkeypatch.setattr(database, "save_period_snapshot", lambda *a, **k: True)
    result = {"stage": "A", "composite": 0.5, "tier": "test", "n_used": 1,
              "components": [{"keyword": "ERP", "value": -0.1, "score": 0.3, "weight": 0.25}]}
    monkeypatch.setattr(bubble_zscore, "judge_bubble_layer1", lambda **kw: result)
    return result


def test_daily_bubble_value_and_lineage_are_saved_together(temp_db, bubble_snapshot):
    assert period_analytics.generate_daily_snapshot(
        "2026-09-08", verbose=False, run_id="test_run")["saved"]
    with temp_db.conn() as con:
        row = con.execute("""SELECT m.value, i.source, i.observation_date,
            i.fetch_status, i.run_id, i.inputs_json, i.retrieved_at
            FROM market_indicators m JOIN indicator_meta i USING(date,keyword)
            WHERE m.keyword='BUBBLE_Z'""").fetchone()
    assert row[:5] == (0.5, "derived_bubble_layer1", None, "degraded", "test_run")
    assert json.loads(row[5])["components"] == bubble_snapshot["components"]
    assert row[6]


def test_meta_failure_rolls_back_value_and_propagates(temp_db, bubble_snapshot):
    temp_db.add_indicator("BUBBLE_Z", 0.3, "2026-09-08")
    with temp_db.conn() as con:
        con.execute("""CREATE TRIGGER reject_bubble_meta BEFORE INSERT ON indicator_meta
            WHEN NEW.keyword='BUBBLE_Z' BEGIN SELECT RAISE(ABORT, 'meta write failed'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="meta write failed"):
        period_analytics.generate_daily_snapshot("2026-09-08", verbose=False)
    with temp_db.conn() as con:
        assert con.execute("SELECT value FROM market_indicators WHERE keyword='BUBBLE_Z'").fetchone()[0] == 0.3


def test_historical_snapshot_does_not_call_current_bubble_calculator(
        temp_db, bubble_snapshot, monkeypatch):
    monkeypatch.setattr(bubble_zscore, "judge_bubble_layer1", lambda **kw:
        pytest.fail("current calculation cannot masquerade as historical observation"))
    captured = {}
    monkeypatch.setattr(database, "save_period_snapshot", lambda day, snap:
        captured.update(snap) or True)
    assert period_analytics.generate_daily_snapshot("2026-09-01", verbose=False)["saved"]
    assert captured["bubble_layer1"] is None
    assert temp_db.count("market_indicators") == 0


def test_legacy_import_does_not_overwrite_existing_value_or_fabricate_dates(temp_db):
    with temp_db.conn() as con:
        con.executemany("INSERT INTO period_snapshot(date,bubble_z) VALUES(?,?)",
                        [("2026-09-01", 0.9), ("2026-09-02", 0.4)])
    temp_db.add_indicator("BUBBLE_Z", 0.2, "2026-09-01")
    assert period_analytics.sync_bubble_z_to_market_indicators(verbose=False) == 1
    assert period_analytics.sync_bubble_z_to_market_indicators(verbose=False) == 0
    with temp_db.conn() as con:
        assert con.execute("SELECT value FROM market_indicators WHERE date='2026-09-01'").fetchone()[0] == 0.2
        row = con.execute("SELECT source,observation_date,fetch_status FROM indicator_meta").fetchone()
        assert row == ("legacy_period_snapshot", None, "degraded")
