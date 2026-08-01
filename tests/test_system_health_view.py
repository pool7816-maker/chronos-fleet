from datetime import date

from analyzers.system_health import (
    findings_from_policy,
    findings_from_portfolio,
    findings_from_regime,
    summarize_findings,
)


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


def test_highest_severity_is_not_diluted_by_warning_count():
    findings = [
        {"severity": "WARN"} for _ in range(20)
    ] + [{"severity": "BLOCKED"}]
    summary = summarize_findings(findings)
    assert summary["highest_severity"] == "BLOCKED"
    assert summary["counts"]["WARN"] == 20
