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
    REASONING_EFFORTS, DEFAULT_EFFORT, claude_reasoning,
    REASONING_MODES, DEFAULT_MODE, effective_max_tokens,
    openai_responses_payload, parse_responses_text,
    web_sources_footnote, WEB_SEARCH_TOOL_CLAUDE, WEB_SEARCH_TOOL_GEMINI,
    rate_limit_wait_seconds,
)


def test_api_ids_exact():
    assert api_id("claude-opus-4-8") == "claude-opus-4-8"   # claude: key==api_id
    assert api_id("claude-fable-5") == "claude-fable-5"      # v2026.07.19 Fable 5
    # v2026.07.19 Gemini 3.6 — Flash 만 제공(사령관 확인), Pro 미출시
    assert api_id("gemini-flash") == "gemini-3.6-flash"


def test_gemini_classification():
    assert is_gemini("gemini-flash")
    assert not is_gemini("claude-opus-4-8")
    assert GEMINI_KEYS == {"gemini-flash"}          # Pro 미등록 (v2026.07.19)
    assert GEMINI_ID_MAP == {"gemini-flash": "gemini-3.6-flash"}


def test_available_labels_filter():
    both = available_labels(True, True)          # openai 기본 False — 하위 호환
    assert list(both.keys()) == [
        "claude-opus-4-8", "claude-fable-5", "gemini-flash"]
    assert set(available_labels(True, False)) == {"claude-opus-4-8", "claude-fable-5"}
    assert set(available_labels(False, True)) == {"gemini-flash"}
    assert available_labels(False, False) == {}


# ── 추론 강도 (Reasoning effort) — v2026.07.19 실측 API 정합 ─────────────

def test_reasoning_efforts_scale():
    """플레이그라운드 실측 5단 (none/low/medium/high/xhigh, 'minimal' 아님)."""
    assert REASONING_EFFORTS == ["none", "low", "medium", "high", "xhigh"]
    assert DEFAULT_EFFORT == "medium" and DEFAULT_EFFORT in REASONING_EFFORTS


def test_claude_reasoning_adaptive_and_none():
    """신식 API: none/None → 미주입(무회귀), 그 외 → adaptive + output_config."""
    assert claude_reasoning(None) == (None, None)
    assert claude_reasoning("none") == (None, None)
    for lvl in ("low", "medium", "high", "xhigh"):
        think, out = claude_reasoning(lvl)
        assert think == {"type": "adaptive"}          # 구식 'enabled' 아님
        assert out == {"effort": lvl}


def test_openai_payload_effort_passthrough():
    msgs = [{"role": "user", "content": "q"}]
    # effort 미지정 → reasoning_effort 키 없음 (하위 호환 — 07/08 chat.completions)
    assert "reasoning_effort" not in openai_payload("gpt-luna", "sys", msgs, 4000)
    # effort 지정 → 값 그대로 전달 (매핑 없음 — 플레이그라운드 값 직결)
    p1 = openai_payload("gpt-luna", "sys", msgs, 4000, effort="xhigh")
    assert p1["reasoning_effort"] == "xhigh"


# ── OpenAI Responses API + mode + 자동 상향 (v2026.07.19 실측) ────────────

def test_reasoning_modes():
    assert REASONING_MODES == ["standard", "pro"]
    assert DEFAULT_MODE == "standard" and DEFAULT_MODE in REASONING_MODES


def test_effective_max_tokens_autoscale():
    """캡 자동 상향: high/xhigh 는 하한 보장, 그 외는 사용자 값 유지."""
    assert effective_max_tokens(8000, "medium") == 8000      # 유지
    assert effective_max_tokens(8000, "high") == 24000       # 상향
    assert effective_max_tokens(8000, "xhigh") == 32000      # 상향
    assert effective_max_tokens(30000, "high") == 30000      # 사용자>하한이면 유지
    assert effective_max_tokens(16000, None) == 16000
    assert effective_max_tokens(16000, "none") == 16000


def test_openai_responses_payload_structure():
    """Responses API: instructions(system)+input(messages)+reasoning{effort,mode}."""
    msgs = [{"role": "user", "content": "질문"},
            {"role": "assistant", "content": "답"},
            {"role": "user", "content": "재질문"}]
    p = openai_responses_payload("gpt-luna", "시스템", msgs, 16000,
                                  effort="high", mode="pro")
    assert p["model"] == OPENAI_ID_MAP["gpt-luna"]
    assert p["instructions"] == "시스템"
    assert p["input"] == msgs                     # multi-turn 순서 보존
    assert p["max_output_tokens"] == 16000
    assert p["store"] is False
    assert p["reasoning"] == {"effort": "high", "mode": "pro"}


def test_openai_responses_payload_none_effort_omits():
    """effort='none' → reasoning.effort 미주입 (mode 만 있으면 mode 만)."""
    msgs = [{"role": "user", "content": "q"}]
    p = openai_responses_payload("gpt-luna", "s", msgs, 8000,
                                  effort="none", mode="standard")
    assert p["reasoning"] == {"mode": "standard"}   # effort 없음
    # effort/mode 둘 다 없으면 reasoning 키 자체 없음
    p2 = openai_responses_payload("gpt-luna", "s", msgs, 8000)
    assert "reasoning" not in p2


