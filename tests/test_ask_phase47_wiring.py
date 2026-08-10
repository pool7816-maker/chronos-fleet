from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ASK = (ROOT / "pages" / "09_ask.py").read_text(encoding="utf-8")
API_ADAPTER = (ROOT / "advisor" / "providers" / "api.py").read_text(
    encoding="utf-8")


def test_ask_uses_provider_adapter_and_has_no_direct_network_call():
    assert "from advisor.providers.api import" in ASK
    assert "call_api_chat as _call_api_chat" in ASK
    assert "requests.post(" not in ASK
    assert "requests.post(" in API_ADAPTER


def test_ask_builds_shadow_packet_without_sending_it():
    assert "_build_live_decision_packet(" in ASK
    assert '"decision_packet_mode": "SHADOW_NOT_SENT"' in ASK
    assert "현재 API 프롬프트에는 아직 보내지 않음" in ASK
    assert "st.session_state.ask_decision_packet" in ASK


def test_ask_uses_provider_neutral_response_guard():
    assert "_finalize_provider_reply(" in ASK
    assert "외부 모델 호출 자체를 생략" in ASK
