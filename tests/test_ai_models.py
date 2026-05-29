# ══════════════════════════════════════════════════════════════════════
# tests/test_ai_models.py — Phase 14-⑥
# AI 모델 단일 레지스트리 계약 고정.
# api_id/표시명을 바꾸면 이 테스트가 알려준다 (의도적 변경 시 함께 갱신).
# ══════════════════════════════════════════════════════════════════════

from ai_models import (
    AI_MODELS, MODEL_LABELS, GEMINI_KEYS, GEMINI_ID_MAP,
    api_id, is_gemini, available_labels,
)


def test_api_ids_exact():
    assert api_id("claude-opus-4-7") == "claude-opus-4-7"   # claude: key==api_id
    assert api_id("claude-sonnet-4-6") == "claude-sonnet-4-6"
    assert api_id("gemini-flash") == "gemini-3.5-flash"
    assert api_id("gemini-pro") == "gemini-3.1-pro-preview"


def test_gemini_classification():
    assert is_gemini("gemini-flash") and is_gemini("gemini-pro")
    assert not is_gemini("claude-opus-4-7")
    assert GEMINI_KEYS == {"gemini-flash", "gemini-pro"}
    assert GEMINI_ID_MAP == {
        "gemini-flash": "gemini-3.5-flash",
        "gemini-pro":   "gemini-3.1-pro-preview",
    }


def test_available_labels_filter():
    both = available_labels(True, True)
    assert list(both.keys()) == [
        "claude-opus-4-7", "claude-sonnet-4-6", "gemini-flash", "gemini-pro"]
    assert set(available_labels(True, False)) == {"claude-opus-4-7", "claude-sonnet-4-6"}
    assert set(available_labels(False, True)) == {"gemini-flash", "gemini-pro"}
    assert available_labels(False, False) == {}


def test_labels_cover_all_models():
    assert set(MODEL_LABELS) == set(AI_MODELS)
    for k in AI_MODELS:
        assert MODEL_LABELS[k] == AI_MODELS[k]["label"]
