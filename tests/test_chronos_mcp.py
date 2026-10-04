import asyncio

import pytest

from chronos_mcp.server import build_server
from chronos_mcp.service import (
    ChronosToolService,
    DecisionSessionRequired,
    ExplicitScopeRequired,
    FrozenDecisionInputs,
    LivePacketLoader,
    M1CalculatorRequired,
    PlanLineageMismatch,
    ToolOutputTooLarge,
)
from analyzers.execution_lineage import finalize_execution_plan


TOOL_NAMES = [
    "chronos_get_advisor_context",
    "chronos_get_current_status",
    "chronos_get_strategy_authority",
    "chronos_get_decision_packet",
    "chronos_get_tactics",
    "chronos_plan_order",
    "chronos_plan_contribution",
    "chronos_plan_paired_rebalance",
    "chronos_plan_m1_transition",
    "chronos_plan_deep_buy_scenario",
    "chronos_explain_evidence",
    "chronos_query_records",
    "chronos_read_record",
    "chronos_get_investor_profile",
]
SCOPE = "크로노스: 현재 투자 시스템 상태를 확인해줘"


def _packet(*, execution_state="NOT_REQUESTED", extra=None):
    catalog = [
        {
            "id": f"tactic-{index}",
            "label": f"전술 {index}",
            "category": "테스트",
            "trigger": "조건",
            "release": "해제",
            "impact": "영향",
            "active": index == 1,
            "evidence": {"value": index},
        }
        for index in range(1, 18)
    ]
    packet = {
        "identity": {
            "schema_version": "chronos.decision_packet.v1",
            "packet_id": "dp_test",
            "packet_hash": "abc",
            "built_at": "2026-08-10T12:00:00+09:00",
            "as_of": "2026-08-10",
        },
        "question": {"raw": "test", "intent": {}},
        "authority": {
            "production": {"policy_version": "legacy_v5"},
            "destination": {
                "policy_version": "adaptive_growth_v2",
                "authority": "REVIEW_ONLY",
            },
            "migration_phase": "M0_DESIGN_SHADOW",
            "adaptive_live": False,
        },
        "data_quality": {"level": "ok", "actions_usable": True},
        "market": {"market_state": "Green", "economic_quadrant": "Q1"},
        "portfolio": {
            "as_of": "2026-08-10",
            "revision": "rev-1",
            "total_value_usd": 10_000.0,
            "cash": {
                "settled_available_usd": 224.17,
                "accounting_usd": 224.17,
            },
            "holdings": [{"ticker": "QLD", "weight_pct": 25.0}],
            "bands": {"QLD": {"target_pct": 25.0, "max_pct": 35.0}},
        },
        "tactics": {
            "catalog": catalog,
            "expected_ids": [item["id"] for item in catalog],
            "active_ids": ["tactic-1"],
            "active_count": 1,
        },
        "transition": {"migration_state": {"phase": "M0_DESIGN_SHADOW"}},
        "execution": {
            "state": execution_state,
            "plan": finalize_execution_plan(
                {"kind": "TEST_PLAN", "state": execution_state, "orders": []},
                {"as_of_matrix": {"portfolio_snapshot_date": "2026-08-10"}},
            ),
            "production_gate": {"state": execution_state},
            "provider_may_override": False,
        },
        "methodology": {
            "documents": [{"ref": "docs/THRESHOLDS.md", "sha256": "def"}],
            "priority_order": ["DATA_AUTHORITY", "HARD_FLOOR_CAP"],
        },
        "research": {"authority": "RESEARCH_ONLY", "included": False},
        "evidence": [{"ref": "analyzers.regime.run_regime(save=False)"}],
    }
    if extra:
        packet.update(extra)
    return packet


class FakeLoader:
    def __init__(self, *, execution_state="NOT_REQUESTED", extra=None):
        self.calls = []
        self.execution_state = execution_state
        self.extra = extra

    def __call__(self, question, execution_request=None):
        self.calls.append((question, dict(execution_request or {})))
        return _packet(execution_state=self.execution_state, extra=self.extra)


