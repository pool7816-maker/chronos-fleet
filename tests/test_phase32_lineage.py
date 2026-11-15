"""Phase 32 — 관측일 lineage와 수집 상태 3단계 계약."""

import json
import sqlite3

import pytest

import collect_all as ca
from collect_runtime import write_runtime_status
import database
import health_check as hc
from collectors import fred


class _Response:
    status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return {
            "observations": [
                {"date": "2026-06-01", "value": "123.4"},
            ],
        }


def test_fred_latest_value_and_observation_date_share_one_response(monkeypatch):
    calls = {"n": 0}

    def _response(_url):
        calls["n"] += 1
        return _Response()

    monkeypatch.setattr(fred, "get_fred_key", lambda: "test-key")
    monkeypatch.setattr(fred, "_get_with_retry", _response)

    value, observation_date = fred._fetch_latest("SERIES", 1)

    assert value == 123.4
    assert observation_date == "2026-06-01"
    assert calls["n"] == 1


def test_save_indicators_writes_value_and_lineage_atomically(temp_db):
    lineage = {
        "GDP": {
            "source": "fred",
            "source_series": "GDP",
            "observation_date": "2026-04-01",
            "fetch_status": "ok",
        },
    }
    saved = database.save_indicators(
        "2026-07-27",
        {"GDP": 31_000.0},
        {},
        {},
        lineage=lineage,
        run_id="run-1",
        retrieved_at="2026-07-27T09:00:00+09:00",
    )

    assert saved == 1
    with temp_db.conn() as con:
        value = con.execute(
            "SELECT value FROM market_indicators "
            "WHERE date='2026-07-27' AND keyword='GDP'"
        ).fetchone()[0]
        meta = con.execute(
            """
            SELECT source, source_series, observation_date, retrieved_at,
                   run_id, fetch_status
            FROM indicator_meta
            WHERE date='2026-07-27' AND keyword='GDP'
            """
        ).fetchone()
    assert value == 31_000.0
    assert meta == (
        "fred", "GDP", "2026-04-01", "2026-07-27T09:00:00+09:00",
        "run-1", "ok",
    )


def test_lineage_failure_rolls_back_market_value_too(temp_db):
    with temp_db.conn() as con:
        con.execute("DROP TABLE indicator_meta")

    with pytest.raises(sqlite3.OperationalError):
        database.save_indicators(
            "2026-07-27",
            {"GDP": 31_000.0},
            {},
            {},
            lineage={"GDP": {"source": "fred", "fetch_status": "ok"}},
            run_id="run-rollback",
        )

    with temp_db.conn() as con:
        count = con.execute(
            "SELECT COUNT(*) FROM market_indicators "
            "WHERE date='2026-07-27' AND keyword='GDP'"
        ).fetchone()[0]
    assert count == 0


def test_untracked_value_rewrite_invalidates_old_lineage(temp_db):
    database.save_indicators(
        "2026-07-27",
        {"GDP": 31_000.0},
        {},
        {},
        lineage={
            "GDP": {
                "source": "fred",
                "source_series": "GDP",
                "observation_date": "2026-04-01",
                "fetch_status": "ok",
            },
        },
        run_id="run-old",
    )
    with temp_db.conn() as con:
        con.execute(
            "INSERT OR REPLACE INTO market_indicators(date,keyword,value) "
            "VALUES('2026-07-27','GDP',32000)")
        remaining = con.execute(
            "SELECT COUNT(*) FROM indicator_meta "
            "WHERE date='2026-07-27' AND keyword='GDP'"
        ).fetchone()[0]

    assert remaining == 0


def test_lineage_unknown_source_never_fakes_today_as_observation_date():
    lineage = ca._build_indicator_lineage(
        "2026-07-27",
        {},
        {"UNREGISTERED": {"price": 1.0}},
        {},
        {},
        {"UNREGISTERED"},
    )

    assert lineage["UNREGISTERED"]["source"] == "unknown"
    assert lineage["UNREGISTERED"]["observation_date"] is None
    assert lineage["UNREGISTERED"]["fetch_status"] == "degraded"


def test_derived_lineage_uses_oldest_input_observation():
    lineage = ca._build_indicator_lineage(
        "2026-07-27",
        {
            "NCBEILQ027S": {
                "source": "fred", "source_series": "NCBEILQ027S",
                "observation_date": "2026-04-01", "fetch_status": "ok",
            },
            "GDP": {
                "source": "fred", "source_series": "GDP",
                "observation_date": "2026-01-01", "fetch_status": "ok",
            },
        },
        {},
        {},
        {},
        {"NCBEILQ027S", "GDP", "BUFFETT_INDICATOR"},
    )

    meta = lineage["BUFFETT_INDICATOR"]
    assert meta["source"] == "derived"
    assert meta["observation_date"] == "2026-01-01"
    assert meta["inputs_json"] == ["NCBEILQ027S", "GDP"]


def test_collect_result_partial_fetch_is_degraded_and_names_missing_keys():
    result = ca.CollectResult()
    stage = result.assess_fetch(
        "fetch_fred", {"A", "B"}, {"A"}, critical=True)

    assert stage.status == "degraded"
    assert result.status == "degraded"
    assert result.ok is True
    assert result.missing_keys == {"fetch_fred:B"}


