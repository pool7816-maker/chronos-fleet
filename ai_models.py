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
#   OpenAI:    https://platform.openai.com/docs/models
#
# 메모: Anthropic 호출은 모델 key 를 그대로 "model" 로 전송하므로
#       claude 모델은 key == api_id 다. Gemini/OpenAI 는 별도 api_id.
# ══════════════════════════════════════════════

AI_MODELS = {
    "claude-opus-4-8": {
        "provider": "anthropic",
        "api_id":   "claude-opus-4-8",        # v2026.05.30 — Opus 4.8 업데이트 (실 API 200 확인)
        "label":    "🧬 Claude Opus 4.8 (최고 정밀 ★추천)",
    },
    "claude-fable-5": {
        "provider": "anthropic",
        "api_id":   "claude-fable-5",         # v2026.07.19 — Fable 5 (Claude 5 계열, 사령관 요청)
        "label":    "🎭 Claude Fable 5 (Claude 5 계열)",
    },
    "gemini-flash": {
        "provider": "gemini",
        "api_id":   "gemini-3.6-flash",          # v2026.07.19 — 현재 Flash 만 제공(사령관 확인, Pro 미출시)
        "label":    "✨ Gemini 3.6 Flash (빠름 / 저비용)",
    },
    # v2026.07.19: Gemini 3.6 Pro 는 아직 미출시(사령관 확인) → 미등록.
    # 출시되면 위 flash 블록을 복제해 api_id 'gemini-3.6-pro' 한 줄로 등록.
    # v2026.07.12 — ChatGPT 5.6 Luna/Sol (사령관 요청).
    # api_id 실 API 확인 완료 (2026-07-12 list_openai_models.py 스모크 —
    # /v1/models 존재 ✅✅). 같은 계열로 gpt-5.6-terra 도 계정에 존재 (미등록).
    # 향후 ID 변경 시 아래 두 줄만 고치면 3개 페이지 전부 반영된다.
    "gpt-luna": {
        "provider": "openai",
        "api_id":   "gpt-5.6-luna",
        "label":    "🌙 ChatGPT 5.6 Luna (OpenAI)",
    },
    "gpt-sol": {
        "provider": "openai",
        "api_id":   "gpt-5.6-sol",
        "label":    "☀️ ChatGPT 5.6 Sol (OpenAI)",
    },
}

# UI 셀렉트박스 표시 순서
ORDER = ["claude-opus-4-8", "claude-fable-5", "gemini-flash",
         "gpt-luna", "gpt-sol"]


# ══════════════════════════════════════════════
# 추론 강도 (Reasoning effort) — v2026.07.19 (사령관 요청)
# ──────────────────────────────────────────────
# 공급자별 매핑 (단일 진실원천 — 3페이지 공용):
#   OpenAI(gpt-*):   chat.completions 의 reasoning_effort 직접
#                    (minimal/low/medium/high — GPT-5.x 추론 계열).
#   Claude(claude-*): 확장 사고(extended thinking). '표준' 이하는 미사용(현행
#                    동작 유지 — 무회귀), '높음' 에서만 thinking budget 활성.
#   Gemini(flash):   동적 thinking 자동 — 효과 미적용(선택 무해, 표시만).
# ⚠️ 실제 파라미터 수용 여부는 모델별로 다를 수 있다 — 오류는 응답에 그대로
#    노출(parse_*_text)된다. '표준' 기본값은 현행과 동일해 회귀가 없다.
REASONING_LEVELS = ["최소", "낮음", "표준", "높음"]     # 낮음 → 높음
DEFAULT_REASONING = "표준"

_OPENAI_EFFORT = {"최소": "minimal", "낮음": "low",
                  "표준": "medium", "높음": "high"}
# Claude 확장 사고 budget_tokens — 표준 이하 0(미사용), 높음만 활성
_CLAUDE_THINK_BUDGET = {"최소": 0, "낮음": 0, "표준": 0, "높음": 10000}


def openai_reasoning_effort(level: str) -> str:
    """UI 추론 강도 → OpenAI reasoning_effort 값 (미지정 시 medium)."""
    return _OPENAI_EFFORT.get(level, "medium")


def claude_thinking_budget(level: str) -> int:
    """UI 추론 강도 → Claude 확장 사고 budget_tokens (0=미사용, 현행 동작)."""
    return int(_CLAUDE_THINK_BUDGET.get(level, 0))

# ── 파생 매핑 (기존 페이지 변수명 호환) ─────────────────────────────
MODEL_LABELS  = {k: AI_MODELS[k]["label"] for k in ORDER}
GEMINI_KEYS   = {k for k, v in AI_MODELS.items() if v["provider"] == "gemini"}
GEMINI_ID_MAP = {k: v["api_id"] for k, v in AI_MODELS.items()
                 if v["provider"] == "gemini"}
ANTHROPIC_KEYS = [k for k in ORDER if AI_MODELS[k]["provider"] == "anthropic"]
OPENAI_KEYS   = {k for k, v in AI_MODELS.items() if v["provider"] == "openai"}
OPENAI_ID_MAP = {k: v["api_id"] for k, v in AI_MODELS.items()
                 if v["provider"] == "openai"}


def api_id(model_key: str) -> str:
    """공급자에 전송할 실제 모델 ID (없으면 key 그대로)."""
    return AI_MODELS.get(model_key, {}).get("api_id", model_key)


