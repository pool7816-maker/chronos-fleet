from advisor.context_profiles import (
    GENERAL_CONTEXT_PROFILE,
    MAX_RETRY_CONTEXT_CHARS,
    MAX_TRADE_CONTEXT_CHARS,
    RETRY_CONTEXT_PROFILE,
    TRADE_CONTEXT_PROFILE,
    build_retry_context,
    build_trade_decision_context,
    select_context_profile,
)


def _digest():
    return """# digest
## 1. 권한을 먼저 확인한다
production first
## 2. 절대 헌법과 투자 목적
constitution
## 3. 구조
structure
## 4. 오래된 일지
STALE CTA BUY 10%
## 5. 밴드 행동
bands
## 6. 네 판단 계층
hierarchy
## 11. 실행 안전
safety
## 12. AI 응답 의무
obligations
## 13. 제외
OLD JOURNAL
"""


def test_trade_profile_selected_only_for_trade_without_deep_mode():
    assert select_context_profile({"kind": "PAIRED_REBALANCE"}) == TRADE_CONTEXT_PROFILE
    assert select_context_profile({"kind": "ORDER"}, deep_context=True) == GENERAL_CONTEXT_PROFILE
    assert select_context_profile({"kind": "GENERAL"}) == GENERAL_CONTEXT_PROFILE


def test_compact_trade_context_excludes_stale_sections_and_is_bounded():
    text, meta = build_trade_decision_context(
        methodology_digest=_digest(),
        intent={
            "kind": "PAIRED_REBALANCE", "source_ticker": "QLD",
            "destination_ticker": "CTA",
        },
        execution_plan={
            "kind": "PAIRED_REBALANCE", "state": "REVIEW_REQUIRED",
            "policy_assessment": {"overall_transition_alignment": "DIVERGENT"},
        },
        built_at="2026-08-11T10:00:00+09:00",
        fingerprint="fp", refresh_reason="question",
    )
    assert len(text) <= MAX_TRADE_CONTEXT_CHARS
    assert "production first" in text
    assert "STALE CTA BUY 10%" not in text
    assert "OLD JOURNAL" not in text
    assert "policy_assessment" not in text
    assert "tax_preview" not in text
    assert meta["context_profile"] == TRADE_CONTEXT_PROFILE
    assert meta["journal_sources"] == []
    assert "duplicate_execution_plan" in meta["profile_exclusions"]


def test_retry_context_is_minimal_and_bound_to_same_packet():
    text, meta = build_retry_context(
        packet_id="dp_same",
        execution_plan={
            "kind": "PAIRED_REBALANCE", "state": "REVIEW_REQUIRED",
            "reason": "transition conflict",
        },
    )
    assert len(text) <= MAX_RETRY_CONTEXT_CHARS
    assert "dp_same" in text
    assert "DecisionPacket" in text
    assert "transition conflict" not in text
    assert meta["context_profile"] == RETRY_CONTEXT_PROFILE
    assert "conversation_history" in meta["profile_exclusions"]
