from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ASK = (ROOT / "pages" / "09_ask.py").read_text(encoding="utf-8")
API_ADAPTER = (ROOT / "advisor" / "providers" / "api.py").read_text(
    encoding="utf-8")
CODEX_ADAPTER = (ROOT / "advisor" / "providers" / "codex_subscription.py").read_text(
    encoding="utf-8")


def test_ask_uses_provider_adapter_and_has_no_direct_network_call():
    assert "from advisor.providers.api import" in ASK
    assert "from advisor.providers.codex_subscription import" in ASK
    assert "call_api_chat as _call_api_chat" in ASK
    assert "requests.post(" not in ASK
    assert "requests.post(" in API_ADAPTER
    assert "codex exec" not in ASK
    assert '"exec",' in CODEX_ADAPTER


def test_ask_sends_packet_to_native_codex_but_keeps_legacy_api_explicit():
    assert "_build_live_decision_packet(" in ASK
    assert '"decision_packet_mode": "BUILT_NOT_SENT"' in ASK
    assert '"SENT_CODEX_SUBSCRIPTION"' in ASK
    assert '"SENT_PAID_API"' in ASK
    assert "_canonical_json(st.session_state.ask_decision_packet)" in ASK
    assert "_AdvisorRequest(" in ASK
    assert "st.session_state.ask_decision_packet" in ASK
    assert "_build_context_envelope(" in ASK
    assert "context_envelope=st.session_state.ask_context_envelope" in ASK
    assert "selected_context=st.session_state.ask_ctx_cached" in ASK


def test_native_codex_model_and_effort_are_explicit_not_user_config_defaults():
    assert "sel_model = _CODEX_SUBSCRIPTION_MODEL" in ASK
    assert "model=_CODEX_SUBSCRIPTION_MODEL" in ASK
    assert "reasoning_effort=_codex_effort" in ASK
    assert "user_prompt=_native_turn_prompt" in ASK
    assert "_native_turn_prompt += \"\\n\\n\" + _plan_failure" in ASK
    assert "_select_codex_reasoning_effort(user_q, _intent)" in ASK
    assert 'model="codex-default"' not in CODEX_ADAPTER


def test_native_codex_errors_are_structured_and_never_trigger_paid_fallback():
    assert "_native_exc.user_markdown()" in ASK
    assert '"status": _native_exc.code.value' in ASK
    assert '"error": _native_exc.as_dict(include_technical=True)' in ASK


def test_ask_has_explicit_paid_api_consent_and_no_silent_fallback():
    assert "_route_provider(" in ASK
    assert "allow_paid_api=bool(allow_paid_api)" in ASK
    assert "이번 질문의 별도 API 과금에 동의" in ASK
    assert "다른 공급자로 자동 전환하지 않습니다" in ASK
    assert "유료 API로 자동 전환하지 않았습니다" in ASK


def test_ask_uses_provider_neutral_response_guard():
    assert "_finalize_provider_reply(" in ASK
    assert "외부 모델 호출 자체를 생략" in ASK
