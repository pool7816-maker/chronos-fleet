"""Phase110 fixtures only: no live APIs, operational DB, or Drive writes."""
from datetime import date
import hashlib
import json
import sqlite3

import pytest

from review_bundle import (build_bundle, capture_inputs, indicator_evidence, publish_bundle,
                           read_snapshot, strict_json)
from analyzers.policy_adapter import policy_bands
from config import ADAPTIVE_GROWTH_POLICY
from research_topics import TOPICS, TOPIC_PATTERNS, normalize_topic
from advisor.journal_excerpt import select_journal_excerpt
from chronos_mcp.research_sections import read_sections

DAY = "2026-09-23"
NOW = DAY + "T12:00:00+09:00"


def row(keyword="VIX", value=20, observed=DAY, **extra):
    return {"keyword": keyword, "value": value, "materialization_date": DAY,
            "source": "fixture", "observation_date": observed, "fetch_status": "ok",
            "retrieved_at": NOW, **extra}


def inputs():
    return {"today": DAY, "history_start": "2025-09-23", "market_rows": [row()],
            "collection_runs": [], "trade_revision": 7, "buffer_states": [],
            "portfolio": {"found": True, "dirty": False, "integrity_ok": True, "date": DAY,
                          "source_revision": 7, "daily_rows": [
                              {"ticker": "QLD", "market_value_usd": 500, "target_weight_pct": 99},
                              {"ticker": "QQQM", "market_value_usd": 100},
                              {"ticker": "NVDA", "market_value_usd": 100},
                              {"ticker": "SGOV", "market_value_usd": 200}]},
            "policy": {"as_of_date": DAY, "market_state": "Green", "bands": policy_bands("Green"),
                       "policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"]},
            "cash_evidence": {"ledger_cash_usd": 100}, "cash_reconciliation": {"found": False},
            "user_constraints": {}, "satellite_themes": {}}


def bundle(data=None):
    return build_bundle(data or inputs(), created_at=NOW, code_revision="fixture")


def test_missing_current_never_uses_last_valid_or_normal_state():
    data = inputs()
    data["market_rows"] += [row(value=None), row(value=19, observed="2026-09-22", materialization_date="2026-09-22")]
    data["buffer_states"] = [{"date": DAY, "indicator": "VIX", "state": "정상"}]
    exported = strict_json(bundle(data)["market.json"])
    vix = next(r for r in exported["indicators"] if r["keyword"] == "VIX")
    assert vix["value"] is None and vix["dependent_status"] == "NA"
    assert vix["last_valid"]["value"] == 19
    assert vix["available_at"] is None
    assert exported["shadow_deployment"]["status"] == "NOT_EVALUATED"


def test_stateful_skew_is_preserved_not_reclassified_by_fixed_threshold():
    data = inputs()
    data["market_rows"] = [row("SKEW", 143)]
    data["buffer_states"] = [{"date": DAY, "indicator": "SKEW", "state": "위험", "triggered_at": "2026-09-21"}]
    skew = next(r for r in strict_json(bundle(data)["market.json"])["indicators"] if r["keyword"] == "SKEW")
    assert skew["dependent_status"] == "위험"
    assert skew["state_basis"] == "RECORDED_STATE_SAME_DATE"


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), "#N/A"])
def test_invalid_number_is_null_and_na(value):
    evidence = indicator_evidence(row(value=value), DAY, max_age=2, recorded_state={"state": "normal"})
    assert evidence["value"] is None and evidence["dependent_status"] == "NA"


def test_monthly_freshness_uses_existing_cadence_limit():
    evidence = indicator_evidence(row("SAHM_RULE", .2, "2026-08-01"), DAY, max_age=50)
    assert evidence["quality"] == "OK" and evidence["cadence"] == "monthly"
    missing = indicator_evidence(row(observed=None), DAY, max_age=2)
    assert missing["quality"] == "NA"
    unset = indicator_evidence(row("UNKNOWN"), DAY, max_age=None)
    assert unset["unit"] is None and unset["quality"] == "NA"
    assert indicator_evidence(row(observed="2026-09-24"), DAY, max_age=2)["quality"] == "NA"


def test_one_cash_denominator_and_no_satellite_target_or_legacy_fallback(monkeypatch):
    import database
    import analyzers.cash_accounting as cash
    monkeypatch.setattr(database, "get_connection", lambda: pytest.fail("unexpected DB read"))
    monkeypatch.setattr(cash, "satellite_theme_map", lambda: pytest.fail("unexpected theme read"))
    exported = strict_json(bundle()["portfolio.json"])
    assert exported["status"] == "OK" and exported["total_value_usd"] == 1000
    assert exported["cash_value_usd"] == 100 and exported["sgov_value_usd"] == 200
    assert exported["cash_equiv_value_usd"] == 300
    holdings = {r["ticker"]: r for r in exported["holdings"]}
    assert holdings["QLD"]["target_pct"] == pytest.approx(29) and holdings["NVDA"]["target_pct"] is None
    bands = {r["ticker"]: r for r in exported["band_rows"]}
    assert bands["QQQM"]["current_pct"] == 20 and bands["QQQM"]["target_pct"] == 11
    assert exported["execution_authority"] is False
    data = inputs(); data["portfolio"]["dirty"] = True
    assert strict_json(bundle(data)["portfolio.json"])["status"] == "BLOCKED_PORTFOLIO_AUTHORITY"
    data = inputs(); data["cash_evidence"]["ledger_cash_usd"] = None
    assert strict_json(bundle(data)["portfolio.json"])["status"] == "BLOCKED_POLICY_ACCOUNTING"


