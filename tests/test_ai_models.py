# ══════════════════════════════════════════════════════════════════════
# tests/test_ai_models.py — Phase 14-⑥
# AI 모델 단일 레지스트리 계약 고정.
# api_id/표시명을 바꾸면 이 테스트가 알려준다 (의도적 변경 시 함께 갱신).
# ══════════════════════════════════════════════════════════════════════

from ai_models import (
    AI_MODELS, MODEL_LABELS, GEMINI_KEYS, GEMINI_ID_MAP,
    OPENAI_KEYS, OPENAI_ID_MAP,
    api_id, is_gemini, is_openai, available_labels,
    gemini_generation_config, parse_gemini_text, GEMINI_THINKING_HEADROOM,
    openai_payload, parse_openai_text,
)


def test_api_ids_exact():
    assert api_id("claude-opus-4-8") == "claude-opus-4-8"   # claude: key==api_id
    assert api_id("claude-fable-5") == "claude-fable-5"      # v2026.07.19 Fable 5
    # v2026.07.19 Gemini 3.6 — api_id 스모크 검증 대기 (실 ID 확정 시 함께 갱신)
    assert api_id("gemini-flash") == "gemini-3.6-flash"
    assert api_id("gemini-pro") == "gemini-3.6-pro"


def test_gemini_classification():
    assert is_gemini("gemini-flash") and is_gemini("gemini-pro")
    assert not is_gemini("claude-opus-4-8")
    assert GEMINI_KEYS == {"gemini-flash", "gemini-pro"}
    assert GEMINI_ID_MAP == {
        "gemini-flash": "gemini-3.6-flash",
        "gemini-pro":   "gemini-3.6-pro",
    }


def test_available_labels_filter():
    both = available_labels(True, True)          # openai 기본 False — 하위 호환
    assert list(both.keys()) == [
        "claude-opus-4-8", "claude-fable-5", "gemini-flash", "gemini-pro"]
    assert set(available_labels(True, False)) == {"claude-opus-4-8", "claude-fable-5"}
    assert set(available_labels(False, True)) == {"gemini-flash", "gemini-pro"}
    assert available_labels(False, False) == {}


# ── OpenAI (v2026.07.12 — ChatGPT 5.6 Luna/Sol) ─────────────────────────

def test_openai_classification():
    assert is_openai("gpt-luna") and is_openai("gpt-sol")
    assert not is_openai("claude-opus-4-8") and not is_openai("gemini-pro")
    assert OPENAI_KEYS == {"gpt-luna", "gpt-sol"}
    assert set(OPENAI_ID_MAP) == {"gpt-luna", "gpt-sol"}
    # api_id 는 미검증 상태 — 실 ID 확정 시 이 핀도 함께 갱신 (레지스트리 계약)
    assert api_id("gpt-luna") == OPENAI_ID_MAP["gpt-luna"]


def test_available_labels_openai_flag():
    all3 = available_labels(True, True, True)
    assert list(all3.keys())[-2:] == ["gpt-luna", "gpt-sol"]   # ORDER 말미
    only_oai = available_labels(False, False, True)
    assert set(only_oai) == {"gpt-luna", "gpt-sol"}


def test_openai_payload_contract():
    msgs = [{"role": "user", "content": "질문"},
            {"role": "assistant", "content": "답"},
            {"role": "user", "content": "재질문"}]
    p = openai_payload("gpt-luna", "시스템", msgs, 4000)
    assert p["model"] == OPENAI_ID_MAP["gpt-luna"]
    assert p["max_completion_tokens"] == 4000          # GPT-5.x 규격 (max_tokens ❌)
    assert p["messages"][0] == {"role": "system", "content": "시스템"}
    assert p["messages"][1:] == msgs                    # multi-turn 순서 보존


def test_parse_openai_normal_and_length():
    j = {"choices": [{"finish_reason": "stop",
                       "message": {"content": "분석."}}]}
    assert parse_openai_text(j) == "분석."
    j2 = {"choices": [{"finish_reason": "length",
                        "message": {"content": "잘림"}}]}
    assert "잘렸" in parse_openai_text(j2)


def test_parse_openai_error_and_empty():
    out = parse_openai_text({"error": {"message": "model not found"}})
    assert "model not found" in out and "api_id" in out   # 정정 경로 안내
    assert parse_openai_text({"choices": []}).startswith("⚠️")
    assert parse_openai_text(
        {"choices": [{"message": {"content": ""}}]}).startswith("⚠️")


def test_labels_cover_all_models():
    assert set(MODEL_LABELS) == set(AI_MODELS)
    for k in AI_MODELS:
        assert MODEL_LABELS[k] == AI_MODELS[k]["label"]


# ── Gemini 호출 보조 (잘림 핫픽스) ──────────────────────────────────────

def test_gemini_gen_config_adds_thinking_headroom():
    cfg = gemini_generation_config(2000)
    assert cfg["maxOutputTokens"] == 2000 + GEMINI_THINKING_HEADROOM


def test_parse_gemini_normal():
    j = {"candidates": [{"finishReason": "STOP",
          "content": {"parts": [{"text": "분석 결과입니다."}]}}]}
    assert parse_gemini_text(j) == "분석 결과입니다."


def test_parse_gemini_joins_multiple_text_parts_skips_thought():
    j = {"candidates": [{"finishReason": "STOP", "content": {"parts": [
        {"text": "생각중", "thought": True},   # thought 파트 → 제외
        {"text": "본문1"},
        {"text": "본문2"},
    ]}}]}
    assert parse_gemini_text(j) == "본문1\n본문2"


def test_parse_gemini_max_tokens_appends_notice():
    j = {"candidates": [{"finishReason": "MAX_TOKENS",
          "content": {"parts": [{"text": "잘린 답변"}]}}]}
    out = parse_gemini_text(j)
    assert out.startswith("잘린 답변")
    assert "잘렸" in out


def test_parse_gemini_no_candidates():
    assert parse_gemini_text({"candidates": []}).startswith("⚠️")


def test_parse_gemini_error():
    assert "오류" in parse_gemini_text({"error": {"message": "bad key"}})


def test_parse_gemini_empty_text():
    j = {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": []}}]}
    assert parse_gemini_text(j).startswith("⚠️")
