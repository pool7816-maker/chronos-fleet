from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ASK = (ROOT / "pages" / "09_ask.py").read_text(encoding="utf-8")
API_ADAPTER = (ROOT / "advisor" / "providers" / "api.py").read_text(
    encoding="utf-8")
RESEARCH = (ROOT / "advisor" / "research.py").read_text(encoding="utf-8")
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
    assert "selected_context=_codex_selected_context" in ASK
    assert "_build_trade_decision_context(" in ASK
    assert "_build_general_explanation_context(" in ASK
    assert "_build_retry_context(" not in ASK
    assert "_RETRY_CONTEXT_PROFILE" not in ASK


def test_native_codex_model_and_effort_are_explicit_not_user_config_defaults():
    assert "sel_model = _CODEX_SUBSCRIPTION_MODEL" in ASK
    assert "model=_CODEX_SUBSCRIPTION_MODEL" in ASK
    assert "reasoning_effort=_codex_effort" in ASK
    assert "user_prompt=_native_turn_prompt" in ASK
    assert '_native_turn_prompt += "\\n\\n" + _plan_context' not in ASK
    assert "_native_turn_prompt += \"\\n\\n\" + _plan_failure" in ASK
    assert "deep_analysis=bool(deep_context)" in ASK
    assert 'model="codex-default"' not in CODEX_ADAPTER


def test_native_codex_errors_are_structured_and_never_trigger_paid_fallback():
    assert "_native_exc.user_markdown()" in ASK
    assert '"status": _native_exc.code.value' in ASK
    assert '"error": _native_exc.as_dict(include_technical=True)' in ASK
    assert "NO_AUTOMATIC_RETRY" in ASK
    assert "_codex_circuit_state(" in ASK
    assert '"count": 1' not in ASK
    assert '"SENT_BUT_SUPPLEMENT_UNAVAILABLE"' in ASK
    assert "_provider_payload_characters(" in ASK


def test_codex_trade_plan_is_local_complete_unless_deep_explanation_is_explicit():
    assert '"PROVIDER_SKIPPED_LOCAL_COMPLETE"' in ASK
    assert '"LOCAL_PLAN_COMPLETE_PROVIDER_SKIPPED"' in ASK
    assert "and not deep_context" in ASK


def test_paid_web_search_is_separate_external_research_packet():
    assert "_call_claude_chat_result(" in ASK
    assert "_build_external_research_packet(" in ASK
    assert "_render_external_research(" in ASK
    assert "ExternalResearchPacket v1" in ASK
    assert "RESEARCH_ONLY · 실행 권위 없음" in ASK
    assert "may_override_decision_packet" in RESEARCH
    assert "may_authorize_order" in RESEARCH
    assert "decision_packet_id" in RESEARCH


def test_no_provider_runs_without_internal_decision_packet():
    assert 'elif not st.session_state.ask_decision_packet:' in ASK
    assert "외부 검색만으로 투자 답변을 만들지" in ASK


def test_ask_has_explicit_paid_api_consent_and_no_silent_fallback():
    assert "_route_provider(" in ASK
    assert "allow_paid_api=bool(allow_paid_api)" in ASK
    assert "이번 질문의 별도 API 과금에 동의" in ASK
    assert "다른 공급자로 자동 전환하지 않습니다" in ASK
    assert "유료 API로 자동 전환하지 않았습니다" in ASK


def test_ask_uses_provider_neutral_response_guard():
    assert "_finalize_provider_reply(" in ASK
    assert "외부 모델 호출 자체를 생략" in ASK


def test_ask_records_privacy_safe_audit_after_explicit_question_only():
    assert "_build_advisor_audit(" in ASK
    assert "_append_advisor_audit(_audit_record)" in ASK
    assert "question=user_q" in ASK
    assert "_evaluate_structured_response(" in ASK
    assert ASK.index("if user_q:") < ASK.index("_append_advisor_audit(_audit_record)")
