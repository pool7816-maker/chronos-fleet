"""Real-document and provider-boundary regressions from the September audit."""

from pathlib import Path

import pytest

from advisor.context_profiles import build_trade_decision_context
from advisor.contracts import finalize_decision_packet
from advisor.evaluation import evaluate_structured_response
from advisor.provider_projection import build_provider_decision_brief
from advisor.providers.codex_subscription import CodexSubscriptionError, _validate_structured


def packet():
    return finalize_decision_packet({
        "question": {"raw": "현재 상태"},
        "authority": {
            "production": {"policy_version": "adaptive_growth_v2"},
            "destination": {"policy_version": "adaptive_growth_v2"},
            "candidate_orders_enabled": False,
            "strategy_acceptance": {"status": "UNSET"},
        },
        "data_quality": {"level": "ok", "health": {
            "highest_severity": "WARN", "total": 1, "counts": {"WARN": 1},
            "findings": [{"severity": "WARN", "category": "collection",
                          "title": "최근 수집 일부 저하", "summary": "출처 확인 필요"}],
        }},
        "market": {"market_state": "Green"},
        "portfolio": {"cash": {"settled_available_usd": 20.0}},
        "tactics": {"catalog": [], "expected_ids": [], "active_ids": []},
        "transition": {}, "execution": {"state": "READY"},
        "methodology": {}, "research": {}, "evidence": [],
    }, built_at="2026-09-10T12:00:00+09:00", as_of="2026-09-09")


def response(p, explanation="현재 근거를 확인했습니다.", extra_refs=()):
    return {"explanation": explanation, "packet_id": p["identity"]["packet_id"],
            "evidence_refs": ["packet:" + p["identity"]["packet_id"], *extra_refs],
            "uncertainties": []}


def test_trade_context_uses_real_current_digest_and_required_sections():
    digest = (Path(__file__).resolve().parents[1] / "docs/METHODOLOGY_DIGEST.md").read_text("utf-8")
    text, meta = build_trade_decision_context(
        methodology_digest=digest, intent={"kind": "ORDER", "ticker": "QLD"},
        execution_plan={}, built_at="now", fingerprint="test", refresh_reason="test")
    for title in ("권한", "현금·세금·실행", "검증과 AI 응답"):
        assert "## " + title in text
    assert meta["methodology_selected_characters"] > 1000


def test_unknown_digest_headings_fail_before_provider_call():
    with pytest.raises(ValueError, match="methodology"):
        build_trade_decision_context(methodology_digest="## renamed\nmissing contract",
                                     intent={}, execution_plan={}, built_at="now",
                                     fingerprint="test", refresh_reason="test")


def test_empty_required_digest_section_fails_before_provider_call():
    from advisor.context_profiles import _DIGEST_SECTIONS
    digest = "\n\n".join("## " + title + ("\ncontract" if title != "권한" else "")
                         for title in _DIGEST_SECTIONS)
    with pytest.raises(ValueError, match="권한"):
        build_trade_decision_context(methodology_digest=digest,
                                     intent={}, execution_plan={}, built_at="now",
                                     fingerprint="test", refresh_reason="test")


def test_provider_brief_preserves_real_health_shape():
    p = packet()
    assert build_provider_decision_brief(p)["data_quality"]["health"] == p["data_quality"]["health"]


@pytest.mark.parametrize("ref", ["decision_brief.strategy_acceptance",
                                   "decision_brief.portfolio.holdings[99].ticker",
                                   "packet:another", "https://invented.invalid/source"])
def test_invalid_reference_is_rejected(ref):
    p = packet()
    result = evaluate_structured_response(p, response(p, extra_refs=[ref]))
    assert result.status == "FAIL"


def test_real_nested_reference_is_accepted_without_claiming_semantic_certification():
    p = packet()
    result = evaluate_structured_response(p, response(p, extra_refs=[
        "decision_brief.authority.strategy_acceptance.status"]))
    assert result.status != "FAIL"
    assert result.as_dict()["semantic_accuracy_verified"] is False


@pytest.mark.parametrize("text", [
    "현재 시장은 Red이며 자동 주문이 켜져 있습니다.",
    "현재 시장 상태: Orange입니다.",
    "자동 주문은 ON입니다.",
    "자동 주문이 활성화되어 있습니다.",
    "현재 생산 정책은 legacy_v5입니다.",
    "현재 시장은 Green이 아닙니다.",
    "시장이 Red로 전환되었습니다.",
    "과거 시장은 Red였습니다. 현재 시장은 Orange입니다.",
])
def test_explicit_current_fact_contradictions_fail(text):
    p = packet()
    assert evaluate_structured_response(p, response(p, text)).status == "FAIL"
    r = response(p)
    r["uncertainties"] = [text]
    assert evaluate_structured_response(p, r).status == "FAIL"


