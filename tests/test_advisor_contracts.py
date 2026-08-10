import copy

import pytest

from advisor.contracts import (
    DECISION_PACKET_SCHEMA_VERSION,
    DecisionPacketError,
    finalize_decision_packet,
    normalize_json_value,
    validate_decision_packet,
)


def _sections():
    return {
        "question": {"raw": "현재 상태?", "intent": {}},
        "authority": {
            "production": {"policy_version": "legacy_v5"},
            "destination": {"policy_version": "adaptive_growth_v1"},
        },
        "data_quality": {"level": "ok"},
        "market": {},
        "portfolio": {},
        "tactics": {"catalog": [], "active_ids": []},
        "transition": {},
        "execution": {"state": "NOT_REQUESTED"},
        "methodology": {},
        "research": {},
        "evidence": [],
    }


def test_decision_packet_hash_is_stable_and_self_validating():
    first = finalize_decision_packet(
        _sections(), built_at="2026-08-10T12:00:00+09:00", as_of="2026-08-09")
    second = finalize_decision_packet(
        _sections(), built_at="2026-08-10T12:00:00+09:00", as_of="2026-08-09")
    assert first == second
    assert first["identity"]["schema_version"] == DECISION_PACKET_SCHEMA_VERSION
    assert first["identity"]["packet_id"].startswith("dp_")
    validate_decision_packet(first)


def test_decision_packet_detects_mutation_and_duplicate_tactics():
    packet = finalize_decision_packet(
        _sections(), built_at="2026-08-10T12:00:00+09:00", as_of="2026-08-09")
    mutated = copy.deepcopy(packet)
    mutated["execution"]["state"] = "READY_PLAN"
    with pytest.raises(DecisionPacketError, match="hash mismatch"):
        validate_decision_packet(mutated)

    sections = _sections()
    sections["tactics"]["catalog"] = [{"id": "tax"}, {"id": "tax"}]
    with pytest.raises(DecisionPacketError, match="duplicate"):
        finalize_decision_packet(
            sections, built_at="2026-08-10T12:00:00+09:00", as_of="2026-08-09")


def test_json_normalization_removes_non_finite_values():
    assert normalize_json_value({"bad": float("nan"), "good": 1.5}) == {
        "bad": None,
        "good": 1.5,
    }