def _session(service: ChronosToolService) -> str:
    return service._start_session(SCOPE).session_id


def test_service_preserves_two_strategy_horizons_cash_and_blocked_state():
    loader = FakeLoader(execution_state="BLOCKED_DATA")
    service = ChronosToolService(loader)
    session = _session(service)

    status = service.get_current_status(SCOPE, session)
    order = service.plan_order(
        "크로노스: QLD 100만원 매수안을 계산해줘",
        session, "QLD", 1_000_000, funding_source="EXISTING_CASH")

    assert status["authority"]["production"]["policy_version"] == "legacy_v5"
    assert status["authority"]["destination"]["policy_version"] == "adaptive_growth_v2"
    assert status["portfolio"]["cash"]["settled_available_usd"] == 224.17
    assert order["execution"]["state"] == "BLOCKED_DATA"
    assert order["execution"]["provider_may_override"] is False
    assert order["quantity_authority"] is None
    assert "plan_reference" not in order["execution"]
    assert order["execution"]["plan_diagnostic"]["state"] == "BLOCKED_DATA"
    assert loader.calls[-1][1]["funding_source"] == "EXISTING_CASH"


@pytest.mark.parametrize(
    "state",
    ["BLOCKED_COMPARISON_INCONSISTENT", "NEEDS_AMMO_SNAPSHOT"],
)
def test_mcp_never_publishes_quantity_authority_for_blocking_states(state):
    service = ChronosToolService(FakeLoader(execution_state=state))
    session = _session(service)

    result = service.plan_order(
        "크로노스: QLD 100만원 매수안을 계산해줘",
        session,
        "QLD",
        1_000_000,
    )

    assert result["execution"]["state"] == state
    assert result["quantity_authority"] is None
    assert result["verification_summary"]["hash_verified"] is False
    assert "plan_reference" not in result["execution"]
    assert result["execution"]["plan_diagnostic"]["state"] == state


def test_mcp_top_level_block_overrides_ready_plan_and_hides_canonical_reference():
    ready_plan = finalize_execution_plan(
        {
            "kind": "ORDER",
            "state": "READY",
            "orders": [{"ticker": "QQQM", "quantity": 8}],
        },
        {"as_of_matrix": {"portfolio_snapshot_date": "2026-08-10"}},
    )
    loader = FakeLoader(extra={
        "execution": {
            "state": "BLOCKED_POLICY_ACCOUNTING",
            "plan": ready_plan,
            "production_gate": {
                "state": "BLOCKED_POLICY_ACCOUNTING",
                "actions_usable": False,
                "reason": "정책 회계 연결 실패",
            },
            "provider_may_override": False,
        },
    })
    service = ChronosToolService(loader)
    session = _session(service)

    result = service.plan_order(
        "크로노스: QQQM 8주 매수안을 계산해줘",
        session,
        "QQQM",
        1_000_000,
    )

    assert result["execution"]["state"] == "BLOCKED_POLICY_ACCOUNTING"
    assert result["quantity_authority"] is None
    assert "plan_reference" not in result["execution"]
    assert result["execution"]["plan_diagnostic"] == {
        "kind": "ORDER",
        "state": "BLOCKED_POLICY_ACCOUNTING",
        "reason": "정책 회계 연결 실패",
    }


