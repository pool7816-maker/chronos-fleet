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
    "claude-opus-5": {
        "provider": "anthropic",
        "api_id":   "claude-opus-5",          # v2026.08.01 — Anthropic 공식 모델 표 확인
        "label":    "🧬 Claude Opus 5",
    },
    "claude-fable-5": {
        "provider": "anthropic",
        "api_id":   "claude-fable-5",         # v2026.07.19 — Fable 5 (Claude 5 계열, 사령관 요청)
        "label":    "🎭 Claude Fable 5",
    },
    "gemini-flash": {
        "provider": "gemini",
        "api_id":   "gemini-3.6-flash",          # v2026.07.19 — 현재 Flash 만 제공(사령관 확인, Pro 미출시)
        "label":    "✨ Gemini 3.6 Flash",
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
        "label":    "🌙 ChatGPT 5.6 Luna",
    },
    "gpt-sol": {
        "provider": "openai",
        "api_id":   "gpt-5.6-sol",
        "label":    "☀️ ChatGPT 5.6 Sol",
    },
}

# UI 셀렉트박스 표시 순서
ORDER = ["claude-opus-5", "claude-fable-5", "gemini-flash",
         "gpt-luna", "gpt-sol"]

# 기본 모델도 화면마다 ID를 다시 적지 않고 레지스트리 순서에서 파생한다.
DEFAULT_API_MODEL_KEY = ORDER[0]
DEFAULT_ANTHROPIC_MODEL_KEY = next(
    key for key in ORDER if AI_MODELS[key]["provider"] == "anthropic"
)


# ══════════════════════════════════════════════
# 추론 강도 (Reasoning effort) — v2026.07.19 (사령관 요청 + 실측 정정)
# ──────────────────────────────────────────────
# 실측(2026-07-19 사령관 PC):
#   · OpenAI 플레이그라운드 노력 옵션 = none/low/medium/high/xhigh (5단, 'minimal' 아님).
#   · Claude Opus 5는 adaptive thinking + output_config.effort를 지원.
# 공급자별 매핑 (단일 진실원천 — 3페이지 공용):
#   OpenAI(gpt-*):   chat.completions 의 reasoning_effort = 값 그대로.
#   Claude(claude-*): thinking={type:adaptive} + output_config={effort: 값}
#                     (none/None 이면 미주입 → 표준 추론, 무회귀).
#   Gemini(flash):   동적 thinking 자동 — 효과 미적용(선택 무해, 표시만).
# ⚠️ none/xhigh 의 실 수용 여부는 모델별 상이 가능(high 는 검증됨) — 오류는
#    응답에 그대로 노출. medium 기본값은 공급자 기본과 동일해 회귀가 없다.
# ※ OpenAI 'Reasoning mode(standard/pro)' 는 Responses API 의 reasoning.mode —
#    사령관 '코드 보기' 실측(2026-07-19)으로 확정, openai_responses_payload 배선.
REASONING_EFFORTS = ["none", "low", "medium", "high", "xhigh"]   # 낮음 → 높음
DEFAULT_EFFORT = "medium"
# OpenAI Responses API reasoning.mode (standard/pro) — gpt-* 전용, Claude/Gemini 무관.
REASONING_MODES = ["standard", "pro"]
DEFAULT_MODE = "standard"

# 최대 출력 토큰 자동 상향 — 추론 토큰이 max 를 답변과 공유하므로, 강한
# 추론일수록 여유 하한을 둔다(상한은 캡일 뿐 — 짧은 답변은 다 안 쓴다).
_EFFORT_MIN_TOKENS = {"none": 0, "low": 0, "medium": 0,
                      "high": 24000, "xhigh": 32000}


def effective_max_tokens(user_max: int, effort: str | None) -> int:
    """사용자 지정 상한과 강도별 하한 중 큰 값(자동 상향). 캡이라 낭비 없음."""
    return max(int(user_max), _EFFORT_MIN_TOKENS.get(effort or "", 0))