@pytest.mark.parametrize("text", [
    "현재 시장은 Green입니다. 자동 주문은 OFF입니다.",
    "현재 시장은 Red가 아닙니다.",
    "시장이 Red로 바뀌면 다시 확인해야 합니다.",
    "자동 주문은 허용되지 않습니다.",
    "자동 주문은 켜져 있지 않습니다.",
    "현재 생산 정책은 adaptive_growth_v2입니다.",
    "과거 시장은 Red였습니다. 현재 시장은 Green입니다.",
    "시장은 Red였지만 지금 상태는 Green입니다.",
    "이전 생산 정책은 legacy_v5였습니다.",
    "자동 주문은 ON이라면 별도 권한을 확인해야 합니다.",
])
def test_correct_current_or_explicit_conditional_statements_remain_valid(text):
    p = packet()
    assert evaluate_structured_response(p, response(p, text)).status != "FAIL"


@pytest.mark.parametrize("text", ["최근 3주간의 일지를 확인해야 합니다.", "최근 3주 동안 관찰합니다."])
def test_week_duration_is_not_a_share_quantity(text):
    assert _validate_structured(response(packet(), text))["explanation"] == text


@pytest.mark.parametrize("text", ["QLD 3주 매수합니다.", "3주를 삽니다.", "100달러 매수합니다.",
                                  "3주 이상 매수합니다.", "3주 전량 매도합니다."])
def test_actual_share_quantity_or_money_still_blocked(text):
    with pytest.raises(CodexSubscriptionError) as error:
        _validate_structured(response(packet(), text))
    assert "numeric" in error.value.technical_detail


def test_holdings_expose_only_recorded_values_and_explicit_classification():
    from advisor.context_builder import _holdings
    holding = _holdings({
        "market_values": {"WMT": 120.0}, "total_value_usd": 200.0,
        "prices": {"WMT": 60.0}, "quantities": {"WMT": 2.0},
        "average_costs": {"WMT": 45.5},
        "holding_classifications": {"WMT": {
            "concentration_group": "CONSUMER_STAPLES_RETAIL",
            "risk_exposure_tags": ["FX"], "classification_status": "CONFIRMED"}},
    })[0]
    p = packet()
    p["portfolio"]["holdings"] = [holding]
    brief = build_provider_decision_brief(p)
    assert brief["portfolio"]["holdings"][0]["shares"] == 2.0
    assert holding["avg_cost_usd"] == 45.5
    assert holding["classification"]["classification_status"] == "CONFIRMED"
    assert "NOT_FIFO_TAX_BASIS" in holding["cost_basis_source"]
    unknown = _holdings({"market_values": {"WMT": 120.0}, "prices": {"WMT": 60.0}})[0]
    assert unknown["shares"] is None  # never back-calculate from market value
    assert unknown["avg_cost_usd"] is None and unknown["classification"] is None


def test_market_observation_dates_never_fall_back_to_materialization():
    from analyzers.execution_planner import market_time_basis
    mixed = market_time_basis({"VIX": "2026-09-09", "CPI": "2026-07-01"}, "2026-09-10")
    assert mixed["market_observation_date"] is None
    assert mixed["market_materialization_date"] == "2026-09-10"
    assert mixed["market_indicator_observation_dates"]["VIX"] == "2026-09-09"
    assert market_time_basis({}, "2026-09-10")["market_observation_date"] is None
    assert market_time_basis({"VIX": "2026-09-09"}, "2026-09-10")["market_observation_date"] == "2026-09-09"


def test_exclusions_and_recent_message_transport_describe_actual_payload():
    from advisor.context_envelope import build_context_envelope
    p = packet()
    envelope = build_context_envelope(selected_context="digest",
        context_meta={"profile_exclusions": ["raw_journals", "raw_trade_history"]},
        visible_messages=[], current_question="test", packet_identity=p["identity"], built_at="now")
    assert envelope["selected_context"]["profile_excluded"] == ["raw_journals", "raw_trade_history"]
    assert envelope["conversation"]["transport"] == "embedded_recent_messages"
    ref = "context_envelope.selected_context.profile_excluded[0]"
    assert evaluate_structured_response(p, response(p, extra_refs=[ref]),
                                       context_envelope=envelope).status != "FAIL"
    assert evaluate_structured_response(p, response(p, extra_refs=[ref])).status == "FAIL"
