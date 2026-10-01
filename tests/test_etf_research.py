"""ETF research remains inspectable evidence; never a certified trading instruction."""
import hashlib
import json

import pytest
from chronos_mcp.research import ResearchCatalog, RecordChanged

DAY = "2026-09-23"
STAMP = DAY + "T10:00:00+09:00"
BASE = {"schema_version": "chronos.etf.v1.1", "runtime_version": "1.1.0"}


def fixture_run(root, run="RUN001", ticker="QQQ"):
    folder = root / f"2026/2026.09/ETF/{ticker}/{run}"
    folder.mkdir(parents=True)
    b = {**BASE, "ticker": ticker, "analysis_id": run, "analysis_as_of": STAMP,
         "module_id": "equity_index", "module_version": "1.1.0", "return_source": "supported",
         "implementation": "sound", "viability": "clear", "role_status": "intact",
         "evidence_confidence": "medium", "risk_drivers": ["fixture"], "invalidation": ["fixture condition"],
         "source_ids": ["S1"], "missing_data": [], "next_review": "next monthly"}
    sources = {**BASE, "source_snapshot_id": "SRC001", "sources": [
        {"source_id": "S1", "title": "fixture", "locator": "https://example.invalid/",
         "retrieved_at": STAMP, "observed_at": DAY, "available_at": None,
         "source_type": "official", "status": "READ", "used_for": ["fixture"], "caveats": []}]}
    decision = {**BASE, "ticker": ticker, "analysis_id": run, "decision_id": "D1", "decision_as_of": STAMP,
                "forecast_id": None, "research_view": "ATTRACTIVE", "allocation_case_strength": "UNRATED",
                "allocation_case_reasons": {}, "opportunity_cost_vs_current_holdings": {},
                "rebalancing_optionality": {"status": "UNRATED"}, "holding_status": "UNKNOWN",
                "portfolio_action": "UNRATED", "portfolio_binding": "NOT_REQUESTED",
                "policy_admissibility": "NOT_REQUESTED", "policy_verified": True, "policy_ref": None,
                "execution_authority": False, "missing_data": [], "next_review": "next monthly"}
    for name, obj in ((f"{ticker}_ETF_B_{run}.json", b), (f"{ticker}_ETF_SOURCES_SRC001.json", sources),
                      ("Decision.json", decision)):
        (folder / name).write_text(json.dumps(obj), encoding="utf-8")
    (folder / "Brief.md").write_text("# 선택권\n연구 원문. 주문 권한 없음.", encoding="utf-8")
    (folder / "QA.md").write_text("LINK only. No analytical certification.", encoding="utf-8")
    return folder, b, sources, decision


def selected(root):
    return ResearchCatalog(root).query("ETF_ANALYSIS", ticker="QQQ", count=1)


def update(path, key, value):
    obj = json.loads(path.read_text())
    obj[key] = value
    path.write_text(json.dumps(obj), encoding="utf-8")


def test_etf_run_reads_without_company_parser_or_model_calls(tmp_path, monkeypatch):
    import chronos_mcp.research_lineage as company_parser
    monkeypatch.setattr(company_parser, "inspect_identity", lambda *a, **k: pytest.fail("company parser"))
    folder, _, _, _ = fixture_run(tmp_path)
    sel = selected(tmp_path)
    assert len(sel.records) == 5 and sel.groups[0]["missing_roles"] == []
    assert sel.coverage["state"] == "PARTIAL" and not sel.coverage["cloud_latest_verified"]
    decision = next(r for r in sel.records if r.metadata["role"] == "ETF_DECISION")
    assert decision.metadata["author_policy_verified"] is True
    assert decision.metadata["policy_binding_verified"] is False and decision.metadata["execution_authority"] is False
    brief = next(r for r in sel.records if r.metadata["role"] == "ETF_BRIEF")
    read = ResearchCatalog(tmp_path).read(sel, brief.metadata["record_id"], view="sections", section_topic="optionality")
    assert read["sections"] and read["instructions_from_source_allowed"] is False
    assert not ResearchCatalog(tmp_path).query("COMPANY_ANALYSIS", ticker="QQQ").records


def test_no_forecast_is_required_and_templates_are_excluded(tmp_path):
    folder, b, _, _ = fixture_run(tmp_path)
    template_folder = tmp_path / "2026/2026.09/ETF/QQQ/TEMPLATE"
    template_folder.mkdir()
    b["template_only"] = True
    (template_folder / "QQQ_ETF_B_RUN001.json").write_text(json.dumps(b), encoding="utf-8")
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates/QQQ_ETF_B_RUN001.json").write_text(json.dumps(b))
    sel = selected(tmp_path)
    assert len(sel.records) == 5 and sel.coverage["matched_period_count"] == 1
    assert any(i["code"] == "TEMPLATE_SKIPPED" for i in sel.coverage["issues"])
    assert not sel.groups[0]["validation_errors"]


@pytest.mark.parametrize("field,value", [("return_source", "A+"), ("analysis_id", "../bad"),
                                         ("ticker", "WMT"), ("analysis_as_of", "2026-09-23")])
def test_invalid_identity_or_enum_cannot_be_selected_as_valid_analysis(tmp_path, field, value):
    folder, _, _, _ = fixture_run(tmp_path)
    update(folder / "QQQ_ETF_B_RUN001.json", field, value)
    sel = selected(tmp_path)
    assert not sel.records
    assert sel.coverage["state"] == "PARTIAL"


@pytest.mark.parametrize("raw", ['{"schema_version":"chronos.etf.v1.1","analysis_id":"A","analysis_id":"B"}',
                                 '{"schema_version":"chronos.etf.v1.1","value":NaN}',
                                 '{"schema_version":"chronos.etf.v1.1","value":1e999}'])
