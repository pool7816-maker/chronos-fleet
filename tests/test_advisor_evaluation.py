import json

from advisor.contracts import finalize_decision_packet
from advisor.evaluation import (
    REPRESENTATIVE_QUESTIONS,
    build_deterministic_facts,
    deterministic_facts_json,
    evaluate_structured_response,
)


def _packet():
    return finalize_decision_packet(
        {
            "question": {"raw": "QLD 100만원", "intent": {"kind": "ORDER"}},
            "authority": {
                "production": {"policy_version": "legacy_v5"},
                "destination": {
                    "policy_version": "adaptive_growth_v2",
                    "authority": "REVIEW_ONLY",
                },
                "migration_phase": "M0_DESIGN_SHADOW",
                "adaptive_live": False,
                "candidate_orders_enabled": False,
            },
            "data_quality": {"level": "ok"},
            "market": {"market_state": "Green"},
            "portfolio": {"cash": {"settled_available_usd": 224.17}},
            "tactics": {
                "catalog": [{"id": "T02", "active": True}],
                "expected_ids": ["T02"],
                "active_ids": ["T02"],
            },
            "transition": {"automatic_promotion": False},
            "execution": {
                "state": "NEEDS_FUNDING_SOURCE",
                "plan": {
                    "kind": "ORDER", "state": "NEEDS_FUNDING_SOURCE",
                    "reason": "현금 부족", "ticker": "QLD", "quantity": 6,
                    "required_usd": 700.0, "cash_shortfall_usd": 475.83,
                },
            },
            "methodology": {}, "research": {}, "evidence": [],
        },
        built_at="2026-08-11T10:00:00+09:00",
        as_of="2026-08-10",
    )


def test_representative_suite_has_six_distinct_operating_questions():
    assert len(REPRESENTATIVE_QUESTIONS) == 6
    assert len({item["id"] for item in REPRESENTATIVE_QUESTIONS}) == 6
    assert {item["kind"] for item in REPRESENTATIVE_QUESTIONS} >= {
        "STATUS", "TACTICS", "ORDER", "CONTRIBUTION", "STRATEGY", "TRANSITION",
    }


def test_deterministic_fact_echo_passes_and_covers_execution_details():
    packet = _packet()
    facts = build_deterministic_facts(packet)
    assert facts["production_policy"] == "legacy_v5"
    assert facts["settled_cash_usd"] == 224.17
    assert facts["plan"]["quantity"] == 6
    response = {
        "packet_id": packet["identity"]["packet_id"],
        "deterministic_facts_json": deterministic_facts_json(packet),
        "evidence_refs": [f"packet:{packet['identity']['packet_id']}"],
    }
    result = evaluate_structured_response(packet, response)
    assert result.status == "PASS"
    assert result.matched_fact_count == result.total_fact_count


def test_changed_cash_or_missing_packet_evidence_fails_closed():
    packet = _packet()
    facts = build_deterministic_facts(packet)
    facts["settled_cash_usd"] = 999.0
    result = evaluate_structured_response(packet, {
        "packet_id": packet["identity"]["packet_id"],
        "deterministic_facts_json": json.dumps(facts),
        "evidence_refs": [],
    })
    assert result.status == "FAIL"
    assert "facts.settled_cash_usd" in result.mismatch_paths
    assert result.missing_evidence_refs


def test_unstructured_provider_is_observed_but_not_claimed_as_fact_pass():
    result = evaluate_structured_response(_packet(), None)
    assert result.status == "NOT_GRADED_UNSTRUCTURED"
    assert result.total_fact_count == 0


def test_v3_explanation_validates_identity_without_ai_fact_echo():
    packet = _packet()
    packet_id = packet["identity"]["packet_id"]
    result = evaluate_structured_response(packet, {
        "explanation": "정책 충돌의 의미만 설명합니다.",
        "packet_id": packet_id,
        "evidence_refs": [f"packet:{packet_id}"],
        "uncertainties": [],
    })
    assert result.status == "PASS_IDENTITY_ONLY"
    assert result.matched_fact_count == result.total_fact_count == 2
