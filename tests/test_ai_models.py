# ══════════════════════════════════════════════════════════════════════
# tests/test_ai_models.py — Phase 14-⑥
# AI 모델 단일 레지스트리 계약 고정.
# api_id/표시명을 바꾸면 이 테스트가 알려준다 (의도적 변경 시 함께 갱신).
# ══════════════════════════════════════════════════════════════════════

from ai_models import (
    AI_MODELS, MODEL_LABELS, GEMINI_KEYS, GEMINI_ID_MAP,
    api_id, is_gemini, available_labels,
    gemini_generation_config, parse_gemini_text, GEMINI_THINKING_HEADROOM,
)


def test_api_ids_exact():
    assert api_id("claude-opus-4-8") == "claude-opus-4-8"   # claude: key==api_id
    assert api_id("claude-sonnet-4-6") == "claude-sonnet-4-6"
    assert api_id("gemini-flash") == "gemini-3.5-flash"
    assert api_id("gemini-pro") == "gemini-3.1-pro-preview"


def test_gemini_classification():
    assert is_gemini("gemini-flash") and is_gemini("gemini-pro")
    assert not is_gemini("claude-opus-4-8")
    assert GEMINI_KEYS == {"gemini-flash", "gemini-pro"}
    assert GEMINI_ID_MAP == {
        "gemini-flash": "gemini-3.5-flash",
        "gemini-pro":   "gemini-3.1-pro-preview",
    }


def test_available_labels_filter():
    both = available_labels(True, True)
    assert list(both.keys()) == [
        "claude-opus-4-8", "claude-sonnet-4-6", "gemini-flash", "gemini-pro"]
    assert set(available_labels(True, False)) == {"claude-opus-4-8", "claude-sonnet-4-6"}
    assert set(available_labels(False, True)) == {"gemini-flash", "gemini-pro"}
    assert available_labels(False, False) == {}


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