def test_transition_calculators_share_loader_and_remain_read_only():
    loader = FakeLoader(execution_state="REVIEW_ONLY")
    service = ChronosToolService(loader)
    session = _session(service)
    paired = service.plan_paired_rebalance(
        "크로노스: QLD를 줄여 CTA와 QQQM 비교", session, "QLD", 25,
        "QQQM", comparison_destination_ticker="CTA")
    m1 = service.plan_m1_transition(
        "크로노스: M1 신규자금 포함 RSSY와 CTA 비교", session,
        1_000_000, True, ["RSSY", "CTA"])
    deep = service.plan_deep_buy_scenario(
        "크로노스: MDD -20 딥바이", session, -20, 1_000_000,
        True, True, False)
    assert paired["execution"]["provider_may_override"] is False
    assert paired["verification_summary"]["hash_verified"] is True
    assert paired["verification_summary"]["plan_kind"] == "TEST_PLAN"
    assert "plan.kind=TEST_PLAN" in paired["verification_summary"]["display_text"]
    assert paired["verification_summary"]["display_text"].startswith(
        "검증: hash_verified=true")
    assert loader.calls[1][1]["comparison_destination_ticker"] == "CTA"
    assert m1["execution"]["provider_may_override"] is False
    assert "plan" not in m1["execution"]
    assert m1["execution"]["plan_reference"]["canonical_location"] == (
        "quantity_authority.canonical_execution_plan")
    assert m1["quantity_authority"]["canonical_execution_plan"]["kind"] == "TEST_PLAN"
    assert loader.calls[2][1]["bridge_source_tickers"] == ["RSSY", "CTA"]
    assert deep["execution"]["provider_may_override"] is False
    assert deep["operating_context"]["market_state"] == "Green"
    assert deep["operating_context"]["economic_quadrant"] == "Q1"
    assert deep["operating_context"]["active_tactics"] == ["tactic-1"]
    assert loader.calls[-1][1]["scout_executed"] is True
    assert loader.calls[-1][1]["sma20_confirmed"] is True
    assert [call[1].get("kind") for call in loader.calls] == [
        None, "PAIRED_REBALANCE", "M1_TRANSITION", "DEEP_BUY_SCENARIO"]


def test_advisor_context_uses_one_packet_and_preserves_identity(monkeypatch):
    loader = FakeLoader()
    captured = {}

    def fake_bundle(**kwargs):
        captured.update(kwargs)
        return {
            "schema_version": "chronos.native_context_bundle.v1",
            "decision_packet": kwargs["decision_packet"],
            "context_envelope": {
                "identity": {"packet_id": "dp_test"},
            },
        }

    monkeypatch.setattr(
        "chronos_mcp.service.build_native_advisor_context_bundle", fake_bundle)
    result = ChronosToolService(loader).get_advisor_context(SCOPE)

    assert len(loader.calls) == 1
    assert result["packet_identity"]["packet_id"] == "dp_test"
    assert result["decision_session"]["decision_session_id"].startswith("ds_")
    assert captured["decision_packet"]["identity"]["packet_id"] == "dp_test"
    assert result["advisor_context"]["context_envelope"]["identity"]["packet_id"] == "dp_test"


def test_advisor_context_selects_compact_transport_before_output_overflow(monkeypatch):
    calls = []

    def fake_bundle(**kwargs):
        calls.append(kwargs["transport_profile"])
        return {
            "schema_version": "chronos.native_context_bundle.v1",
            "context_delivery": {"state": "TRANSPORT_COMPACT"},
            "decision_packet": kwargs["decision_packet"],
            "context_envelope": {
                "identity": {"packet_id": "dp_test"},
                "selected_context": {"text": "compact"},
            },
        }

    monkeypatch.setattr(
        "chronos_mcp.service.build_native_advisor_context_bundle", fake_bundle)
    service = ChronosToolService(
        FakeLoader(extra={"large_packet_section": "x" * 60_000}),
        max_output_chars=150_000,
    )
    result = service.get_advisor_context(SCOPE)

    assert calls == ["compact"]
    assert result["advisor_context"]["context_delivery"]["state"] == (
        "TRANSPORT_COMPACT")
    assert result["decision_session"]["decision_session_id"].startswith("ds_")


