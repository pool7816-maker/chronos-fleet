import json

from advisor.audit import (
    append_advisor_audit,
    build_advisor_audit,
    read_advisor_audits,
    summarize_advisor_audits,
)
from advisor.response_guard import GuardedResponse


def test_audit_persists_only_allowlisted_metadata(tmp_path):
    packet = {
        "identity": {
            "packet_id": "dp_test", "packet_hash": "hash", "as_of": "2026-08-10",
            "built_at": "2026-08-11T10:00:00+09:00",
        },
        "question": {"intent": {"kind": "ORDER"}},
        "execution": {"state": "READY_PLAN", "plan": {"kind": "ORDER"}},
    }
    record = build_advisor_audit(
        request_id="req-1", question="민감한 원문 질문", packet=packet,
        context_envelope={"identity": {"envelope_id": "ce_test", "packet_id": "dp_test"}},
        provider_meta={
            "provider": "codex_subscription", "model": "gpt-5.6-sol",
            "auth_mode": "subscription_native", "status": "COMPLETED",
            "contract_version": "advisor_explanation_v3",
            "provider_attempted": True,
            "provider_payload_characters": 5000,
            "usage": {"input_tokens": 10, "secret_note": "do not store"},
            "technical_detail": "C:/private/path",
            "retry": {
                "count": 1, "initial_error_code": "TIMEOUT",
                "initial_context_characters": 12000,
                "retry_context_characters": 1800,
                "initial_payload_characters": 5000,
                "retry_payload_characters": 2400,
                "initial_reasoning_effort": "high",
                "retry_reasoning_effort": "high",
                "retry_envelope_id": "ce_secret_not_allowlisted",
            },
        },
        guarded_response=GuardedResponse("답변 원문", True, False, False, "PASSED"),
        evaluation={"status": "PASS"},
        started_at="2026-08-11T10:00:00+09:00",
        completed_at="2026-08-11T10:00:01+09:00", duration_ms=1000,
    )
    raw = json.dumps(record, ensure_ascii=False)
    assert "민감한 원문 질문" not in raw
    assert "답변 원문" not in raw
    assert "private/path" not in raw
    assert "secret_note" not in raw
    assert "ce_secret_not_allowlisted" not in raw
    assert record["usage"] == {"input_tokens": 10}
    assert record["provider"]["retry_count"] == 1
    assert record["provider"]["initial_error_code"] == "TIMEOUT"
    assert record["provider"]["initial_context_characters"] == 12000
    assert record["provider"]["retry_context_characters"] == 1800
    assert record["provider"]["provider_payload_characters"] == 5000
    assert record["provider"]["initial_payload_characters"] == 5000
    assert record["provider"]["retry_payload_characters"] == 2400

    assert record["provider"]["contract_version"] == "advisor_explanation_v3"

    path = tmp_path / "audit.jsonl"
    append_advisor_audit(record, path)
    assert read_advisor_audits(path) == [record]


def test_supplement_timeout_counts_as_provider_attempt_and_rejection():
    record = build_advisor_audit(
        request_id="req-timeout", question="QLD 조정", packet={
            "identity": {"packet_id": "dp_timeout"},
            "execution": {"state": "REVIEW_REQUIRED", "plan": {
                "kind": "PAIRED_REBALANCE",
            }},
        },
        context_envelope={"identity": {"envelope_id": "ce_timeout"}},
        provider_meta={
            "provider": "codex_subscription", "model": "gpt-5.6-sol",
            "auth_mode": "subscription_native", "status": "TIMEOUT",
            "provider_attempted": True,
            "packet_mode": "SENT_BUT_SUPPLEMENT_UNAVAILABLE",
        },
        guarded_response=GuardedResponse(
            "로컬 판정", False, False, False, "PASSED"),
        evaluation=None,
        started_at="2026-08-11T10:00:00+09:00",
        completed_at="2026-08-11T10:01:00+09:00", duration_ms=60000,
    )
    assert record["guard"]["provider_called"] is True
    assert record["guard"]["rejected"] is True
    assert record["guard"]["reason"] == "TIMEOUT"

def test_summary_requires_30_perfect_graded_calls_for_observation_readiness():
    case_ids = [
        "market_state", "overlapping_tactics", "qld_order",
        "monthly_contribution", "strategy_conflict", "promotion_conditions",
    ]
    rows = [
        {
            "question": {"representative_case_id": case_id},
            "guard": {"provider_called": True, "applied": False, "rejected": False},
            "evaluation": {"status": "PASS"},
        }
        for case_id in case_ids
        for _ in range(5)
    ]
    summary = summarize_advisor_audits(rows)
    assert summary["fact_pass_rate_pct"] == 100.0
    assert summary["promotion_ready"] is True
    rows[-1]["evaluation"]["status"] = "FAIL"
    assert summarize_advisor_audits(rows)["promotion_ready"] is False


def test_thirty_calls_without_all_six_representative_cases_are_not_ready():
    rows = [{
        "question": {"representative_case_id": "market_state"},
        "guard": {"provider_called": True, "applied": False, "rejected": False},
        "evaluation": {"status": "PASS"},
    } for _ in range(30)]
    summary = summarize_advisor_audits(rows)
    assert summary["fact_pass_rate_pct"] == 100.0
    assert summary["promotion_ready"] is False
