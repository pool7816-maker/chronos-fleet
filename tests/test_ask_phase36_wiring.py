from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ASK = (ROOT / "pages" / "09_ask.py").read_text(encoding="utf-8")
PROMPT_POLICY = (ROOT / "advisor" / "prompt_policy.py").read_text(encoding="utf-8")


def test_ask_injects_complete_execution_metadata():
    for field in (
        "required_usd",
        "cash_available_usd",
        "cash_shortfall_usd",
        "paired_trade_usd",
        "new_cash_to_target_usd",
        "funding_options",
    ):
        assert field in ASK


def test_ask_persists_real_api_history_and_refresh_context():
    assert "ask_api_messages" in ASK
    assert "_context_refresh_required" in ASK
    assert "[시스템 컨텍스트 갱신" in ASK
    assert "_call_claude_chat(" in ASK
    assert "st.session_state.ask_api_messages, model=sel_model" in ASK


def test_blocked_trade_skips_provider_call_and_prompt_is_absolute():
    assert "_resolve_effective_execution_state(" in ASK
    assert "if _quantity_blocked:" in ASK
    assert "execution=_decision_execution" in ASK
    assert "_sanitize_provider_history(" in ASK
    assert "api_user_msg += \"\\n\\n\" + _plan_context" not in ASK
    assert "외부 모델 호출 자체를 생략" in ASK
    assert "BLOCKED_DATA/BLOCKED_NEW_BUY/BLOCKED_SNAPSHOT/" in PROMPT_POLICY
    assert "반드시 보류" in PROMPT_POLICY


def test_ask_exposes_broker_cost_inputs_to_planner():
    assert "ask_planner_costs_confirmed" in ASK
    assert "ask_planner_commission_bps" in ASK
    assert "ask_planner_fx_spread_bps" in ASK
    assert "cost_overrides=_planner_cost_overrides" in ASK