def test_advisor_context_returns_session_bootstrap_instead_of_losing_plan(monkeypatch):
    def oversized_bundle(**kwargs):
        return {
            "schema_version": "chronos.native_context_bundle.v1",
            "decision_packet": kwargs["decision_packet"],
            "oversized_explanation": "x" * 40_000,
            "context_envelope": {"identity": {"packet_id": "dp_test"}},
        }

    monkeypatch.setattr(
        "chronos_mcp.service.build_native_advisor_context_bundle", oversized_bundle)
    service = ChronosToolService(FakeLoader(), max_output_chars=20_000)
    result = service.get_advisor_context(SCOPE)
    session = result["decision_session"]["decision_session_id"]

    assert result["advisor_context"]["context_delivery"]["state"] == (
        "SESSION_BOOTSTRAP")
    identity = result["advisor_context"]["advisor_identity"]
    assert identity["model_selection_authority"] == "CLIENT_MANAGED"
    assert identity["project_default_model"] is None
    assert identity["project_default_reasoning_effort"] is None
    assert identity["effective_client_selection_available_to_mcp"] is False
    assert result["advisor_context"]["context_delivery"][
        "calculation_authority_preserved"] is True
    assert result["advisor_context"]["journal_delivery"][
        "user_instruction_required"] is False
    planned = service.plan_m1_transition(
        "크로노스: M1 전환을 계산해줘", session, 1_000_000, False,
        ["RSSY", "CTA"],
    )
    assert planned["quantity_authority"]["hash_verified"] is True


def test_tactics_are_complete_and_evidence_is_opt_in():
    service = ChronosToolService(FakeLoader())
    session = _session(service)

    all_rows = service.get_tactics(SCOPE, session)
    active = service.get_tactics(
        SCOPE, session, active_only=True, include_evidence=True)

    assert all_rows["expected_count"] == all_rows["returned_count"] == 17
    assert all("evidence" not in item for item in all_rows["catalog"])
    assert active["returned_count"] == 1
    assert active["catalog"][0]["evidence"] == {"value": 1}


def test_evidence_ref_is_allowlisted_and_output_is_bounded():
    service = ChronosToolService(FakeLoader())
    session = _session(service)
    result = service.explain_evidence(SCOPE, session, "cash")
    assert result["ref"] == "cash"
    assert result["evidence"]["settled_available_usd"] == 224.17

    tiny = ChronosToolService(
        FakeLoader(extra={"oversized": "x" * 2_000}),
        max_output_chars=100,
    )
    with pytest.raises(ToolOutputTooLarge):
        tiny.get_decision_packet(SCOPE, _session(tiny))


def test_order_input_limits_reject_invalid_costs_and_amounts():
    service = ChronosToolService(FakeLoader())
    session = _session(service)
    with pytest.raises(ValueError, match="amount_krw"):
        service.plan_order(SCOPE, session, "QLD", 0)
    with pytest.raises(ValueError, match="commission_bps"):
        service.plan_order(SCOPE, session, "QLD", 100_000, commission_bps=1_001)
    with pytest.raises(ValueError, match="ticker"):
        service.plan_order(SCOPE, session, "../secret", 100_000)


def test_secondary_tool_requires_first_context_session():
    service = ChronosToolService(FakeLoader())
    with pytest.raises(DecisionSessionRequired):
        service.plan_order(SCOPE, "", "QLD", 100_000)


def test_planner_reuses_frozen_decision_session_inputs():
    class SessionLoader(FakeLoader):
        def start_session(self, question):
            self.calls.append((question, {"kind": "SESSION_START"}))
            return _packet(), FrozenDecisionInputs(
                regime={"snapshot": "fixed"}, planning={"snapshot": "fixed"})

        def from_session(self, frozen, question, execution_request=None):
            self.calls.append((question, {
                **dict(execution_request or {}),
                "snapshot": frozen.planning["snapshot"],
            }))
            return _packet(execution_state="REVIEW_ONLY")

    loader = SessionLoader()
    service = ChronosToolService(loader)
    session = _session(service)
    result = service.plan_order(SCOPE, session, "QLD", 100_000)
    assert loader.calls[-1][1]["snapshot"] == "fixed"
    assert result["decision_session"]["frozen_inputs"] is True
    assert result["quantity_authority"]["hash_verified"] is True


