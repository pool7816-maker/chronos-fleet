"""기존 OpenAI·Anthropic·Gemini API 호출의 provider adapter.

Phase 47-A는 호출 의미를 바꾸지 않고 Streamlit 페이지에서 네트워크·인증 코드를
분리한다. API 과금 동의 라우터는 월정액 adapter 도입 단계에서 UI에 연결한다.
"""

from __future__ import annotations

import time

import requests

from ai_models import (
    GEMINI_ID_MAP,
    GEMINI_KEYS,
    OPENAI_KEYS,
    OPENAI_RESPONSES_URL,
    WEB_SEARCH_TOOL_CLAUDE,
    WEB_SEARCH_TOOL_GEMINI,
    available_labels,
    claude_reasoning,
    effective_max_tokens,
    gemini_generation_config,
    openai_responses_payload,
    parse_gemini_text,
    parse_responses_text,
    rate_limit_wait_seconds,
    web_sources_footnote,
)
from database import get_anthropic_key, get_gemini_key, get_openai_key


def available_api_models() -> dict[str, str]:
    """키 값을 노출하지 않고 기존 API 모델 가용성만 반환한다."""
    return available_labels(
        bool(get_anthropic_key()),
        bool(get_gemini_key()),
        bool(get_openai_key()),
    )


def _call_gemini(
    messages: list,
    model: str,
    *,
    system_prompt: str,
    web_search_addendum: str,
    max_tokens: int,
    web_search: bool,
) -> str:
    api_key = get_gemini_key()
    if not api_key:
        return "❌ GEMINI_API_KEY 가 secrets.json 에 없습니다."
    gmodel = GEMINI_ID_MAP.get(model, model)
    prompt = system_prompt + (web_search_addendum if web_search else "")
    try:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{gmodel}:generateContent?key={api_key}"
        )
        contents = []
        for message in messages:
            role = "user" if message["role"] == "user" else "model"
            contents.append({"role": role, "parts": [{"text": message["content"]}]})
        payload = {
            "system_instruction": {"parts": [{"text": prompt}]},
            "contents": contents,
            "generationConfig": gemini_generation_config(max_tokens),
        }
        if web_search:
            payload["tools"] = [WEB_SEARCH_TOOL_GEMINI]
        for attempt in range(2):
            response = requests.post(
                url,
                json=payload,
                timeout=240 if web_search else 120,
            )
            try:
                data = response.json()
            except ValueError:
                return f"⚠️ Gemini 응답 파싱 실패 (HTTP {response.status_code})"
            wait = rate_limit_wait_seconds(data)
            if wait is not None and attempt == 0:
                time.sleep(wait)
                continue
            return parse_gemini_text(data)
    except requests.exceptions.Timeout:
        return "⚠️ Gemini API 타임아웃."
    except Exception as exc:
        return f"❌ Gemini API 호출 실패: {exc}"


def _call_openai(
    messages: list,
    model: str,
    *,
    system_prompt: str,
    web_search_addendum: str,
    max_tokens: int,
    effort: str | None,
    mode: str | None,
    web_search: bool,
) -> str:
    api_key = get_openai_key()
    if not api_key:
        return "❌ OPENAI_API_KEY 가 secrets.json 에 없습니다."
    prompt = system_prompt + (web_search_addendum if web_search else "")
    timeout = 240 if web_search else 120
    payload = openai_responses_payload(
        model,
        prompt,
        messages,
        max_tokens,
        effort=effort,
        mode=mode,
        web_search=web_search,
    )
    try:
        for attempt in range(2):
            response = requests.post(
                OPENAI_RESPONSES_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "content-type": "application/json",
                },
                json=payload,
                timeout=timeout,
            )
            try:
                data = response.json()
            except ValueError:
                response.raise_for_status()
                return "⚠️ OpenAI 응답 파싱 실패"
            wait = rate_limit_wait_seconds(data)
            if wait is not None and attempt == 0:
                time.sleep(wait)
                continue
            return parse_responses_text(data)
    except requests.exceptions.Timeout:
        return f"⚠️ OpenAI API 타임아웃 ({timeout}초 초과)."
    except Exception as exc:
        return f"❌ OpenAI API 호출 실패: {exc}"


def _call_anthropic(
    messages: list,
    model: str,
    *,
    system_prompt: str,
    web_search_addendum: str,
    max_tokens: int,
    effort: str | None,
    web_search: bool,
) -> str:
    api_key = get_anthropic_key()
    if not api_key:
        return "❌ ANTHROPIC_API_KEY 가 secrets.json 에 없습니다."
    try:
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system_prompt + (web_search_addendum if web_search else ""),
            "messages": messages,
        }
        thinking, output_config = claude_reasoning(effort)
        if thinking and output_config:
            payload["thinking"] = thinking
            payload["output_config"] = output_config
        if web_search:
            payload["tools"] = [WEB_SEARCH_TOOL_CLAUDE]
        for attempt in range(2):
            response = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                json=payload,
                timeout=240 if web_search else 120,
            )
            try:
                data = response.json()
            except ValueError:
                return f"⚠️ Claude 응답 파싱 실패 (HTTP {response.status_code})"
            wait = rate_limit_wait_seconds(data)
            if wait is not None and attempt == 0:
                time.sleep(wait)
                continue
            error = (data.get("error") or {}).get("message")
            if error:
                return f"❌ Claude 오류: {error}"
            texts, sources = [], []
            for block in data.get("content") or []:
                if block.get("type") == "text" and block.get("text"):
                    texts.append(block["text"])
                    for citation in block.get("citations") or []:
                        if citation.get("url"):
                            sources.append((citation["url"], citation.get("title")))
            joined = "\n".join(texts).strip()
            if joined:
                return joined + web_sources_footnote(sources)
            return f"(빈 응답) — raw: {data}"
    except requests.exceptions.Timeout:
        return (
            "⚠️ API 타임아웃. Opus 5는 정밀 모델이므로 Fable 5나 "
            "Gemini Flash도 시도해 보세요."
        )
    except Exception as exc:
        return f"❌ API 호출 실패: {exc}"


def call_api_chat(
    messages: list,
    model: str,
    max_tokens: int = 8000,
    effort: str | None = None,
    mode: str | None = None,
    web_search: bool = False,
    *,
    system_prompt: str,
    web_search_addendum: str,
) -> str:
    """기존 ASK API multi-turn 호출을 공급자별 adapter로 분기한다."""
    effective_tokens = effective_max_tokens(max_tokens, effort)
    if model in GEMINI_KEYS:
        return _call_gemini(
            messages,
            model,
            system_prompt=system_prompt,
            web_search_addendum=web_search_addendum,
            max_tokens=effective_tokens,
            web_search=web_search,
        )
    if model in OPENAI_KEYS:
        return _call_openai(
            messages,
            model,
            system_prompt=system_prompt,
            web_search_addendum=web_search_addendum,
            max_tokens=effective_tokens,
            effort=effort,
            mode=mode,
            web_search=web_search,
        )
    return _call_anthropic(
        messages,
        model,
        system_prompt=system_prompt,
        web_search_addendum=web_search_addendum,
        max_tokens=effective_tokens,
        effort=effort,
        web_search=web_search,
    )
