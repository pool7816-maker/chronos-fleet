from advisor.contracts import canonical_json, finalize_decision_packet
from advisor.context_envelope import build_context_envelope
from advisor.provider_projection import (
    build_provider_decision_brief,
    build_provider_payload,
    provider_payload_characters,
)


def _packet():
    return finalize_decision_packet({
        "question": {"raw": "민감한 원문", "intent": {
            "kind": "PAIRED_REBALANCE", "confidence": "high",
        }},
        "authority": {
            "production": {"policy_version": "legacy_v5"},
            "destination": {
                "policy_version": "adaptive_growth_v2",
                "authority": "REVIEW_ONLY",
                "bands": {"CTA": {"hard_cap_pct": 14.000000000000002}},
            },
            "migration_phase": "M0_DESIGN_SHADOW",
        },
        "data_quality": {"level": "ok"},
        "market": {
            "market_state": "Green", "vix": 14.9,
            "bond_defense_regime": {
                "authority": "RESEARCH_SHADOW", "orders_enabled": False,
                "state": "DURATION_STRESS",
            },
        },
        "portfolio": {
            "as_of": "2026-08-09", "total_value_usd": 62673.47,
            "cash": {"settled_available_usd": 224.17},
            "holdings": [{"ticker": "QLD", "weight_pct": 27.9543}],
        },
        "tactics": {
            "active_ids": ["T1"],
            "catalog": [{"id": f"T{index}", "body": "x" * 300}
                        for index in range(20)],
        },
        "transition": {"large_shadow_payload": "y" * 8000},
        "execution": {
            "state": "REVIEW_REQUIRED_TRANSITION_CONFLICT",
            "plan": {
                "kind": "PAIRED_REBALANCE",
                "source_ticker": "QLD", "destination_ticker": "CTA",
                "source_weight_after_pct": 24.8656,
                "destination_weight_after_pct": 10.7739,
                "policy_assessment": {
                    "overall_transition_alignment": "DIVERGENT",
                    "production": {"destination_max_pct": 14.000000000000002},
                },
            },
        },
        "methodology": {}, "research": {}, "evidence": [],
    }, built_at="2026-08-11T10:00:00+09:00", as_of="2026-08-09")


def test_provider_brief_keeps_relevant_authority_and_drops_bulk_sections():
    packet = _packet()
    brief = build_provider_decision_brief(packet)
    serialized = canonical_json(brief)

    assert brief["identity"]["packet_id"] == packet["identity"]["packet_id"]
    assert brief["authority"]["destination"]["bands"]["CTA"][
        "hard_cap_pct"] == 14.0
    assert "plan" not in brief["execution"]
    assert '"catalog"' not in serialized
    assert '"transition"' not in serialized
    assert "민감한 원문" not in serialized
    assert brief["market"]["bond_defense_regime"] == {
        "authority": "RESEARCH_SHADOW", "orders_enabled": False,
        "state": "DURATION_STRESS",
    }


def test_provider_payload_is_bound_to_envelope_and_smaller_than_full_packet():
    packet = _packet()
    envelope = build_context_envelope(
        selected_context="핵심 방법론",
        context_meta={}, visible_messages=[], current_question="질문",
        packet_identity=packet["identity"],
        built_at="2026-08-11T10:00:01+09:00",
    )
    payload = build_provider_payload(
        packet=packet, context_envelope=envelope, current_question="질문")
    size = provider_payload_characters(
        packet=packet, context_envelope=envelope, current_question="질문")

    assert payload["context_envelope"]["identity"]["packet_id"] == (
        packet["identity"]["packet_id"])
    assert "deterministic_facts" not in payload
    assert "plan" not in payload["decision_brief"]["execution"]
    assert size == len(canonical_json(payload))
    assert size < len(canonical_json({
        "decision_packet": packet,
        "context_envelope": envelope,
        "current_question": "질문",
    }))


def test_provider_brief_preserves_price_source_date_and_session_age():
    packet = _packet()
    freshness = {"QQQ_PRICE": {
        "observation_date": "2026-09-04", "age_sessions": 1,
        "latest_completed_session_date": "2026-09-08",
        "calendar": "XNYS_COMPLETED_SESSIONS",
    }}
    packet["data_quality"]["detail"] = {"price_freshness": freshness}
    assert build_provider_decision_brief(packet)["data_quality"]["price_freshness"] == freshness
