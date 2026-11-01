"""Synthetic source/candidate comparison; no provider request or production file."""
from copy import deepcopy
import json
from pathlib import Path
import socket
import sqlite3

import pytest

import inspect_source_quality as cli
import source_quality_review as quality
from research_observations import ResearchError, digest
from tests.test_source_delivery_review import snapshot
from tests.test_research_price_acquisition import offline, proposal
from tests.test_annex_history_writer import db

AT = "2026-10-04T15:30:00+00:00"


@pytest.fixture
def candidate(offline):
    import research_price_acquisition as acquisition
    p = proposal()
    result = acquisition.acquire(p, apply=True, expected_plan_sha256=p["sha256"])
    return quality.load_candidate(result["directory"], result["receipt_sha256"])


def raw():
    value = snapshot()
    value["rows"]["portfolio_etf"] = [
        [1, "2026-10-02", "QQQ", 100., "2026-09-28"],
        [2, "2026-10-02", "QQQ", 999., "2026-09-29"],
        [3, "2026-10-02", "QQQ", 102., "2026-09-30"],
        [4, "2026-10-02", "QQQ", 109., "2026-09-30"],
        [5, "2026-10-02", "QQQ", 104., "2026-10-02"],
        [6, "2026-10-02", "QQQ", 104., "2026-10-02"],
        [7, "2026-10-01", "QQQ", 103., None],
        [8, "2026-10-02", "QQQ", 10., "2026-09-26"],
        [9, "2026-10-02", "QQQ", 10., "2026-10-05"],
        [10, "2026-10-02", "QQQ", 0., "2026-10-01"],
    ]
    return value


def test_exact_differences_duplicates_gaps_and_unknown_dates_never_resolve(candidate):
    source = raw(); before = deepcopy(source); original = deepcopy(candidate)
    result = quality.review(source, AT, candidate)
    p = result["payload"]
    assert result["sha256"] == digest(p) and source == before and candidate == original
    assert p["delivery"]["sha256"] == digest(p["delivery"]["payload"])
    sessions = {r["session"]: r for r in p["sessions"]}
    assert sessions["2026-09-28"]["comparison"] == "EXACT_NUMERIC_MATCH"
    assert sessions["2026-09-29"]["comparison"] == "NUMERIC_OR_SEMANTICS_DIFFER"
    assert sessions["2026-09-29"]["stored_minus_candidate_usd"] == [898.]
    assert sessions["2026-09-30"]["state"] == "CONFLICTING_STORED_VALUES"
    assert sessions["2026-09-30"]["comparison"] == "CONFLICT_HAS_EXACT_MATCH"
    assert sessions["2026-09-30"]["stored_row_ids"] == [3, 4]
    assert sessions["2026-10-02"]["state"] == "REPEATED_SAME_VALUE"
    assert sessions["2026-10-01"]["state"] == "MISSING_STORED_DATE"
    assert sessions["2026-10-01"]["comparison"] == "RETROSPECTIVE_GAP_CANDIDATE"
    assert sessions["2026-10-01"]["stored_row_ids"] == []  # materialization isn't price_asof
    assert p["price_rows"][6]["price_asof"] is None
    assert p["summary"]["row_classifications"]["UNKNOWN_OR_INVALID_PRICE_ASOF"] == 1
    assert p["summary"]["row_classifications"]["NON_TRADING_SESSION"] == 1
    assert p["summary"]["row_classifications"]["FUTURE_PRICE_ASOF"] == 1
    assert p["summary"]["row_classifications"]["INVALID_PRICE_VALUE"] == 1
    assert sum(p["summary"]["price_states"].values()) == p["summary"]["window_sessions"]
    assert sum(p["summary"]["comparison_states"].values()) == p["summary"]["window_sessions"]
    assert p["candidate"]["sessions"] == 5
    assert p["candidate"]["known_at"] == json.loads(candidate["files"]["acquisition.json"])["retrieved_at"]
    assert all(p[k] is False for k in ("source_authenticity_certified", "historical_public_availability_certified",
        "price_repair_authorized", "backfill_authorized", "production_connected", "execution_authority", "db_writes", "external_network_used", "freshness_permission_granted"))
    assert p["freshness_policy_status"] == "UNSET"
    assert p["summary"]["rounding_diagnostics"]["overlap_sessions"] == 4
    assert p["summary"]["rounding_diagnostics"]["any_unadjusted_rounded2_match_sessions"] == 3
    assert p["summary"]["rounding_diagnostics"]["all_unadjusted_rounded2_match_sessions"] == 2
    assert all(not r["resolution_authorized"] and not r["original_price_semantics_verified"] for r in p["sessions"])
    assert all(not v["freshness_permission_granted"] for v in p["delivery"]["payload"]["sources"].values())