def test_related_followup_can_continue_same_frozen_native_session(monkeypatch):
    class SessionLoader(FakeLoader):
        def start_session(self, question):
            self.calls.append((question, {"kind": "SESSION_START"}))
            return _packet(), FrozenDecisionInputs(
                regime={"snapshot": "fixed"}, planning={"snapshot": "fixed"})

        def from_session(self, frozen, question, execution_request=None):
            self.calls.append((question, {
                **dict(execution_request or {}),
                "snapshot": frozen.planning["snapshot"],
            }))
            return _packet()

    monkeypatch.setattr(
        "chronos_mcp.service.build_native_advisor_context_bundle",
        lambda **kwargs: {
            "schema_version": "chronos.native_context_bundle.v1",
            "decision_packet": kwargs["decision_packet"],
            "context_envelope": {"identity": {"packet_id": "dp_test"}},
        },
    )
    loader = SessionLoader()
    service = ChronosToolService(loader)
    first = service.get_advisor_context(SCOPE)
    session_id = first["decision_session"]["decision_session_id"]
    second = service.get_advisor_context(
        "크로노스: 그럼 부족액만 다시 알려줘",
        decision_session_id=session_id,
    )
    assert second["decision_session"]["decision_session_id"] == session_id
    assert second["continued_frozen_session"] is True
    assert loader.calls[-1][1]["snapshot"] == "fixed"


def test_m1_question_cannot_use_generic_paired_calculator():
    service = ChronosToolService(FakeLoader())
    session = _session(service)
    with pytest.raises(M1CalculatorRequired):
        service.plan_paired_rebalance(
            "크로노스: M1 전환에서 CTA와 QQQM을 계산해줘",
            session, "CTA", 5, "QQQM")


def test_server_returns_dedicated_m1_calculator_recovery_code():
    service = ChronosToolService(FakeLoader())
    server = build_server(service)
    session = _session(service)
    result = asyncio.run(server.call_tool(
        "chronos_plan_paired_rebalance",
        {
            "request_text": "크로노스: M1 전환에서 CTA와 QQQM을 계산해줘",
            "decision_session_id": session,
            "source_ticker": "CTA",
            "source_target_weight_pct": 5,
            "destination_ticker": "QQQM",
        },
    ))
    assert result.structured_content["ok"] is False
    assert result.structured_content["error"]["code"] == "M1_CALCULATOR_REQUIRED"


def test_tampered_plan_is_rejected_before_numbers_are_exposed():
    class TamperedLoader(FakeLoader):
        def start_session(self, question):
            return _packet(), FrozenDecisionInputs(regime={}, planning={})

        def from_session(self, frozen, question, execution_request=None):
            packet = _packet(execution_state="REVIEW_ONLY")
            packet["execution"]["plan"]["orders"] = [{"quantity": 999}]
            return packet

    service = ChronosToolService(TamperedLoader())
    session = _session(service)
    with pytest.raises(PlanLineageMismatch):
        service.plan_order(SCOPE, session, "QLD", 100_000)


def test_explicit_scope_gate_blocks_before_any_data_read(monkeypatch):
    monkeypatch.delenv("CHRONOS_SCOPE_MODE", raising=False)
    loader = FakeLoader()
    service = ChronosToolService(loader)

    with pytest.raises(ExplicitScopeRequired, match="크로노스"):
        service.get_advisor_context("현재 상태를 알려줘")
    with pytest.raises(ExplicitScopeRequired, match="크로노스"):
        service.get_advisor_context("QLD 100만원 매수 어때?")

    assert loader.calls == []


def test_dedicated_project_allows_prefixless_but_respects_opt_out(monkeypatch):
    monkeypatch.setenv("CHRONOS_SCOPE_MODE", "dedicated_project")
    service = ChronosToolService(FakeLoader())
    assert service._start_session("QLD 100만원 매수 어때?").session_id.startswith("ds_")
    with pytest.raises(ExplicitScopeRequired, match="일반 질문"):
        service.get_advisor_context("일반 질문: 파이썬 dataclass가 뭐야?")


