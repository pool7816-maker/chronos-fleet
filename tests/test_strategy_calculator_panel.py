"""UI/loader/engine integration with synthetic snapshots only."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from advisor.ask_inputs import CALCULATOR_CHOICES, SCENARIO_FIELDS, question_hash
from advisor.local_calculator import calculate_strategy_review


def _app():
    from ui.strategy_calculator_panel import render_strategy_calculator_panel
    render_strategy_calculator_panel()


def _values(kind, **overrides):
    return {"question_hash": question_hash(CALCULATOR_CHOICES[kind]), "amount_krw": 0,
            "cash_choice": "EXCLUDE", "qqq_mdd_pct": None,
            **{field: "UNCONFIRMED" for field in SCENARIO_FIELDS}, **overrides}


@pytest.fixture
def ui_calls(monkeypatch):
    calls = []
    def calculate(kind, values):
        calls.append((kind, values))
        return {"text": "TEST_REVIEW_RESULT", "confirmation": "실제 거래·주문 승인 아님",
                "blocked": False, "identity": {"built_at": "TEST", "packet_id": "dp_test"},
                "plan_id": "ep_test", "plan_hash": "hash_test"}
    monkeypatch.setattr("advisor.local_calculator.calculate_strategy_review", calculate)
    for name in ("get_anthropic_key", "get_gemini_key", "get_openai_key"):
        monkeypatch.setattr("database." + name, lambda: pytest.fail("no API key access"))
    return calls


def test_no_calculation_on_load_change_or_rerun(ui_calls):
    app = AppTest.from_function(_app).run()
    assert not app.exception and not ui_calls
    assert app.radio[1].value == "EXCLUDE"
    app.number_input[0].set_value(1000000).run()
    assert not ui_calls
    app.radio[1].set_value("INCLUDE").run()
    app.button(key="strategy_calculator_run").click().run()
    assert not app.exception and len(ui_calls) == 1
    assert ui_calls[0][1]["amount_krw"] == 1000000
    assert ui_calls[0][1]["cash_choice"] == "INCLUDE"
    assert any(m.value == "TEST_REVIEW_RESULT" for m in app.markdown)
    app.number_input[0].set_value(0).run()
    assert len(ui_calls) == 1
    assert not any(m.value == "TEST_REVIEW_RESULT" for m in app.markdown)
    app.run()
    assert len(ui_calls) == 1


def test_deep_buy_requires_explicit_scenario_choices(ui_calls):
    app = AppTest.from_function(_app).run()
    app.radio[0].set_value("DEEP_BUY_SCENARIO").run()
    assert app.number_input[1].value is None
    assert all(w.value == "UNCONFIRMED" for w in app.selectbox)
    assert not ui_calls
    app.number_input[1].set_value(-0.5).run()
    app.selectbox[0].set_value("ASSUMED").run()
    app.button(key="strategy_calculator_run").click().run()
    assert not app.exception and len(ui_calls) == 1
    assert ui_calls[0][1]["qqq_mdd_pct"] == -0.5
    assert ui_calls[0][1]["scout_executed"] == "ASSUMED"
    assert ui_calls[0][1]["sma20_confirmed"] == "UNCONFIRMED"


def test_failure_has_no_stale_success_or_private_error(monkeypatch):
    def fail(*_args):
        raise RuntimeError("private DB path")
    monkeypatch.setattr("advisor.local_calculator.calculate_strategy_review", fail)
    app = AppTest.from_function(_app).run()
    app.button(key="strategy_calculator_run").click().run()
    assert not app.exception
    assert "대체하지 않습니다" in app.error[0].value
    assert "private" not in app.error[0].value and not app.markdown


@pytest.mark.parametrize("kind,override", [
    ("UNKNOWN", {}), ("M1_TRANSITION", {"amount_krw": -1}),
    ("M1_TRANSITION", {"cash_choice": "INVALID"}),
    ("DEEP_BUY_SCENARIO", {"qqq_mdd_pct": -101}),
    ("M1_TRANSITION", {"question_hash": "other input"}),
])
def test_invalid_inputs_rejected_before_source_read(monkeypatch, kind, override):
    monkeypatch.setattr("chronos_mcp.service.LivePacketLoader.__call__",
                        lambda *_args: pytest.fail("source read before validation"))
    values = _values("M1_TRANSITION" if kind == "UNKNOWN" else kind, **override)
    with pytest.raises(ValueError):
        calculate_strategy_review(kind, values)


@pytest.fixture
def snapshots(monkeypatch,temp_db):
    from tests.test_execution_lineage import _context
    from tests.test_decision_packet import _operations, _regime
    ctx, ops, calls = _context(), _operations(), []
    from annex_generation_reference import unavailable
    ctx["annex_generation"]=unavailable(ctx["built_at"],"FIXED_SYNTHETIC_REFERENCE")
    monkeypatch.setattr("annex_generation_reference.capture_reference",lambda *_a,**_k:ctx["annex_generation"])
    monkeypatch.setattr("annex_binding.capture_reference",lambda *_a,**_k:ctx.get("annex_shadow"))
    costs = {"costs_configured": True, "commission_bps": 7.0,
             "minimum_commission_usd": 0.0, "fx_spread_bps": 7.5}
    def regime(**kwargs):
        assert kwargs == {"save": False, "allow_network_fallback": False}
        calls.append("read")
        return _regime()
    monkeypatch.setattr("analyzers.regime.run_regime", regime)
    monkeypatch.setattr("analyzers.execution_planner.build_planning_context", lambda _: ctx)
    monkeypatch.setattr("analyzers.operations_console.build_operations_snapshot", lambda **_: ops)
    monkeypatch.setattr("analyzers.period_analytics.get_quadrant_snapshot", lambda **_: {"test": True})
    monkeypatch.setattr("analyzers.user_constraints.load_effective_user_constraints",
                        lambda: {"execution_costs": costs})
    return ctx, ops, calls, costs


@pytest.mark.parametrize("kind", list(CALCULATOR_CHOICES))
def test_actual_local_engine_matches_existing_packet_and_guard(snapshots, kind):
    from advisor.context_builder import assemble_decision_packet
    from advisor.ask_inputs import confirm_calculator_inputs
    from advisor.response_guard import finalize_provider_reply
    from analyzers.execution_planner import plan_m1_transition, plan_deep_buy_scenario
    from tests.test_decision_packet import _regime
    ctx, ops, calls, costs = snapshots
    values = _values(kind, amount_krw=1000000, cash_choice="INCLUDE", qqq_mdd_pct=-20)
    result = calculate_strategy_review(kind, values)
    intent = confirm_calculator_inputs({"kind": kind}, CALCULATOR_CHOICES[kind], values)
    if kind == "M1_TRANSITION":
        plan = plan_m1_transition(ctx, new_capital_krw=1000000,
                                  include_settled_cash=True, cost_overrides=costs)
    else:
        plan = plan_deep_buy_scenario(ctx, qqq_mdd_pct=-20,
                                     available_capital_krw=1000000, cost_overrides=costs)
    packet = assemble_decision_packet(CALCULATOR_CHOICES[kind], regime=_regime(),
        operations_snapshot=ops, planning_context=ctx, intent=intent, execution_plan=plan)
    expected = finalize_provider_reply("", ctx, packet["execution"]["plan"],
        provider_called=False, execution=packet["execution"])
    assert calls == ["read"] and result["text"] == expected.text
    assert result["blocked"] == expected.rejected
    assert result["plan_hash"] == (packet["execution"]["quantity_authority"] or {}).get("plan_hash")
    assert "1,000,000원" in result["confirmation"]


@pytest.mark.parametrize("block", ["data", "ammo", "production"])
def test_missing_evidence_does_not_escape_quantity_guard(snapshots, block):
    ctx, ops, _, _ = snapshots
    if block == "data":
        ctx["actions_usable"] = False
    elif block == "ammo":
        ctx["deep_buy_ammo"] = None
    else:
        ops["execution"] = {"state": "BLOCKED_DATA", "actions_usable": False}
    result = calculate_strategy_review("DEEP_BUY_SCENARIO",
        _values("DEEP_BUY_SCENARIO", qqq_mdd_pct=-20))
    assert result["blocked"]
    assert result["plan_id"] is None and result["plan_hash"] is None


@pytest.mark.parametrize("pct", [-0.5, -1.0, -1.01, -20.0, -100.0, 0.0])
def test_small_percentage_is_not_a_fraction(snapshots, pct):
    from analyzers.execution_planner import plan_deep_buy_scenario
    ctx, _, _, costs = snapshots
    plan = plan_deep_buy_scenario(ctx, qqq_mdd_pct=pct, cost_overrides=costs)
    assert plan["scenario_assumptions"]["qqq_mdd_pct"] == pct


def test_calculator_wiring_and_shared_taxonomy():
    root = Path(__file__).resolve().parents[1]
    source = (root / "pages/01_strategy_tactics.py").read_text("utf-8")
    assert source.index("render_strategy_calculator_panel()") < source.index("console = _load_console()")
    assert "render_calculator_fields(" in (root / "ui/ask_inputs.py").read_text("utf-8")
    assert len(set(CALCULATOR_CHOICES.values())) == len(CALCULATOR_CHOICES)
