import json
from pathlib import Path
import sqlite3
import hashlib
import pytest
import database
import inspect_account_ledger as inspect
import replay_usd_account as cli
from research_observations import ResearchError
from tests.test_usd_account_replay import spec
from tests.test_account_ledger_review import row
from tests.test_historical_trade_origin import source as import_source


def test_offline_cli_safe_summary_new_report_and_no_overwrite(tmp_path, capsys):
    source, report = tmp_path/"input.json", tmp_path/"report.json"
    source.write_text(json.dumps(spec()), encoding="utf-8")
    assert cli.main([str(source), "--write-report", str(report)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["session_count"] == 2 and "rows" not in summary
    original = report.read_bytes()
    assert not json.loads(original)["payload"]["account_return_certified"]
    assert cli.main([str(source), "--write-report", str(report)]) == 1
    assert report.read_bytes() == original


def test_cli_does_not_expose_raw_data_on_bad_json_or_missing_source(tmp_path, capsys):
    source = tmp_path/"input.json"
    source.write_text('{"contract":"secret-value","contract":"duplicated"}', encoding="utf-8")
    assert cli.main([str(source)]) == 1
    assert "secret-value" not in capsys.readouterr().out
    assert cli.main([str(tmp_path/"missing.json")]) == 1
    assert "missing.json" not in capsys.readouterr().out
    with pytest.raises(ResearchError, match="PRIVATE"):
        cli.write_private_report(cli.ROOT/"forbidden-financial-report.json", {})


def test_supplied_example_is_synthetic_and_capital_is_conserved():
    example = json.loads((cli.ROOT/"examples/usd_account_synthetic.json").read_text(encoding="utf-8"))
    result = cli.replay(example)["payload"]
    assert result["rows"][-1]["nav_usd"] == pytest.approx(3523.8)
    assert result["net_investment_pnl_usd"] == pytest.approx(23.8)
    assert result["external_flow_total_usd"] == 500 and result["rows"][-1]["positions"]["QQQ"] == 16
    assert result["ending_pending"] == [] and not result["source_authenticity_verified"]


def test_paired_example_cli_keeps_comparison_and_certification_separate(tmp_path, capsys):
    example = cli.ROOT/"examples/usd_account_pair_synthetic.json"
    report = tmp_path/"paired-report.json"
    assert cli.main([str(example), "--compare-qqq", "--write-report", str(report)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["status"] == "CALCULATED_DECLARED_PAIRED_BOOKS"
    result = json.loads(report.read_text(encoding="utf-8"))["payload"]
    assert result["ending_nav_difference_usd"] == pytest.approx(-64.1)
    assert not result["equal_cost_policy_certified"] and not result["benchmark_buy_hold_certified"]


def test_inspector_reads_source_as_literals_and_never_runs_it(tmp_path):
    path, source = tmp_path/"ledger.db", tmp_path/"import-noexecute.py"
    with sqlite3.connect(path) as con:
        con.execute("CREATE TABLE trades(date,ticker,action,quantity,price,amount_krw,trade_group_id,leg_type,memo)")
        con.execute("INSERT INTO trades VALUES(?,?,?,?,?,?,?,?,?)", row(1)[1:])
    raw = import_source(); source.write_bytes(raw)
    original = path.read_bytes()
    result = inspect.run(str(path), "2026-10-02", import_source=source,
                         expected_import_sha256=hashlib.sha256(raw).hexdigest())
    assert result["historical_origin"]["historical_rows"] == 1
    assert not result["historical_origin"]["broker_original_verified"]
    assert path.read_bytes() == original
    with pytest.raises(ValueError, match="TOGETHER"):
        inspect.run(str(path), "2026-10-02", import_source=source)


def test_inspector_owns_ro_connection_and_retired_path_never_reaches_resolver(tmp_path, monkeypatch, capsys):
    path = tmp_path/"ledger.db"
    with sqlite3.connect(path) as con:
        con.execute("CREATE TABLE trades(date,ticker,action,quantity,price,amount_krw,trade_group_id,leg_type,memo)")
        con.execute("INSERT INTO trades VALUES(?,?,?,?,?,?,?,?,?)", row(1)[1:])
    before = path.read_bytes()
    monkeypatch.setattr(database, "require_database_path", lambda: path)
    r = inspect.run(None, "2026-10-02")
    assert r["unclassified_cash_rows"] == 1 and not r["db_writes"]
    assert path.read_bytes() == before
    assert inspect.main(["--database", str(path), "--end", "2026-10-02"]) == 0
    assert "[REBAL]" not in capsys.readouterr().out
    def forbidden(*args):
        raise AssertionError("retired path reached resolver")
    monkeypatch.setattr(database, "require_database_path", forbidden)
    assert inspect.run(str(path), "2026-10-02")["unclassified_cash_rows"] == 1
    with pytest.raises(ValueError, match="RETIRED"):
        inspect.run("G:\\내 드라이브\\chronos-fleet-db\\chronos.db")
