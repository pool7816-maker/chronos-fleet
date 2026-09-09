"""Offline tests of the explicit live probe, without a provider/network call."""
import json
from types import SimpleNamespace

import check_codex_subscription as check
from advisor.contracts import AuthMode, finalize_decision_packet
from advisor.providers.codex_subscription import CodexSubscriptionProvider


def test_smoke_matches_current_schema_and_reports_identity_only_honestly(monkeypatch):
    from tests.test_codex_subscription_provider import _packet
    sections = _packet()
    sections["authority"] = {
        "production": {"policy_version": "adaptive_growth_v2"},
        "destination": {"policy_version": "adaptive_growth_v2"},
        "migration_phase": "M1_POLICY_TRANSITION_LIVE",
    }
    packet = finalize_decision_packet(sections, built_at="2026-09-09T08:00:00+09:00",
                                     as_of="2026-09-08")
    calls = []
    monkeypatch.setattr(check, "LivePacketLoader", lambda: lambda question: packet)

    def invoke(request):
        calls.append(request)
        assert request.response_schema == json.loads(
            CodexSubscriptionProvider()._schema_path.read_text("utf-8"))
        assert request.context_envelope["selected_context"]["journal_sources"] == []
        return SimpleNamespace(
            provider="codex_subscription", auth_mode=AuthMode.SUBSCRIPTION_NATIVE,
            model="gpt-5.6-sol", usage={}, structured={
                "explanation": "생산 판단과 실제 주문 승인은 구분됩니다.",
                "packet_id": packet["identity"]["packet_id"],
                "evidence_refs": [f"packet:{packet['identity']['packet_id']}"],
                "uncertainties": [],
            })

    result = check._live(SimpleNamespace(invoke=invoke))
    assert len(calls) == 1
    assert result["ok"]
    assert result["evaluation"]["status"] == "PASS_IDENTITY_ONLY"
    assert result["quality_review"] == "MANUAL_REVIEW_REQUIRED"
    assert "answer_for_manual_review" not in result
    assert not result["paid_api_fallback"] and not result["automatic_retry"]
