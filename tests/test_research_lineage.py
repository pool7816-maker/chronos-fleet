"""Company research references are checked only on synthetic, local documents."""
import hashlib
import json

import pytest

from chronos_mcp.research import ResearchCatalog, RecordChanged


def put(root, name, obj, month="2026.09"):
    path = root / "2026" / month / "개별기업" / "CRWD" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return path


def query(root, **kw):
    return ResearchCatalog(root).query("COMPANY_ANALYSIS", ticker="CRWD", count=1, **kw)


def codes(selection):
    return {i["code"] for i in selection.coverage["issues"]}


@pytest.mark.parametrize("name,field", [
    ("CRWD_cardB_20260904.json", "analysis_as_of"),
    ("CRWD_cardB_20260904.json", "last_analyzed_at"),
    ("CRWD_cardC_FROZEN_20260904.json", "forecast_as_of"),
    ("CRWD_decision_20260904.json", "decision_as_of"),
    ("CRWD_decide_state_20260904.json", "last_decided_at"),
    ("QA_20260904.json", "as_of"),
])
def test_role_date_conflicts_are_not_selected_as_valid(tmp_path, name, field):
    put(tmp_path, name, {"ticker": "CRWD", field: "2026-09-03T12:00:00+09:00"})
    selection = query(tmp_path)
    assert "CONTENT_DATE_CONFLICT" in codes(selection)
    assert selection.records[0].metadata["selection_state"] == "REVIEW_REQUIRED"


def test_old_event_forecast_date_not_misread_as_current_analysis_date(tmp_path):
    put(tmp_path, "CRWD_EVENT_SCORECARD_20260904.json", {
        "ticker": "CRWD", "forecast_as_of": "2026-08-12", "resolved_as_of": "2026-09-04"})
    selection = query(tmp_path)
    assert "CONTENT_DATE_CONFLICT" not in codes(selection)
    assert selection.records[0].metadata["content_dates"] == {"resolved_as_of": "2026-09-04"}


def test_wrong_ticker_and_invalid_content_date_are_flagged(tmp_path):
    put(tmp_path, "CRWD_cardB_20260904.json", {"ticker": "WMT", "analysis_as_of": "2026-99-04"})
    assert {"CONTENT_TICKER_CONFLICT", "INVALID_CONTENT_DATE"} <= codes(query(tmp_path))


def test_hash_matched_and_forecast_id_linked(tmp_path):
    card = put(tmp_path, "CRWD_cardB_20260904.json", {"ticker": "CRWD", "analysis_as_of": "2026-09-04"})
    put(tmp_path, "CRWD_cardC_FROZEN_20260904.json", {
        "ticker": "CRWD", "forecast_id": "new-id", "forecast_as_of": "2026-09-04",
        "input_cardB_hash": hashlib.sha256(card.read_bytes()).hexdigest()})
    put(tmp_path, "CRWD_decision_20260904.json", {"ticker": "CRWD", "forecast_id": "new-id"})
    selection = query(tmp_path)
    checks = selection.groups[0]["lineage"]["checks"]
    assert {c["state"] for c in checks} == {"RAW_SHA256_MATCH", "MATCH"}
    assert selection.groups[0]["state"] == "PARTIAL"  # no semantic/whole-bundle certification


def test_unknown_hash_encoding_and_wrong_forecast_id_are_visible(tmp_path):
    put(tmp_path, "CRWD_cardB_20260904.json", {"ticker": "CRWD"})
    put(tmp_path, "CRWD_cardC_FROZEN_20260904.json", {
        "ticker": "CRWD", "forecast_id": "new", "input_cardB_hash": "0" * 64})
    put(tmp_path, "CRWD_decision_20260904.json", {"ticker": "CRWD", "forecast_id": "old"})
    assert {"CARD_B_HASH_NOT_VERIFIED", "FORECAST_ID_CONFLICT"} <= codes(query(tmp_path))


def test_prior_month_reference_is_readable_but_not_latest_or_recursive(tmp_path):
    prior = put(tmp_path, "CRWD_cardB_20260812.json", {
        "ticker": "CRWD", "analysis_as_of": "2026-08-12",
        "history_handshake": {"prior_cardB": "do-not-follow.json"}}, month="2026.08")
    put(tmp_path, "CRWD_cardB_20260904.json", {
        "ticker": "CRWD", "analysis_as_of": "2026-09-04",
        "history_handshake": {"prior_cardB": prior.name}})
    selection = query(tmp_path)
    assert len(selection.groups) == 1
    older = next(r for r in selection.records if r.metadata["analysis_date"] == "2026-08-12")
    assert older.metadata["selection_state"] == "REFERENCED_HISTORY_NOT_LATEST"
    assert selection.groups[0]["lineage"]["checks"][0]["state"] == "RESOLVED_REFERENCE"
    assert ResearchCatalog(tmp_path).read(selection, older.metadata["record_id"])["body_read"]
    prior.write_text("changed", encoding="utf-8")
    with pytest.raises(RecordChanged):
        ResearchCatalog(tmp_path).read(selection, older.metadata["record_id"])
    newest = next(r for r in selection.records if r.metadata["analysis_date"] == "2026-09-04")
    with pytest.raises(RecordChanged):
        ResearchCatalog(tmp_path).read(selection, newest.metadata["record_id"])


@pytest.mark.parametrize("name,expected", [
    ("../../outside.json", "UNSAFE_HISTORY_REFERENCE"),
    ("https://example.com/x.json", "UNSAFE_HISTORY_REFERENCE"),
    ("missing.json", "MISSING_OR_AMBIGUOUS_HISTORY_REFERENCE"),
    ("CRWD_cardB_20260904.json", "INVALID_HISTORY_REFERENCE"),
])
def test_missing_unsafe_and_self_references_fail_closed(tmp_path, name, expected):
    put(tmp_path, "CRWD_cardB_20260904.json", {"ticker": "CRWD", "history_handshake": {"prior_cardB": name}})
    assert expected in codes(query(tmp_path))


def test_source_qa_pass_is_self_report_not_verified(tmp_path):
    put(tmp_path, "QA_20260904.json", {"ticker": "CRWD", "status": "PASS"})
    selection = query(tmp_path)
    assert selection.records[0].metadata["source_qa_is_self_report"] is True
    assert selection.groups[0]["state"] == "PARTIAL"
