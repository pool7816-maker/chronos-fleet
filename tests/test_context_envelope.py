import copy

import pytest

from advisor.context_envelope import (
    CONTEXT_ENVELOPE_SCHEMA_VERSION,
    ContextEnvelopeError,
    build_context_envelope,
    validate_context_envelope,
)
from advisor.model_policy import select_codex_reasoning_effort


def _identity():
    return {"packet_id": "dp_1234567890abcdef"}


def test_context_envelope_resends_full_selected_context_and_recent_conversation():
    long_context = "방법론\n" + ("정본 문맥 " * 1000)
    messages = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": f"대화 {index}"}
        for index in range(9)
    ]
    envelope = build_context_envelope(
        selected_context=long_context,
        context_meta={
            "sections": [{"섹션": "방법론", "분량(자)": str(len(long_context))}],
            "journal_sources": [{"파일": "주간.md"}],
            "trade_records": [{"티커": "QLD"}],
            "budget_dropped": [{"파일": "오래된 일지.md"}],
            "built_at": "2026-08-11T09:00:00+09:00",
            "fingerprint": "fp-1",
            "refresh_reason": "ttl",
        },
        visible_messages=messages,
        current_question="후속 질문",
        packet_identity=_identity(),
        built_at="2026-08-11T09:01:00+09:00",
    )

    assert envelope["identity"]["schema_version"] == CONTEXT_ENVELOPE_SCHEMA_VERSION
    assert envelope["selected_context"]["text"] == long_context
    assert envelope["selected_context"]["characters"] == len(long_context)
    assert len(envelope["conversation"]["messages"]) == 4
    assert envelope["conversation"]["messages"][0]["content"] == "대화 5"
    assert envelope["truncation"]["applied"] is True
    validate_context_envelope(envelope, expected_packet_id=_identity()["packet_id"])


def test_context_envelope_detects_mutation_and_packet_mismatch():
    envelope = build_context_envelope(
        selected_context="완전 문맥",
        context_meta={},
        visible_messages=[],
        current_question="질문",
        packet_identity=_identity(),
        built_at="2026-08-11T09:01:00+09:00",
    )
    mutated = copy.deepcopy(envelope)
    mutated["selected_context"]["text"] = "변조"
    with pytest.raises(ContextEnvelopeError, match="hash mismatch"):
        validate_context_envelope(mutated)
    with pytest.raises(ContextEnvelopeError, match="packet mismatch"):
        validate_context_envelope(envelope, expected_packet_id="dp_other")


def test_context_envelope_labels_prior_external_research_as_research_only():
    research = {
        "identity": {
            "schema_version": "chronos.external_research.v1",
            "packet_id": "erp_test",
            "decision_packet_id": _identity()["packet_id"],
        },
        "authority": {"level": "RESEARCH_ONLY"},
        "result": {"status": "SOURCES_CAPTURED", "source_count": 1},
    }
    envelope = build_context_envelope(
        selected_context="완전 문맥",
        context_meta={},
        visible_messages=[{
            "role": "assistant",
            "content": "외부 뉴스가 포함된 이전 답변",
            "external_research": research,
        }],
        current_question="후속 질문",
        packet_identity=_identity(),
        built_at="2026-08-11T09:01:00+09:00",
    )
    previous = envelope["conversation"]["messages"][0]
    assert previous["external_research"]["authority"]["level"] == "RESEARCH_ONLY"
    assert previous["external_research"]["identity"]["packet_id"] == "erp_test"


@pytest.mark.parametrize(
    ("question", "intent", "expected"),
    [
        ("현재 시장을 요약해줘", {}, "high"),
        ("QLD 100만원 매수해도 될까", {}, "high"),
        ("이번 전환 전략을 검증해줘", {}, "high"),
        ("아무 종목", {"confidence": "high", "kind": "ORDER"}, "high"),
        ("두 자산 조정", {"confidence": "high", "kind": "PAIRED_REBALANCE"}, "high"),
    ],
)
def test_codex_reasoning_effort_policy(question, intent, expected):
    assert select_codex_reasoning_effort(question, intent) == expected


def test_max_reasoning_requires_explicit_deep_analysis():
    assert select_codex_reasoning_effort(
        "이번 전환 전략을 검증해줘", {}, deep_analysis=True) == "max"
