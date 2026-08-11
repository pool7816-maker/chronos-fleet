import copy

import pytest

from advisor.research import (
    EXTERNAL_RESEARCH_SCHEMA_VERSION,
    ExternalResearchPacketError,
    build_external_research_packet,
    research_history_notice,
    validate_external_research_packet,
)


def _packet(**overrides):
    values = {
        "query": "최근 시장 촉매는?",
        "provider": "openai",
        "model": "gpt-5.6-sol",
        "decision_packet_id": "dp_1234567890abcdef",
        "requested_at": "2026-08-11T10:00:00+09:00",
        "completed_at": "2026-08-11T10:00:05+09:00",
        "sources": [
            {"url": "https://example.com/a", "title": "A", "relation": "consulted"},
            {"url": "https://example.com/a", "title": "A", "relation": "cited"},
            {"url": "javascript:alert(1)", "title": "unsafe"},
            {"url": "https://second.example/b", "title": "B", "relation": "grounded"},
        ],
        "search_queries": ["market catalyst", "market catalyst"],
    }
    values.update(overrides)
    return build_external_research_packet(**values)


def test_external_research_packet_is_linked_deduped_and_non_authoritative():
    packet = _packet()
    assert packet["identity"]["schema_version"] == EXTERNAL_RESEARCH_SCHEMA_VERSION
    assert packet["identity"]["packet_id"].startswith("erp_")
    assert packet["identity"]["decision_packet_id"] == "dp_1234567890abcdef"
    assert packet["authority"] == {
        "level": "RESEARCH_ONLY",
        "may_override_decision_packet": False,
        "may_authorize_order": False,
        "may_change_strategy_state": False,
    }
    assert packet["result"]["status"] == "SOURCES_CAPTURED"
    assert packet["result"]["source_count"] == 2
    assert packet["result"]["sources"][0]["relation"] == "cited"
    assert packet["request"]["search_queries"] == ["market catalyst"]
    assert any("invalid_source_url" in value for value in packet["result"]["warnings"])
    validate_external_research_packet(
        packet, expected_decision_packet_id="dp_1234567890abcdef")


def test_external_research_packet_fails_closed_on_mutation_or_authority_gain():
    packet = _packet()
    mutated = copy.deepcopy(packet)
    mutated["result"]["sources"][0]["title"] = "changed"
    with pytest.raises(ExternalResearchPacketError, match="hash mismatch"):
        validate_external_research_packet(mutated)

    promoted = copy.deepcopy(packet)
    promoted["authority"]["may_authorize_order"] = True
    with pytest.raises(ExternalResearchPacketError, match="cannot grant"):
        validate_external_research_packet(promoted)


def test_no_sources_is_visible_unverified_state_not_success():
    packet = _packet(sources=[])
    assert packet["result"]["status"] == "UNVERIFIED_NO_SOURCES"
    assert packet["result"]["source_count"] == 0
    assert "web_search_requested_but_no_verifiable_sources" in packet["result"]["warnings"]
    assert "RESEARCH_ONLY" in research_history_notice(packet)


def test_provider_failure_is_distinct_from_no_sources():
    packet = _packet(sources=[], provider_failed=True)
    assert packet["result"]["status"] == "PROVIDER_FAILED"