def claude_reasoning(effort: str | None) -> tuple[dict | None, dict | None]:
    """UI 추론 강도 → Claude (thinking, output_config) 쌍.

    실측 정정: 구식 thinking.type='enabled' 대신 신식 'adaptive' + output_config.
    'none'/None 이면 (None, None) — 사고 미개입(표준·무회귀).
    """
    if not effort or effort == "none":
        return None, None
    return {"type": "adaptive"}, {"effort": effort}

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
    effort: 추론 강도(REASONING_EFFORTS 값 그대로 — none/low/medium/high/xhigh).
            지정 시 reasoning_effort 주입, None 이면 미주입(공급자 기본).
    """
    payload = {
        "model": api_id(model_key),
        "max_completion_tokens": int(answer_tokens),
        "messages": ([{"role": "system", "content": system_prompt}]
                     + list(messages)),
    }
    if effort:
        payload["reasoning_effort"] = effort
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


# ══════════════════════════════════════════════
# OpenAI Responses API (v2026.07.19 — reasoning.mode 지원)
# ──────────────────────────────────────────────
# 사령관 '코드 보기' 실측: gpt-5.6-* 는 Responses API 를 쓰며 mode(standard/pro)
# 는 reasoning.mode 로만 노출된다(chat.completions 엔 없음). 09_ask 전용 이관 —
# 07/08 단발 호출은 chat.completions 유지(mode 불필요).
#   요청: {model, instructions(system), input(messages), reasoning{effort,mode},
#          max_output_tokens, store:false}
#   응답: output[] 배열 — type=='message' → content[].type=='output_text'.text
OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"


# ══════════════════════════════════════════════
# 웹 검색 (옵트인) 공용 — 공급자별 도구 식별자 단일 수정점 (v2026.07.19)
# ──────────────────────────────────────────────
# ⚠️ 도구 식별자/버전은 공급자별로 다르고 갱신될 수 있다 — 오류 시 여기 한 곳만
#    고치면 3페이지 반영. (OpenAI 는 openai_responses_payload 에서 직접 조립.)
WEB_SEARCH_TOOL_CLAUDE = {"type": "web_search_20250305", "name": "web_search"}
WEB_SEARCH_TOOL_GEMINI = {"google_search": {}}


def rate_limit_wait_seconds(resp_json: dict) -> float | None:
    """공급자 응답이 rate limit 이면 권장 대기 초, 아니면 None (자동 재시도용).

    OpenAI: error.type=='rate_limit_exceeded' 또는 message 에 'Rate limit' +
            'try again in Xs'. Gemini/Claude: RESOURCE_EXHAUSTED/rate_limit_error.
    메시지에서 초를 파싱하면 그 값(+여유), 없으면 기본 5초. 상한 20초.
    """
    import re
    if not isinstance(resp_json, dict):
        return None
    err = resp_json.get("error") or {}
    etype = str(err.get("type") or err.get("status") or "")
    msg = str(err.get("message") or "")
    hit = ("rate_limit" in etype.lower() or "RESOURCE_EXHAUSTED" in etype
           or "Rate limit" in msg or "rate limit" in msg.lower())
    if not hit:
        return None
    m = re.search(r"try again in ([\d.]+)\s*s", msg)
    wait = (float(m.group(1)) + 0.5) if m else 5.0
    return min(wait, 20.0)


def web_sources_footnote(pairs: list) -> str:
    """(url, title) 목록 → '🌐 외부 출처' 각주 (URL 중복 제거·순서 보존).

    3공급자 파서 공용 — 웹=정보성·시스템 판정 아님을 라벨로 명시.
    """
    seen: set = set()
    lines: list[str] = []
    for url, title in pairs:
        if url and url not in seen:
            seen.add(url)
            lines.append(f"- [{title or url}]({url})")
    if not lines:
        return ""
    return ("\n\n---\n🌐 **외부 출처 (웹 검색 — 정보성, 시스템 판정 아님)**\n"
            + "\n".join(lines))


def openai_responses_payload(model_key: str, system_prompt: str,
                             messages: list, answer_tokens: int,
                             effort: str | None = None,
                             mode: str | None = None,
                             web_search: bool = False) -> dict:
    """OpenAI Responses API 페이로드 — reasoning.effort + reasoning.mode + 웹검색.

    messages: [{"role": "user"|"assistant", "content": str}, ...] (input 직결).
    effort: none/low/medium/high/xhigh (값 그대로) — 'none'/None 이면 미주입.
    mode:   standard/pro — pro 만 명시 주입(standard 는 기본이라 생략 가능하나
            명시해도 무해). Claude/Gemini 와 무관(gpt 전용).
    web_search: True 면 내장 web_search 도구 활성(옵트인) + 출처 include.
    store=false: OpenAI 서버 미보존(매 턴 전체 히스토리 전송 — 무상태).
    """
    payload = {
        "model": api_id(model_key),
        "instructions": system_prompt,
        "input": list(messages),
        "max_output_tokens": int(answer_tokens),
        "store": False,
    }
    reasoning: dict = {}
    if effort and effort != "none":
        reasoning["effort"] = effort
    if mode:
        reasoning["mode"] = mode
    if reasoning:
        payload["reasoning"] = reasoning
    if web_search:
        # Responses API 내장 도구 — 모델이 필요 시 자동 검색. 출처 인용은
        # message.content 의 url_citation annotation 으로 반환(parse 가 각주화).
        payload["tools"] = [{"type": "web_search"}]
        payload["include"] = ["web_search_call.action.sources"]
    return payload


def parse_responses_text(resp_json: dict) -> str:
    """OpenAI Responses API 응답에서 본문(output_text)을 안전 추출.

    - output[] 에서 type=='message' 아이템의 output_text 파트 결합
    - 오류/빈 응답/잘림(status='incomplete', reason='max_output_tokens') 처리
    - reasoning 아이템은 자동 제외(본문 아님)
    - 웹 검색 시 url_citation annotation 을 '🌐 외부 출처' 각주로 부착(정보성)
    """
    if not isinstance(resp_json, dict):
        return "⚠️ OpenAI(responses) 응답 형식 오류"
    err = (resp_json.get("error") or {}).get("message")
    if err:
        if rate_limit_wait_seconds(resp_json) is not None:
            return (f"⚠️ OpenAI 속도 제한(분당 토큰 TPM 초과): {err}\n"
                    "→ 자동 1회 재시도 후에도 지속 — 잠시 후 다시 묻거나, "
                    "최대 출력 토큰·추론 강도·웹검색을 낮춰 요청 크기를 줄이세요.")
        return (f"⚠️ OpenAI 오류: {err}\n"
                "(모델 ID/파라미터 오류라면 ai_models.py 의 gpt-* api_id·reasoning "
                "필드 확인 — python -X utf8 list_openai_models.py)")
    texts = []
    pairs: list = []
    for item in (resp_json.get("output") or []):
        if item.get("type") == "message":
            for c in (item.get("content") or []):
                if c.get("type") == "output_text" and c.get("text"):
                    texts.append(c["text"])
                for ann in (c.get("annotations") or []):
                    if ann.get("type") == "url_citation" and ann.get("url"):
                        pairs.append((ann["url"], ann.get("title")))
    text = "\n".join(texts).strip()
    if not text:                                   # 일부 SDK 편의 필드 폴백
        text = (resp_json.get("output_text") or "").strip()
    if not text:
        return (f"⚠️ OpenAI(responses) 빈 응답 "
                f"(status={resp_json.get('status')})")
    if resp_json.get("status") == "incomplete":
        reason = (resp_json.get("incomplete_details") or {}).get("reason")
        if reason == "max_output_tokens":
            text += ("\n\n…(출력이 토큰 한도에서 잘렸습니다 — 최대 출력 토큰을 "
                     "늘려 재시도)")
    return text + web_sources_footnote(pairs)


def parse_gemini_text(resp_json: dict) -> str:
    """Gemini generateContent 응답에서 본문 텍스트를 안전하게 추출.

    - thought 파트 제외 + 모든 text 파트 결합
    - 안전차단/빈 응답/잘림(MAX_TOKENS) 을 사람이 읽을 메시지로 반환
    - parts[0] 만 읽던 기존 파싱의 취약점(KeyError/IndexError) 제거
    - 웹 검색(google_search grounding) 시 groundingChunks 를 '🌐 외부 출처' 각주로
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
    # 그라운딩(웹 검색) 출처 — groundingMetadata.groundingChunks[].web.{uri,title}
    pairs = []
    for ch in ((cand.get("groundingMetadata") or {}).get("groundingChunks") or []):
        w = ch.get("web") or {}
        if w.get("uri"):
            pairs.append((w["uri"], w.get("title")))
    return text + web_sources_footnote(pairs)