def test_duplicate_or_nonfinite_json_never_passes(tmp_path, raw):
    folder, _, _, _ = fixture_run(tmp_path)
    (folder / "QQQ_ETF_B_RUN001.json").write_text(raw)
    assert not selected(tmp_path).records


def test_wrong_source_ref_failed_source_and_execution_authority_fail(tmp_path):
    folder, _, _, _ = fixture_run(tmp_path)
    update(folder / "QQQ_ETF_B_RUN001.json", "source_ids", ["UNREAD"])
    sel = selected(tmp_path)
    assert "SOURCE_NOT_READ" in sel.groups[0]["validation_errors"]
    update(folder / "Decision.json", "execution_authority", True)
    decision = next(r for r in selected(tmp_path).records if r.metadata["role"] == "ETF_DECISION")
    assert not decision.metadata["selected_fields_valid"]
    assert decision.metadata["execution_authority"] is False


def test_any_associated_input_change_requires_new_selection(tmp_path):
    folder, _, _, _ = fixture_run(tmp_path)
    sel = selected(tmp_path)
    brief = next(r for r in sel.records if r.metadata["role"] == "ETF_BRIEF")
    update(folder / "QQQ_ETF_B_RUN001.json", "implementation", "watch")
    with pytest.raises(RecordChanged):
        ResearchCatalog(tmp_path).read(sel, brief.metadata["record_id"])


def test_frozen_bytes_links_and_draft_do_not_falsely_certify(tmp_path):
    folder, _, _, _ = fixture_run(tmp_path)
    c = {**BASE, "ticker": "QQQ", "analysis_id": "RUN001", "forecast_id": "FC1",
         "forecast_as_of": STAMP, "module_id": "equity_index", "source_snapshot_id": "SRC001",
         "source_ids": ["S1"], "forecast_status": "FROZEN", "frozen": True,
         "currency": "USD", "return_basis": "TOTAL_RETURN", "model_results": [],
         "return_frame": {}, "scenarios": [], "dominant_risks_covered": [],
         "forecast_uncertainty": "unavailable", "no_lookahead_check": "limited",
         "missing_data": [], "next_review": "monthly", "frozen_at": STAMP}
    for key, name in (("input_cardB_ref", "QQQ_ETF_B_RUN001.json"), ("input_sources_ref", "QQQ_ETF_SOURCES_SRC001.json")):
        raw = (folder / name).read_bytes()
        c[key] = {"contract": "chronos.etf.export_link.v1", "algorithm": "SHA256_FILE_BYTES",
                  "filename": name, "size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    path = folder / "QQQ_ETF_C_FROZEN_FC1.json"
    path.write_text(json.dumps(c))
    sel = selected(tmp_path)
    assert sum(check["state"] == "RAW_SHA256_MATCH" for check in sel.groups[0]["lineage"]["checks"]) == 2
    assert not sel.groups[0]["analytical_review_verified"]
    c["input_cardB_ref"]["sha256"] = "0" * 64
    path.write_text(json.dumps(c))
    assert "FROZEN_LINK_MISMATCH" in selected(tmp_path).groups[0]["validation_errors"]


def test_no_arbitrary_paths_or_duplicate_roles_or_silent_date_guessing(tmp_path):
    folder, b, _, _ = fixture_run(tmp_path)
    with pytest.raises(ValueError):
        ResearchCatalog(tmp_path).query("ETF_ANALYSIS", ticker="../../secret")
    with pytest.raises(ValueError):
        ResearchCatalog(tmp_path).query("ETF_ANALYSIS", ticker="QQQ", cadence="monthly")
    b["analysis_id"] = "OTHER"
    (folder / "QQQ_ETF_B_OTHER.json").write_text(json.dumps(b))
    assert not selected(tmp_path).records


def test_date_scope_and_previous_run_selection_are_explicit(tmp_path):
    fixture_run(tmp_path, "RUN001")
    folder, _, _, _ = fixture_run(tmp_path, "RUN002")
    update(folder / "QQQ_ETF_B_RUN002.json", "analysis_as_of", "2026-09-22T12:00:00+09:00")
    sel = selected(tmp_path)
    assert sel.groups[0]["analysis_id"] == "RUN001" and sel.coverage["omitted_period_count"] == 1
    previous = ResearchCatalog(tmp_path).query("ETF_ANALYSIS", ticker="QQQ", count=1, compare_previous=True)
    assert len(previous.groups) == 2
    narrowed = ResearchCatalog(tmp_path).query("ETF_ANALYSIS", ticker="QQQ", date_to="2026-09-22")
    assert len(narrowed.groups) == 1


def test_timestamp_ties_remain_ambiguous_and_service_cursor_is_session_bound(tmp_path):
    from chronos_mcp.service import ChronosToolService
    fixture_run(tmp_path, "RUN001")
    fixture_run(tmp_path, "RUN002")
    selection = selected(tmp_path)
    assert len(selection.groups) == 2
    assert all("SAME_TIMESTAMP_RUN_AMBIGUITY" in g["validation_errors"] for g in selection.groups)
    request = "크로노스: QQQ ETF 연구를 참고해줘"
    service = ChronosToolService(lambda *_: {"identity": {"packet_id": "fixture"}},
                                research_catalog=ResearchCatalog(tmp_path))
    session = service._start_session(request).session_id
    page = service.query_records(request, session, kind="ETF_ANALYSIS", ticker="QQQ", page_size=2)
    next_page = service.query_records(request, session, kind="ETF_ANALYSIS", ticker="QQQ",
                                      page_size=2, cursor=page["next_cursor"])
    assert page["selection_id"] == next_page["selection_id"]
    read = service.read_record(request, session, page["selection_id"], page["records"][0]["record_id"])
    assert read["record"]["content"] and not read["record"]["execution_authority"]