def test_portfolio_fetch_scope_excludes_satellites_from_core_missing_contract():
    core, tracked = ca._resolve_portfolio_collection_scope(
        [{"ticker": "QLD"}, {"ticker": "RSSB"}, {"ticker": "QLD"}],
        ["GOOGL", "NVDA", "QLD"],
    )

    assert core == ["QLD", "RSSB"]
    assert tracked == ["GOOGL", "NVDA", "QLD", "RSSB"]

    result = ca.CollectResult()
    stage = result.assess_fetch(
        "fetch_portfolio",
        set(core),
        {"QLD", "RSSB"},
        critical=True,
    )
    assert stage.status == "ok"
    assert result.missing_keys == set()


def test_gap_backfill_passes_observation_lineage(temp_db, monkeypatch):
    captured = {}
    save_indicators = database.save_indicators

    def save_with_lineage(*args, **kwargs):
        saved = save_indicators(*args, **kwargs)
        captured.update(date=args[0], lineage=kwargs["lineage"], run_id=kwargs["run_id"])
        return saved
    monkeypatch.setattr(
        "collectors.fred.fetch_history",
        lambda _series, days: {"2026-07-24": 1.0},
    )
    monkeypatch.setattr(
        ca,
        "_backfill_yahoo_for_dates",
        lambda _dates: {"2026-07-24": {"VIX": 20.0}},
    )
    monkeypatch.setattr(
        database,
        "save_indicators",
        save_with_lineage,
    )
    monkeypatch.setattr(
        "analyzers.period_analytics.backfill_period_snapshots",
        lambda **_kwargs: {"filled": 1, "skipped": 0, "errors": 0},
    )

    saved = ca._backfill_missing_days(
        ["2026-07-24"],
        run_id="run-backfill",
        retrieved_at="2026-07-27T09:00:00+09:00",
    )

    assert saved == 1
    assert captured["date"] == "2026-07-24"
    assert captured["run_id"] == "run-backfill"
    assert captured["lineage"]["VIX"]["source"] == "yahoo"
    assert captured["lineage"]["VIX"]["observation_date"] == "2026-07-24"
    assert captured["lineage"]["GDP"]["source"] == "fred"


def test_collection_run_and_stage_ledger(temp_db):
    database.record_collection_run(
        {
            "run_id": "run-ledger",
            "materialization_date": "2026-07-27",
            "source": "test",
            "hostname": "TEST",
            "pid": 123,
            "db_path": temp_db.path,
            "lease_status": "acquired",
            "started_at": "2026-07-27 09:00:00",
            "finished_at": "2026-07-27 09:00:10",
            "status": "degraded",
            "exit_code": 0,
            "missing_keys": {"fetch_fred:GDP"},
            "fallback_keys": [],
            "source_asof": {"GDP": "2026-04-01"},
            "error": None,
        },
        [
            {
                "name": "fetch_fred",
                "status": "degraded",
                "critical": True,
                "rows_written": 40,
                "error": "missing=GDP",
            },
        ],
    )

    with temp_db.conn() as con:
        run = con.execute(
            "SELECT status,exit_code,missing_keys_json,source_asof_json "
            "FROM collection_run WHERE run_id='run-ledger'"
        ).fetchone()
        stage = con.execute(
            "SELECT status,critical,rows_written "
            "FROM collection_stage WHERE run_id='run-ledger'"
        ).fetchone()
    assert run[0:2] == ("degraded", 0)
    assert json.loads(run[2]) == ["fetch_fred:GDP"]
    assert json.loads(run[3]) == {"GDP": "2026-04-01"}
    assert stage == ("degraded", 1, 40)


def test_status_constraints_reject_uncontracted_values(temp_db):
    with temp_db.conn() as con:
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                """
                INSERT INTO collection_run(
                    run_id,materialization_date,source,hostname,pid,db_path,
                    lease_status,started_at,finished_at,status,exit_code
                ) VALUES ('bad','2026-07-27','test','T',1,'x','none',
                          's','f','skipped',1)
                """
            )


def test_health_reads_latest_run_and_lineage(temp_db, capsys, tmp_path):
    database.save_indicators(
        "2026-07-27",
        {"GDP": 31_000.0},
        {},
        {},
        lineage={
            "GDP": {
                "source": "fred",
                "source_series": "GDP",
                "observation_date": "2026-04-01",
                "fetch_status": "ok",
            },
        },
        run_id="run-health",
    )
    database.record_collection_run(
        {
            "run_id": "run-health",
            "materialization_date": "2026-07-27",
            "source": "test",
            "hostname": "TEST",
            "pid": 1,
            "db_path": temp_db.path,
            "lease_status": "acquired",
            "started_at": "2026-07-27 09:00:00",
            "finished_at": "2026-07-27 09:00:01",
            "status": "ok",
            "exit_code": 0,
            "missing_keys": [],
            "fallback_keys": [],
            "source_asof": {"GDP": "2026-04-01"},
            "error": None,
        },
        [{
            "name": "indicators", "status": "ok", "critical": True,
            "rows_written": 1, "error": None,
        }],
    )
    before = dict(hc._counts)
    runtime_path = tmp_path / "collect_runtime_status.json"
    write_runtime_status({
        "schema_version": "chronos.collect_runtime.v1",
        "attempt_id": "runtime-test",
        "source": "test",
        "started_at": "2026-07-27T09:00:00+09:00",
        "finished_at": "2026-07-27T09:00:01+09:00",
        "status": "ok",
        "exit_code": 0,
        "interpreter": "test-python",
        "command": ["collect_all.py"],
        "error_summary": None,
    }, runtime_path)

    hc.check_collection_lineage(temp_db.path, runtime_path)

    delta = {key: hc._counts[key] - before[key] for key in before}
    output = capsys.readouterr().out
    assert delta["FAIL"] == 0 and delta["WARN"] == 0
    assert "최근 수집 ok" in output
    assert "source unknown 0" in output