def test_live_loader_carries_explicit_order_intent_into_packet(monkeypatch,temp_db):
    captured = {}
    monkeypatch.setattr(
        "analyzers.regime.run_regime", lambda **_kwargs: {"date": "2026-08-10"})
    monkeypatch.setattr(
        "analyzers.execution_planner.build_planning_context",
        lambda _regime: {"prices": {"QLD": 100.0}},
    )
    monkeypatch.setattr(
        "analyzers.execution_planner.plan_order",
        lambda _planning, **kwargs: {"state": "READY_PLAN", **kwargs},
    )

    def fake_packet(_question, **kwargs):
        captured.update(kwargs)
        return _packet(execution_state=kwargs["execution_plan"]["state"])

    monkeypatch.setattr(
        "advisor.context_builder.build_live_decision_packet", fake_packet)
    LivePacketLoader()(
        "QLD 명시 가상 주문",
        {
            "kind": "ORDER",
            "ticker": "QLD",
            "amount_krw": 1_000_000,
            "action": "BUY",
            "funding_source": "EXISTING_CASH",
        },
    )

    assert captured["intent"]["confidence"] == "high"
    assert captured["intent"]["ticker"] == "QLD"
    assert captured["execution_plan"]["funding_source"] == "EXISTING_CASH"


def test_live_loader_builds_comparison_from_one_frozen_planning_context(monkeypatch,temp_db):
    captured = {}
    monkeypatch.setattr(
        "analyzers.regime.run_regime", lambda **_kwargs: {"date": "2026-08-10"})
    monkeypatch.setattr(
        "analyzers.execution_planner.build_planning_context",
        lambda _regime: {"prices": {"QLD": 100.0, "CTA": 25.0, "QQQM": 200.0}},
    )

    def fake_compare(_planning, **kwargs):
        captured.update(kwargs)
        return {"kind": "PAIRED_REBALANCE_COMPARISON", "state": "REVIEW_REQUIRED"}

    monkeypatch.setattr(
        "analyzers.execution_planner.compare_paired_rebalance", fake_compare)
    monkeypatch.setattr(
        "analyzers.execution_planner.attach_paired_comparison_tax_preview",
        lambda plan, _planning: plan,
    )
    monkeypatch.setattr(
        "advisor.context_builder.build_live_decision_packet",
        lambda _question, **kwargs: _packet(
            execution_state=kwargs["execution_plan"]["state"]),
    )
    LivePacketLoader()(
        "QLD 축소 CTA와 QQQM 비교",
        {
            "kind": "PAIRED_REBALANCE",
            "source_ticker": "QLD",
            "target_weight_pct": 25,
            "destination_ticker": "CTA",
            "comparison_destination_ticker": "QQQM",
        },
    )
    assert captured["destination_tickers"] == ["CTA", "QQQM"]


