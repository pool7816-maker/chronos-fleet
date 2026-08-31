from datetime import date

from analyzers.system_health import (
    collection_run_details,
    findings_from_policy,
    findings_from_portfolio,
    findings_from_regime,
    summarize_findings,
)


def test_collection_details_parse_double_encoded_source_lists_for_ui():
    details = collection_run_details(
        "run-1",
        '["fetch_fred:ATLANTA_WAGE", "fetch_fred:ICSA"]',
        "[]",
    )
    assert details["missing_count"] == 2
    assert details["fallback_count"] == 0
    assert details["detail_parse_error"] is False
    assert details["missing_sources"] == [
        {
            "stage": "fetch_fred",
            "stage_label": "FRED 거시지표",
            "code": "ATLANTA_WAGE",
            "label": "애틀랜타 연은 임금 추적",
        },
        {
            "stage": "fetch_fred",
            "stage_label": "FRED 거시지표",
            "code": "ICSA",
            "label": "주간 신규 실업수당 청구",
        },
    ]


def test_collection_details_do_not_hide_malformed_ledger_payload():
    details = collection_run_details("run-2", "not-json", "[]")
    assert details["missing_sources"] == []
    assert details["detail_parse_error"] is True


def test_degraded_data_warns_but_does_not_claim_all_actions_blocked():
    findings = findings_from_regime({
        "data_quality": {"level": "degraded", "label": "SAHM 지연"},
        "actions_usable": True,
    })
    assert findings[0]["severity"] == "WARN"
    assert findings[0]["impact_scope"] == ["MACRO_CONTEXT"]


def test_sahm_only_degradation_does_not_offer_repeated_collection_as_repair():
    findings = findings_from_regime({
        "data_quality": {
            "level": "degraded",
            "label": "SAHM 지연",
            "stale_core": ["SAHM_RULE(51일)"],
        },
        "actions_usable": True,
    })
    assert findings[0]["repair_action_id"] == "wait_for_source_release"


def test_dirty_portfolio_routes_to_trade_review():
    findings = findings_from_portfolio({
        "status": "dirty", "usable_for_actions": False,
        "date": "2026-08-01", "reason": "거래 변경 후 미재수집(dirty)",
    })
    assert findings[0]["severity"] == "BLOCKED"
    assert findings[0]["repair_action_id"] == "open_trades"


def test_stale_policy_snapshot_has_specific_repair():
    findings = findings_from_policy(
        {"as_of_date": "2026-07-20"}, {}, today=date(2026, 8, 1)
    )
    assert findings[0]["finding_id"] == "adaptive_snapshot_stale"
    assert findings[0]["repair_action_id"] == "collect_now"


def test_future_policy_snapshot_is_integrity_blocker():
    findings = findings_from_policy(
        {"as_of_date": "2026-08-02"}, {}, today=date(2026, 8, 1)
    )
    assert findings[0]["finding_id"] == "adaptive_snapshot_future_date"
    assert findings[0]["severity"] == "INTEGRITY"
    assert "ALL_ACTIONS" in findings[0]["impact_scope"]


def test_highest_severity_is_not_diluted_by_warning_count():
    findings = [
        {"severity": "WARN"} for _ in range(20)
    ] + [{"severity": "BLOCKED"}]
    summary = summarize_findings(findings)
    assert summary["highest_severity"] == "BLOCKED"
    assert summary["counts"]["WARN"] == 20