def test_no_artifact_is_not_artifact_failure_and_rounding_does_not_create_equality(candidate):
    p = quality.review(raw(), AT)["payload"]
    assert p["candidate"] is None and set(p["summary"]["comparison_states"]) == {"NO_CANDIDATE"}
    source = raw(); source["rows"]["portfolio_etf"][0][3] = 100.0000000001
    r = quality.review(source, AT, candidate)["payload"]
    assert next(x for x in r["sessions"] if x["session"] == "2026-09-28")["comparison"] == "NUMERIC_OR_SEMANTICS_DIFFER"


def test_rounding_is_diagnostic_not_price_model_or_resolution():
    diagnostic = quality._rounding_diagnostics([100.0, 99.0, 105.0], 100.004, 99.004)
    assert diagnostic[0]["equals_unadjusted_close_rounded_2dp"] is True
    assert diagnostic[1]["equals_provider_adjusted_close_rounded_2dp"] is True
    assert all(d["price_semantics_verified"] is False for d in diagnostic)
    assert not diagnostic[2]["equals_unadjusted_close_rounded_2dp"]


def test_unavailable_schema_never_becomes_year_of_missing_prices_or_verified_sources():
    source = raw(); source["schemas"]["portfolio_etf"] = []; source["rows"]["portfolio_etf"] = []
    source["schemas"]["indicator_meta"] = []; source["rows"]["indicator_meta"] = []
    p = quality.review(source, AT)["payload"]
    assert p["state"] == "UNAVAILABLE_PRICE_SCHEMA"
    assert p["sessions"] == [] and p["summary"]["window_sessions"] is None
    assert p["summary"]["price_states"] is None
    assert all(v["state"] == "UNAVAILABLE_SCHEMA" for v in p["delivery"]["payload"]["sources"].values())


@pytest.mark.parametrize("mutation", ["row-id", "duplicate-id", "ticker", "shape", "schema", "nonfinite", "row-limit", "primitive"])
def test_invalid_snapshot_contract_fails_closed(mutation):
    value = raw()
    if mutation == "row-id": value["rows"]["portfolio_etf"][0][0] = True
    elif mutation == "duplicate-id": value["rows"]["portfolio_etf"][1][0] = 1
    elif mutation == "ticker": value["rows"]["portfolio_etf"][0][2] = "SPY"
    elif mutation == "shape": value["rows"]["portfolio_etf"][0].pop()
    elif mutation == "schema": value["schemas"]["portfolio_etf"] = []
    elif mutation == "nonfinite": value["rows"]["portfolio_etf"][0][3] = float("nan")
    elif mutation == "row-limit": value["rows"]["portfolio_etf"] *= 81
    else: value["rows"]["portfolio_etf"][0][3] = {}
    with pytest.raises(ValueError): quality.review(value, AT)


@pytest.mark.parametrize("mutation", ["receipt", "csv", "manifest", "normalized", "clock"])
def test_candidate_receipt_file_meaning_and_time_are_bound(candidate, mutation):
    value = deepcopy(candidate); at = AT
    if mutation == "receipt": value["receipt_sha256"] = "0" * 64
    elif mutation == "csv": value["files"]["prices.csv"] += "bad"
    elif mutation == "manifest":
        m = json.loads(value["files"]["manifest.json"]); m["price_semantics"] = "ADJUSTED_CLOSE"
        value["files"]["manifest.json"] = json.dumps(m)
    elif mutation == "normalized": value["files"]["provider_normalized.json"] += " "
    else: at = "2026-10-04T10:00:00+00:00"
    with pytest.raises(ValueError): quality.review(raw(), at, value)


def test_pure_comparison_does_not_connect_or_fetch(candidate, monkeypatch):
    def forbid(*a, **k): pytest.fail("DB/network is forbidden")
    monkeypatch.setattr(socket, "socket", forbid)
    monkeypatch.setattr(sqlite3, "connect", forbid)
    import research_price_acquisition as acquisition
    monkeypatch.setattr(acquisition, "_fetch", forbid)
    assert quality.review(raw(), AT, candidate)["payload"]["state"] == "REVIEW_ONLY"


