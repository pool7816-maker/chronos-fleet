"""New research export/check round trips using synthetic files only."""
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path

import pytest

from company_research_integrity import parse_json, publish_new, verify_link
from chronos_mcp.research import ResearchCatalog, RecordChanged

NOW = datetime(2026, 9, 11, 12, tzinfo=timezone(timedelta(hours=9)))


@pytest.fixture
def draft(tmp_path):
    b = tmp_path / "WMT_cardB_20260911.json"
    b.write_bytes(b'\xef\xbb\xbf' + json.dumps({"ticker": "WMT", "analysis_as_of": "2026-09-11", "quality_score": 85}, indent=2).replace("\n", "\r\n").encode())
    c = tmp_path / "new_draft.json"
    c.write_text(json.dumps({"ticker": "WMT", "forecast_id": "20260911_WMT_TEST_REV1",
                            "forecast_as_of": "2026-09-11T11:00:00+09:00", "forecast_status": "DRAFT",
                            "frozen": False, "scenario_distribution": {"test_value": 123.45}}), encoding="utf-8")
    return b, c, tmp_path / "export"


def publish(draft):
    return publish_new(*draft, confirm_new=True, now=NOW)


def change(path, **fields):
    obj = parse_json(path.read_bytes())
    obj.update(fields)
    path.write_text(json.dumps(obj), encoding="utf-8")


def test_export_preserves_inputs_and_all_financial_values(draft):
    b, c, out = draft
    before = b.read_bytes(), c.read_bytes()
    result = publish(draft)
    assert result["state"] == "LINK_VERIFIED"
    assert not result["semantic_qa_verified"]
    assert not result["producer_authenticity_verified"]
    assert (b.read_bytes(), c.read_bytes()) == before
    assert Path(result["card_b"]).read_bytes() == before[0]
    sealed = parse_json(Path(result["card_c"]).read_bytes())
    assert sealed["scenario_distribution"] == parse_json(before[1])["scenario_distribution"]
    assert sealed["input_cardB_hash"] == hashlib.sha256(before[0]).hexdigest()
    assert sealed["frozen"] is True
    assert len(list(out.iterdir())) == 2
    assert not (out / "INCOMPLETE_DO_NOT_UPLOAD.txt").exists()
    assert verify_link(before[0], sealed, b.name)["state"] == "LINK_VERIFIED"


def test_existing_directory_and_default_call_never_write(draft):
    with pytest.raises(ValueError, match="CONFIRMATION"):
        publish_new(*draft, now=NOW)
    assert not draft[2].exists()
    draft[2].mkdir()
    sentinel = draft[2] / "preserve.txt"
    sentinel.write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError, match="DIRECTORY"):
        publish(draft)
    assert sentinel.read_text() == "keep"


@pytest.mark.parametrize("fields", [
    {"frozen": True}, {"frozen_at": "2026-09-11"},
    {"forecast_status": "FROZEN"}, {"input_cardB_hash": "old-value"},
    {"input_cardB_ref": {"old": "reference"}},
    {"forecast_as_of": "2026-08-28"}, {"forecast_as_of": "2026-09-12"},
    {"forecast_id": "../unsafe"}, {"ticker": "CRWD"},
    {"forecast_as_of": "2026-09-11T10:00:00"},
])
def test_old_forecasts_and_invalid_drafts_are_not_repaired(draft, fields):
    change(draft[1], **fields)
    before = draft[1].read_bytes()
    with pytest.raises(ValueError):
        publish(draft)
    assert draft[1].read_bytes() == before
    assert not draft[2].exists()


