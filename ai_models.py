# ══════════════════════════════════════════════
# 크로노스 함대 — AI 모델 단일 레지스트리 (Phase 14-⑥)
# ──────────────────────────────────────────────
# Claude/Gemini 모델 ID·표시명을 한 곳에서 관리한다.
# 모델이 바뀌거나 API ID 가 수정되면 **이 파일만** 고치면
# 07_ai_analysis / 08_review_journal / 09_ask 세 페이지에 모두 반영된다.
#
# ⚠️ api_id 는 반드시 각 공급자 공식 문서 기준으로 확인할 것:
#   Anthropic: https://docs.anthropic.com/en/docs/about-claude/models/overview
#   Gemini:    https://ai.google.dev/gemini-api/docs/models/gemini
#
# 메모: Anthropic 호출은 모델 key 를 그대로 "model" 로 전송하므로
#       claude 모델은 key == api_id 다. Gemini 만 별도 api_id 가 필요.
# ══════════════════════════════════════════════

AI_MODELS = {
    "claude-opus-4-7": {
        "provider": "anthropic",
        "api_id":   "claude-opus-4-7",
        "label":    "🧬 Claude Opus 4.7 (최고 정밀 ★추천)",
    },
    "claude-sonnet-4-6": {
        "provider": "anthropic",
        "api_id":   "claude-sonnet-4-6",
        "label":    "🧠 Claude Sonnet 4.6 (균형 / 빠름)",
    },
    "gemini-flash": {
        "provider": "gemini",
        "api_id":   "gemini-3.5-flash",          # v2026.05.27 정식 출시 (2026-05-20)
        "label":    "✨ Gemini 3.5 Flash (빠름 / 저비용)",
    },
    "gemini-pro": {
        "provider": "gemini",
        "api_id":   "gemini-3.1-pro-preview",
        "label":    "💎 Gemini 3.1 Pro (정확)",
    },
}

# UI 셀렉트박스 표시 순서
ORDER = ["claude-opus-4-7", "claude-sonnet-4-6", "gemini-flash", "gemini-pro"]

# ── 파생 매핑 (기존 페이지 변수명 호환) ─────────────────────────────
MODEL_LABELS  = {k: AI_MODELS[k]["label"] for k in ORDER}
GEMINI_KEYS   = {k for k, v in AI_MODELS.items() if v["provider"] == "gemini"}
GEMINI_ID_MAP = {k: v["api_id"] for k, v in AI_MODELS.items()
                 if v["provider"] == "gemini"}
ANTHROPIC_KEYS = [k for k in ORDER if AI_MODELS[k]["provider"] == "anthropic"]


def api_id(model_key: str) -> str:
    """공급자에 전송할 실제 모델 ID (없으면 key 그대로)."""
    return AI_MODELS.get(model_key, {}).get("api_id", model_key)


def is_gemini(model_key: str) -> bool:
    return model_key in GEMINI_KEYS


def available_labels(has_anthropic: bool, has_gemini: bool) -> dict:
    """보유한 API 키에 맞춰 필터링한 {key: label} (ORDER 순)."""
    out = {}
    for k in ORDER:
        prov = AI_MODELS[k]["provider"]
        if (prov == "anthropic" and has_anthropic) or \
           (prov == "gemini" and has_gemini):
            out[k] = AI_MODELS[k]["label"]
    return out