def test_capture_requires_owned_transaction_and_cli_preserves_file(db, monkeypatch):
    path = Path(db.execute("PRAGMA database_list").fetchone()[2])
    db.commit()
    with pytest.raises(ValueError, match="TRANSACTION_REQUIRED"): quality.capture(db, AT)
    db.execute("BEGIN"); before = db.total_changes
    assert quality.capture(db, AT)["payload"]["db_writes"] is False
    assert db.total_changes == before
    db.rollback(); original = path.read_bytes()
    assert cli.run(path, read_at=AT)["payload"]["db_writes"] is False and path.read_bytes() == original
    import database
    monkeypatch.setattr(database, "require_database_path", lambda: str(path))
    assert cli.run(read_at=AT)["payload"]["db_writes"] is False


def test_existing_inventory_window_and_classification_are_preserved(db):
    from annex_price_provenance import capture as existing_inventory
    db.commit(); db.execute("BEGIN")
    before = db.total_changes
    old = existing_inventory(db, AT)["payload"]
    new = quality.capture(db, AT)["payload"]
    assert new["window_start"] == old["window_start"]
    assert new["latest_completed_session"] == old["latest_completed_session"]
    assert [r["session"] for r in new["sessions"] if r["state"] == "MISSING_STORED_DATE"] == old["missing_stored_date_sessions"]
    assert [r["classification"] for r in new["price_rows"]] == [r["review_state"] for r in old["rows"]]
    assert db.total_changes == before
    db.rollback()


def test_cli_missing_retired_invalid_candidate_and_safe_error(tmp_path, monkeypatch, capsys):
    absent = tmp_path / "missing.db"
    with pytest.raises(FileNotFoundError): cli.run(absent)
    assert not absent.exists()
    with pytest.raises(ResearchError, match="CANDIDATE_AND_HASH"): cli.run(absent, candidate_directory=tmp_path)
    def forbid(*a, **k): pytest.fail("retired database must not be connected")
    monkeypatch.setattr(sqlite3, "connect", forbid)
    with pytest.raises(ResearchError, match="RETIRED"): cli.run("G:/내 드라이브/chronos-fleet-db/chronos.db")
    def fail(*a, **k): raise ValueError("sensitive personal path/token")
    monkeypatch.setattr(cli, "run", fail)
    assert cli.main([]) == 1
    assert "sensitive" not in capsys.readouterr().out


def test_explicit_candidate_directory_pins_bytes_and_does_not_search(candidate, tmp_path):
    folder = tmp_path / candidate["receipt_sha256"]; folder.mkdir()
    for name, data in candidate["files"].items(): (folder / name).write_bytes(data.encode())
    assert quality.load_candidate(folder, candidate["receipt_sha256"]) == candidate
    with pytest.raises(ResearchError, match="DIRECTORY"): quality.load_candidate(tmp_path, candidate["receipt_sha256"])
    with pytest.raises(ResearchError, match="HASH"): quality.load_candidate(folder, "bad")
    (folder / "prices.csv").write_bytes(b"x" * 4_000_001)
    with pytest.raises(ResearchError, match="SIZE"): quality.load_candidate(folder, candidate["receipt_sha256"])


def test_redirected_candidate_path_is_rejected_before_read(candidate, tmp_path, monkeypatch):
    path = tmp_path / candidate["receipt_sha256"]
    monkeypatch.setattr(Path, "is_symlink", lambda self: self == path)
    with pytest.raises(ResearchError, match="REDIRECT"): quality.load_candidate(path, candidate["receipt_sha256"])


def test_summary_only_default_and_exclusive_private_report(db, tmp_path, monkeypatch, capsys):
    path = Path(db.execute("PRAGMA database_list").fetchone()[2]); db.commit()
    result = cli.run(path, read_at=AT)
    monkeypatch.setattr(cli, "run", lambda *a, **k: result)
    assert cli.main([]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert "sessions" not in shown and "price_rows" not in shown and "candidate" not in shown
    target = tmp_path / "private-review.json"
    assert cli.main(["--write-review", str(target)]) == 0
    before = target.read_bytes()
    assert cli.main(["--write-review", str(target)]) == 1 and target.read_bytes() == before