@pytest.mark.parametrize("raw", [b'{"ticker":"WMT","ticker":"CRWD"}', b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e999}', b'[]'])
def test_ambiguous_or_nonfinite_json_rejected(raw):
    with pytest.raises(ValueError):
        parse_json(raw)


def test_same_day_frozen_export_cannot_be_resealed(draft, tmp_path):
    result = publish(draft)
    with pytest.raises(ValueError, match="RESEALED"):
        publish_new(result["card_b"], result["card_c"], tmp_path / "again", confirm_new=True, now=NOW)


@pytest.mark.parametrize("field,value", [
    ("algorithm", "MD5"), ("contract", "unknown"), ("filename", "../other.json"),
    ("sha256", "0" * 64), ("analysis_date", "2026-09-10"), ("ticker", "CRWD"),
    ("size_bytes", 0),
])
def test_tampered_explicit_reference_not_accepted(draft, field, value):
    result = publish(draft)
    c = parse_json(Path(result["card_c"]).read_bytes())
    c["input_cardB_ref"][field] = value
    with pytest.raises(ValueError):
        verify_link(draft[0].read_bytes(), c, draft[0].name)


def test_new_export_is_automatically_verified_by_existing_reader(draft, tmp_path):
    root = tmp_path / "drive"
    parent = root / "2026/2026.09/개별기업"
    parent.mkdir(parents=True)
    result = publish_new(draft[0], draft[1], parent / "WMT", confirm_new=True, now=NOW)
    catalog = ResearchCatalog(root)
    selection = catalog.query("COMPANY_ANALYSIS", ticker="WMT", count=1)
    checks = selection.groups[0]["lineage"]["checks"]
    assert any(c["state"] == "DECLARED_LINK_VERIFIED" for c in checks)
    assert selection.groups[0]["state"] == "PARTIAL"  # link, not overall investing QA
    assert selection.groups[0]["lineage"]["reference_usable"]
    card = next(r for r in selection.records if r.metadata["role"] == "CARD_C")
    assert catalog.read(selection, card.metadata["record_id"])["body_read"]
    changed = Path(result["card_b"])
    changed.write_bytes(changed.read_bytes() + b'\n')
    with pytest.raises(RecordChanged):
        catalog.read(selection, card.metadata["record_id"])
    again = catalog.query("COMPANY_ANALYSIS", ticker="WMT", count=1)
    assert any(c["state"] == "DECLARED_LINK_INVALID" for c in again.groups[0]["lineage"]["checks"])
    # A failed link does not erase or prevent inspecting a legacy/reference document.
    card = next(r for r in again.records if r.metadata["role"] == "CARD_C")
    assert catalog.read(again, card.metadata["record_id"])["body_read"]


def test_declared_unknown_contract_does_not_fall_back_to_matching_legacy_hash(draft, tmp_path):
    parent = tmp_path / "drive/2026/2026.09/개별기업"
    parent.mkdir(parents=True)
    result = publish_new(draft[0], draft[1], parent / "WMT", confirm_new=True, now=NOW)
    path = Path(result["card_c"])
    obj = parse_json(path.read_bytes())
    obj["input_cardB_ref"]["algorithm"] = "unknown"
    path.write_text(json.dumps(obj), encoding="utf-8")
    selection = ResearchCatalog(tmp_path / "drive").query("COMPANY_ANALYSIS", ticker="WMT", count=1)
    states = {c["state"] for c in selection.groups[0]["lineage"]["checks"]}
    assert "DECLARED_LINK_INVALID" in states
    assert not {"RAW_SHA256_MATCH", "DECLARED_LINK_VERIFIED"} & states


def test_timezone_date_normalizes_to_kst_on_export_and_read(draft, tmp_path):
    change(draft[1], forecast_as_of="2026-09-10T23:00:00+00:00")
    parent = tmp_path / "drive/2026/2026.09/개별기업"
    parent.mkdir(parents=True)
    publish_new(draft[0], draft[1], parent / "WMT", confirm_new=True, now=NOW)
    selection = ResearchCatalog(tmp_path / "drive").query("COMPANY_ANALYSIS", ticker="WMT", count=1)
    assert not any(i["code"] == "CONTENT_DATE_CONFLICT" for i in selection.coverage["issues"])
    assert any(c["state"] == "DECLARED_LINK_VERIFIED" for c in selection.groups[0]["lineage"]["checks"])


def test_import_does_not_write_and_exporter_is_not_mcp_tool():
    from chronos_mcp.catalog import TOOL_NAMES
    assert len(TOOL_NAMES) == 14
    assert not any("publish" in name or "seal" in name or "write" in name for name in TOOL_NAMES)