def is_gemini(model_key: str) -> bool:
    return model_key in GEMINI_KEYS


def is_openai(model_key: str) -> bool:
    return model_key in OPENAI_KEYS


def available_labels(has_anthropic: bool, has_gemini: bool,
                     has_openai: bool = False) -> dict:
    """보유한 API 키에 맞춰 필터링한 {key: label} (ORDER 순)."""
    out = {}
    for k in ORDER:
        prov = AI_MODELS[k]["provider"]
        if (prov == "anthropic" and has_anthropic) or \
           (prov == "gemini" and has_gemini) or \
           (prov == "openai" and has_openai):
            out[k] = AI_MODELS[k]["label"]
    return out


# ══════════════════════════════════════════════
# Gemini 호출 보조 (Phase 14 핫픽스)
# ──────────────────────────────────────────────
# Gemini 3.x 는 내부 "thinking" 토큰이 maxOutputTokens 예산을 함께 소비한다.
# (실측: flash 가 thinking 으로 ~1100 토큰 사용 → 2000 한도면 답변이 잘림.)
# Pro 는 thinking 을 끌 수 없으므로(budget 0 → 400), 한도를 넉넉히 주는 것이
# 모든 Gemini 모델에 통하는 해법이다.
GEMINI_THINKING_HEADROOM = 4096


def gemini_generation_config(answer_tokens: int) -> dict:
    """Gemini generationConfig — 답변용 토큰 + thinking 여유분."""
    return {"maxOutputTokens": int(answer_tokens) + GEMINI_THINKING_HEADROOM}


# ══════════════════════════════════════════════
# OpenAI 호출 보조 (v2026.07.12 — ChatGPT 5.6 Luna/Sol)
# ──────────────────────────────────────────────
# chat.completions 규격. GPT-5.x 는 max_tokens 대신 max_completion_tokens
# 를 요구한다 (reasoning 계열부터의 API 변경).
OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"


def openai_payload(model_key: str, system_prompt: str,
                   messages: list, answer_tokens: int,
                   effort: str | None = None) -> dict:
    """OpenAI chat.completions 페이로드 — system + multi-turn messages.

    messages: [{"role": "user"|"assistant", "content": str}, ...]
    effort: UI 추론 강도(REASONING_LEVELS). 지정 시 reasoning_effort 주입.
            None 이면 미주입(공급자 기본) — 하위 호환.
    """
    payload = {
        "model": api_id(model_key),
        "max_completion_tokens": int(answer_tokens),
        "messages": ([{"role": "system", "content": system_prompt}]
                     + list(messages)),
    }
    if effort:
        payload["reasoning_effort"] = openai_reasoning_effort(effort)
    return payload


def parse_openai_text(resp_json: dict) -> str:
    """OpenAI chat.completions 응답에서 본문을 안전하게 추출.

    - 오류/빈 응답/잘림(finish_reason=length)을 사람이 읽을 메시지로 반환
    - 모델 ID 오류(404 계열 error.message)도 그대로 노출 — api_id 정정 유도
    """
    if not isinstance(resp_json, dict):
        return "⚠️ OpenAI 응답 형식 오류"
    err = (resp_json.get("error") or {}).get("message")
    if err:
        return (f"⚠️ OpenAI 오류: {err}\n"
                "(모델 ID 오류라면 ai_models.py 의 gpt-* api_id 를 실제 ID 로 "
                "정정 — python -X utf8 list_openai_models.py 로 확인)")
    choices = resp_json.get("choices") or []
    if not choices:
        return "⚠️ OpenAI 빈 응답 (choices 없음)"
    msg = (choices[0].get("message") or {})
    text = (msg.get("content") or "").strip()
    if not text:
        return (f"⚠️ OpenAI 빈 응답 "
                f"(finish_reason={choices[0].get('finish_reason')})")
    if choices[0].get("finish_reason") == "length":
        text += "\n\n…(출력이 토큰 한도에서 잘렸습니다 — 한도를 늘려 재시도)"
    return text


def parse_gemini_text(resp_json: dict) -> str:
    """Gemini generateContent 응답에서 본문 텍스트를 안전하게 추출.

    - thought 파트 제외 + 모든 text 파트 결합
    - 안전차단/빈 응답/잘림(MAX_TOKENS) 을 사람이 읽을 메시지로 반환
    - parts[0] 만 읽던 기존 파싱의 취약점(KeyError/IndexError) 제거
    """
    if not isinstance(resp_json, dict):
        return "⚠️ Gemini 응답 형식 오류"
    err = (resp_json.get("error") or {}).get("message")
    if err:
        return f"⚠️ Gemini 오류: {err}"
    cands = resp_json.get("candidates") or []
    if not cands:
        fb = resp_json.get("promptFeedback")
        return f"⚠️ Gemini 응답 없음 (안전 차단 가능성: {fb})"
    cand = cands[0]
    parts = (cand.get("content") or {}).get("parts") or []
    texts = [p["text"] for p in parts
             if p.get("text") and not p.get("thought")]
    text = "\n".join(texts).strip()
    finish = cand.get("finishReason")
    if not text:
        return (f"⚠️ Gemini 빈 응답 (finishReason={finish}). "
                "토큰 한도를 늘리거나 다시 시도해주세요.")
    if finish == "MAX_TOKENS":
        text += "\n\n…(출력이 토큰 한도에서 잘렸습니다 — 한도를 늘려 재시도)"
    return text