def test_manifest_binds_files_and_publish_refuses_overwrite_or_corruption(tmp_path):
    files = bundle()
    output = tmp_path / "export"
    result = publish_bundle(files, output)
    assert result["cloud_synced"] is False
    for name, spec in strict_json((output / "manifest.json").read_bytes())["files"].items():
        assert hashlib.sha256((output / name).read_bytes()).hexdigest() == spec["sha256"]
    with pytest.raises(FileExistsError):
        publish_bundle(files, output)
    corrupted = dict(files, **{"market.json": b"changed"})
    with pytest.raises(ValueError, match="hash mismatch"):
        publish_bundle(corrupted, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_incomplete_export_has_no_manifest(tmp_path, monkeypatch):
    from pathlib import Path
    original = Path.open
    def fail(path, *args, **kwargs):
        if path.name == "portfolio.json" and args and args[0] == "xb":
            raise OSError("fixture disk failure")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "open", fail)
    with pytest.raises(OSError):
        publish_bundle(bundle(), tmp_path / "incomplete")
    assert not (tmp_path / "incomplete" / "manifest.json").exists()


@pytest.mark.parametrize("raw", ['{"a":1,"a":2}', '{"a":NaN}', '{"a":1e999}', '[]'])
def test_strict_contract_rejects_ambiguous_or_nonfinite_json(raw):
    with pytest.raises(ValueError):
        strict_json(raw)


def test_sqlite_readonly_snapshot_remains_consistent_during_writer_commit(tmp_path):
    path = tmp_path / "fixture.db"
    with sqlite3.connect(path) as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE evidence(value INTEGER)")
        con.execute("INSERT INTO evidence VALUES(1)")
    with read_snapshot(path) as reader:
        assert reader.execute("SELECT value FROM evidence").fetchone()[0] == 1
        with sqlite3.connect(path) as writer:
            writer.execute("UPDATE evidence SET value=2")
        assert reader.execute("SELECT value FROM evidence").fetchone()[0] == 1
        with pytest.raises(sqlite3.OperationalError):
            reader.execute("UPDATE evidence SET value=3")
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT value FROM evidence").fetchone()[0] == 2


def test_capture_supplied_connection_never_reopens_or_writes(temp_db, monkeypatch):
    import database
    path = database.require_database_path(write=False)
    temp_db.add_indicator("VIX", 20, date.today().isoformat())
    monkeypatch.setattr(database, "get_connection", lambda: pytest.fail("unexpected separate connection"))
    with read_snapshot(path) as con:
        before = con.total_changes
        data = capture_inputs(con, today=date.today().isoformat(), history_days=20)
        assert data["market_rows"] and con.total_changes == before
        assert con.execute("SELECT 1").fetchone()[0] == 1


def test_shared_topics_and_original_span_hashes():
    codes = [code for code, _, _, _ in TOPICS]
    assert len(codes) == len(set(codes)) and set(codes) | {"all"} == set(TOPIC_PATTERNS)
    assert normalize_topic("current_assessment") == "assessment"
    assert normalize_topic("action_conditions") == "actions"
    text = "# 소개\n" + "소개 " * 2000
    for code, label, _, _ in TOPICS:
        text += "\n## " + label + "\n" + code + " 원문 참고.\n"
    excerpt, meta = select_journal_excerpt(text, 3000)
    for code in ("opportunity", "deployment", "process_outcome", "optionality", "stage_constraints"):
        assert code in meta["covered_topics"]
        assert read_sections(text, "sections", None, 0, code)["sections"]
    for span in meta["selected_spans"]:
        original = text[span["start_character"]:span["end_character_exclusive"]]
        assert original in excerpt
        assert span["sha256"] == hashlib.sha256(original.encode()).hexdigest()
    assert meta["semantic_completeness_verified"] is False


def test_panel_load_is_inert_and_failed_rebuild_clears_old_download(monkeypatch):
    from contextlib import nullcontext
    from ui.review_bundle_panel import render_review_bundle_panel
    import review_bundle
    class UI:
        session_state = {"review_bundle_download": {"bytes": b"old", "created_at": NOW,
                           "market_date": DAY, "portfolio_status": "OK"}}
        clicked = False
        def expander(self, *args, **kwargs): return nullcontext()
        def caption(self, *args, **kwargs): pass
        def button(self, *args, **kwargs): return self.clicked
        def download_button(self, *args, **kwargs): pass
        def error(self, *args, **kwargs): pass
    ui = UI()
    monkeypatch.setattr(review_bundle, "capture_current_bundle", lambda **k: pytest.fail("load I/O"))
    render_review_bundle_panel(ui)
    def fail(**kwargs): raise ValueError("fixture missing data")
    monkeypatch.setattr(review_bundle, "capture_current_bundle", fail)
    ui.clicked = True
    render_review_bundle_panel(ui)
    assert "review_bundle_download" not in ui.session_state