def test_parse_responses_text_normal_and_incomplete():
    ok = {"status": "completed", "output": [
        {"type": "reasoning", "summary": []},
        {"type": "message", "role": "assistant",
         "content": [{"type": "output_text", "text": "분석 결과."}]}]}
    assert parse_responses_text(ok) == "분석 결과."
    trunc = {"status": "incomplete",
             "incomplete_details": {"reason": "max_output_tokens"},
             "output": [{"type": "message", "content": [
                 {"type": "output_text", "text": "잘린 답"}]}]}
    out = parse_responses_text(trunc)
    assert out.startswith("잘린 답") and "잘렸" in out


def test_parse_responses_text_error_and_empty():
    e = parse_responses_text({"error": {"message": "unknown parameter mode"}})
    assert "unknown parameter mode" in e and "api_id" in e
    assert parse_responses_text({"status": "completed", "output": []}).startswith("⚠️")


def test_web_search_payload_optin():
    """web_search=True 만 도구·include 주입 (기본 OFF — 무회귀)."""
    msgs = [{"role": "user", "content": "어제 왜"}]
    off = openai_responses_payload("gpt-luna", "s", msgs, 16000)
    assert "tools" not in off and "include" not in off
    on = openai_responses_payload("gpt-luna", "s", msgs, 16000, web_search=True)
    assert on["tools"] == [{"type": "web_search"}]
    assert "web_search_call.action.sources" in on["include"]


def test_parse_responses_appends_url_citations():
    """웹 출처(url_citation)를 '🌐 외부 출처' 각주로 부착 — 중복 제거."""
    j = {"status": "completed", "output": [{"type": "message", "content": [
        {"type": "output_text", "text": "본문.",
         "annotations": [
             {"type": "url_citation", "url": "https://a.com", "title": "A"},
             {"type": "url_citation", "url": "https://a.com", "title": "A"},  # 중복
             {"type": "url_citation", "url": "https://b.com", "title": "B"}]}]}]}
    out = parse_responses_text(j)
    assert out.startswith("본문.")
    assert "🌐" in out and "외부 출처" in out
    assert out.count("https://a.com") == 1 and "https://b.com" in out


def test_web_sources_footnote_dedup_and_empty():
    assert web_sources_footnote([]) == ""                    # 출처 없으면 빈 문자열
    fn = web_sources_footnote([("https://x.com", "X"),
                               ("https://x.com", "X"),        # 중복
                               ("https://y.com", None)])      # title 없음 → URL
    assert fn.count("https://x.com") == 1
    assert "[https://y.com](https://y.com)" in fn             # title 폴백
    assert "시스템 판정 아님" in fn                            # 정보성 라벨


def test_rate_limit_wait_detection():
    """rate limit 감지 + 'try again in Xs' 파싱(+여유, 상한 20s), 아니면 None."""
    oai = {"error": {"type": "rate_limit_exceeded",
                     "message": "Rate limit reached ... try again in 6.121s."}}
    w = rate_limit_wait_seconds(oai)
    assert w is not None and abs(w - 6.621) < 0.01
    gem = {"error": {"status": "RESOURCE_EXHAUSTED", "message": "quota"}}
    assert rate_limit_wait_seconds(gem) == 5.0            # 초 미표기 → 기본 5
    claude = {"error": {"type": "rate_limit_error", "message": "slow down"}}
    assert rate_limit_wait_seconds(claude) == 5.0
    # 상한 20초
    assert rate_limit_wait_seconds(
        {"error": {"type": "rate_limit_exceeded",
                   "message": "try again in 99s"}}) == 20.0
    # rate limit 아님 → None
    assert rate_limit_wait_seconds({"error": {"message": "bad model"}}) is None
    assert rate_limit_wait_seconds({"status": "completed"}) is None


def test_web_tool_identifiers():
    """공급자별 도구 식별자 단일 수정점 (오류 시 여기만 정정)."""
    assert WEB_SEARCH_TOOL_CLAUDE["name"] == "web_search"
    assert WEB_SEARCH_TOOL_CLAUDE["type"].startswith("web_search_")
    assert "google_search" in WEB_SEARCH_TOOL_GEMINI


def test_parse_gemini_grounding_sources():
    """Gemini groundingChunks → 🌐 외부 출처 각주."""
    j = {"candidates": [{"finishReason": "STOP",
          "content": {"parts": [{"text": "분석."}]},
          "groundingMetadata": {"groundingChunks": [
              {"web": {"uri": "https://n.com", "title": "뉴스"}},
              {"web": {"uri": "https://n.com", "title": "뉴스"}}]}}]}   # 중복
    out = parse_gemini_text(j)
    assert out.startswith("분석.")
    assert "🌐" in out and out.count("https://n.com") == 1


# ── OpenAI (v2026.07.12 — ChatGPT 5.6 Luna/Sol) ─────────────────────────

def test_openai_classification():
    assert is_openai("gpt-luna") and is_openai("gpt-sol")
    assert not is_openai("claude-opus-4-8") and not is_openai("gemini-flash")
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