def test_server_exposes_only_allowlisted_read_only_tools():
    async def inspect_tools():
        server = build_server(ChronosToolService(FakeLoader()))
        tools = await server.list_tools()
        return server, tools

    server, tools = asyncio.run(inspect_tools())
    assert [tool.name for tool in tools] == TOOL_NAMES
    assert "chronos_get_advisor_context를 먼저" in server.instructions
    assert "PRODUCTION_TRANSITION" in server.instructions
    assert "자동 주문이 잠겼다는 뜻" in server.instructions
    assert "adaptive_live가 참이 되기 전까지 REVIEW_ONLY" not in server.instructions
    assert "RESEARCH_ONLY" in server.instructions
    assert "verification_summary.display_text" in server.instructions
    assert all(tool.annotations.read_only_hint is True for tool in tools)
    assert all(tool.annotations.destructive_hint is False for tool in tools)
    assert all(tool.annotations.open_world_hint is False for tool in tools)

    context_schema = tools[0].input_schema
    assert context_schema["required"] == ["request_text"]
    assert "decision_session_id" in context_schema["properties"]
    assert "decision_session_id" not in context_schema["required"]
    order_schema = tools[5].input_schema
    assert "request_text" in order_schema["required"]
    assert order_schema["properties"]["action"]["enum"] == ["BUY", "SELL"]
    assert "NEXT_CONTRIBUTION_WAIT" not in (
        order_schema["properties"]["funding_source"]["enum"]
    )
    assert "sql" not in order_schema["properties"]
    assert "path" not in order_schema["properties"]
    paired_schema = tools[7].input_schema
    assert "comparison_destination_ticker" in paired_schema["properties"]
    assert "comparison_destination_ticker" not in paired_schema["required"]
    evidence_schema = next(tool for tool in tools if tool.name == "chronos_explain_evidence").input_schema
    assert set(evidence_schema["properties"]["ref"]["enum"]) == {
        "methodology", "thresholds", "data_quality", "strategy_authority",
        "tactics", "cash", "transition",
    }

    context = asyncio.run(server.call_tool(
        "chronos_get_advisor_context", {"request_text": SCOPE}))
    session = context.structured_content["decision_session"]["decision_session_id"]
    result = asyncio.run(server.call_tool(
        "chronos_get_current_status", {
            "request_text": SCOPE, "decision_session_id": session}))
    assert result.is_error is False
    assert result.structured_content["ok"] is True


def test_server_turns_failures_into_fail_closed_recovery_result():
    def broken_loader(_question, _request=None):
        raise RuntimeError("database unavailable")

    server = build_server(ChronosToolService(broken_loader))
    result = asyncio.run(server.call_tool(
        "chronos_get_advisor_context", {"request_text": SCOPE}))

    assert result.is_error is False
    assert result.structured_content["ok"] is False
    assert result.structured_content["error"]["code"] == "CHRONOS_UNAVAILABLE"
    assert "추측하면 안 됩니다" in result.structured_content["error"]["recovery"]


def test_server_reports_output_limit_as_transport_problem_not_db_failure():
    service = ChronosToolService(
        FakeLoader(extra={"oversized": "x" * 2_000}),
        max_output_chars=100,
    )
    server = build_server(service)
    session = _session(service)
    result = asyncio.run(server.call_tool(
        "chronos_get_decision_packet",
        {"question": SCOPE, "decision_session_id": session},
    ))

    assert result.structured_content["error"]["code"] == "CHRONOS_OUTPUT_LIMIT"
    assert "DB 장애가 아니라" in result.structured_content["error"]["recovery"]


def test_server_keeps_legacy_diagnostics_off_mcp_stdout(capsys):
    def noisy_broken_loader(_question, _request=None):
        print("legacy database diagnostic")
        raise RuntimeError("database unavailable")

    server = build_server(ChronosToolService(noisy_broken_loader))
    result = asyncio.run(server.call_tool(
        "chronos_get_advisor_context", {"request_text": SCOPE}))
    captured = capsys.readouterr()

    assert result.structured_content["error"]["code"] == "CHRONOS_UNAVAILABLE"
    assert captured.out == ""
    assert "legacy database diagnostic" in captured.err


def test_server_rejects_ambiguous_non_chronos_request_without_db_read(monkeypatch):
    monkeypatch.delenv("CHRONOS_SCOPE_MODE", raising=False)
    loader = FakeLoader()
    server = build_server(ChronosToolService(loader))
    result = asyncio.run(server.call_tool(
        "chronos_get_advisor_context",
        {"request_text": "내 컴퓨터 현재 상태를 알려줘"},
    ))

    assert result.is_error is False
    assert result.structured_content["ok"] is False
    assert result.structured_content["error"]["code"] == "CHRONOS_SCOPE_REQUIRED"
    assert loader.calls == []
