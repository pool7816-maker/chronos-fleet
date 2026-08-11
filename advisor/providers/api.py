"""기존 OpenAI·Anthropic·Gemini API 호출의 provider adapter.

Phase 47-A는 호출 의미를 바꾸지 않고 Streamlit 페이지에서 네트워크·인증 코드를
분리한다. API 과금 동의 라우터는 월정액 adapter 도입 단계에서 UI에 연결한다.
"""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Mapping

import requests

from ai_models import (
    GEMINI_ID_MAP,
    GEMINI_KEYS,
    OPENAI_KEYS,
    OPENAI_RESPONSES_URL,
    WEB_SEARCH_TOOL_CLAUDE,
    WEB_SEARCH_TOOL_GEMINI,
    api_id,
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


@dataclass(frozen=True)
class ApiChatResult:
    text: str
    provider: str
    model: str
    web_search_requested: bool
    sources: tuple[Mapping[str, Any], ...] = ()
    search_queries: tuple[str, ...] = ()
    provider_failed: bool = False


def _finish(
    text: str,
    *,
    provider: str,
    model: str,
    web_search: bool,
    capture_metadata: bool,
    sources: list[dict] | None = None,
    search_queries: list[str] | None = None,
    provider_failed: bool = False,
) -> str | ApiChatResult:
    if capture_metadata and web_search:
        marker = "\n\n---\n🌐 **외부 출처"
        prefix, separator, _footer = text.rpartition(marker)
        if separator:
            text = prefix.rstrip()
    result = ApiChatResult(
        text=text,
        provider=provider,
        model=api_id(model),
        web_search_requested=bool(web_search),
        sources=tuple(sources or ()),
        search_queries=tuple(search_queries or ()),
        provider_failed=provider_failed,
    )
    return result if capture_metadata else result.text


def _openai_research_metadata(data: Mapping[str, Any]) -> tuple[list[dict], list[str]]:
    sources: list[dict] = []
    queries: list[str] = []
    for item in data.get("output") or []:
        if item.get("type") == "web_search_call":
            action = item.get("action") or {}
            raw_queries = action.get("queries") or []
            if isinstance(raw_queries, str):
                raw_queries = [raw_queries]
            if action.get("query"):
                raw_queries = [action["query"], *raw_queries]
            queries.extend(str(value) for value in raw_queries if str(value).strip())
            for source in action.get("sources") or []:
                if isinstance(source, Mapping) and source.get("url"):
                    sources.append({
                        "url": source["url"],
                        "title": source.get("title"),
                        "relation": "consulted",
                    })
        if item.get("type") == "message":
            for block in item.get("content") or []:
                for citation in block.get("annotations") or []:
                    if citation.get("type") == "url_citation" and citation.get("url"):
                        sources.append({
                            "url": citation["url"],
                            "title": citation.get("title"),
                            "relation": "cited",
                        })
    return sources, list(dict.fromkeys(queries))


def _gemini_research_metadata(data: Mapping[str, Any]) -> tuple[list[dict], list[str]]:
    candidates = data.get("candidates") or []
    if not candidates:
        return [], []
    grounding = candidates[0].get("groundingMetadata") or {}
    sources = []
    for chunk in grounding.get("groundingChunks") or []:
        web = chunk.get("web") or {}
        if web.get("uri"):
            sources.append({
                "url": web["uri"],
                "title": web.get("title"),
                "relation": "grounded",
            })
    raw_queries = grounding.get("webSearchQueries") or []
    if isinstance(raw_queries, str):
        raw_queries = [raw_queries]
    queries = [
        str(value) for value in raw_queries
        if str(value).strip()
    ]
    return sources, list(dict.fromkeys(queries))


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
    capture_metadata: bool = False,
) -> str | ApiChatResult:
    api_key = get_gemini_key()
    if not api_key:
        return _finish(
            "❌ GEMINI_API_KEY 가 secrets.json 에 없습니다.",
            provider="gemini", model=model, web_search=web_search,
            capture_metadata=capture_metadata, provider_failed=True,
        )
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
                return _finish(
                    f"⚠️ Gemini 응답 파싱 실패 (HTTP {response.status_code})",
                    provider="gemini", model=model, web_search=web_search,
                    capture_metadata=capture_metadata, provider_failed=True,
                )
            wait = rate_limit_wait_seconds(data)
            if wait is not None and attempt == 0:
                time.sleep(wait)
                continue
            sources, queries = _gemini_research_metadata(data)
            return _finish(
                parse_gemini_text(data),
                provider="gemini", model=model, web_search=web_search,
                capture_metadata=capture_metadata,
                sources=sources, search_queries=queries,
                provider_failed=bool(data.get("error")),
            )
    except requests.exceptions.Timeout:
        return _finish(
            "⚠️ Gemini API 타임아웃.",
            provider="gemini", model=model, web_search=web_search,
            capture_metadata=capture_metadata, provider_failed=True,
        )
    except Exception as exc:
        return _finish(
            f"❌ Gemini API 호출 실패: {exc}",
            provider="gemini", model=model, web_search=web_search,
            capture_metadata=capture_metadata, provider_failed=True,
        )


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
    capture_metadata: bool = False,
) -> str | ApiChatResult:
    api_key = get_openai_key()
    if not api_key:
        return _finish(
            "❌ OPENAI_API_KEY 가 secrets.json 에 없습니다.",
            provider="openai", model=model, web_search=web_search,
            capture_metadata=capture_metadata, provider_failed=True,
        )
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
                return _finish(
                    "⚠️ OpenAI 응답 파싱 실패",
                    provider="openai", model=model, web_search=web_search,
                    capture_metadata=capture_metadata, provider_failed=True,
                )
            wait = rate_limit_wait_seconds(data)
            if wait is not None and attempt == 0:
                time.sleep(wait)
                continue
            sources, queries = _openai_research_metadata(data)
            return _finish(
                parse_responses_text(data),
                provider="openai", model=model, web_search=web_search,
                capture_metadata=capture_metadata,
                sources=sources, search_queries=queries,
                provider_failed=bool(data.get("error")),
            )
    except requests.exceptions.Timeout:
        return _finish(
            f"⚠️ OpenAI API 타임아웃 ({timeout}초 초과).",
            provider="openai", model=model, web_search=web_search,
            capture_metadata=capture_metadata, provider_failed=True,
        )
    except Exception as exc:
        return _finish(
            f"❌ OpenAI API 호출 실패: {exc}",
            provider="openai", model=model, web_search=web_search,
            capture_metadata=capture_metadata, provider_failed=True,
        )


def _call_anthropic(
    messages: list,
    model: str,
    *,
    system_prompt: str,
    web_search_addendum: str,
    max_tokens: int,
    effort: str | None,
    web_search: bool,
    capture_metadata: bool = False,
) -> str | ApiChatResult:
    api_key = get_anthropic_key()
    if not api_key:
        return _finish(
            "❌ ANTHROPIC_API_KEY 가 secrets.json 에 없습니다.",
            provider="anthropic", model=model, web_search=web_search,
            capture_metadata=capture_metadata, provider_failed=True,
        )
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
                return _finish(
                    f"⚠️ Claude 응답 파싱 실패 (HTTP {response.status_code})",
                    provider="anthropic", model=model, web_search=web_search,
                    capture_metadata=capture_metadata, provider_failed=True,
                )
            wait = rate_limit_wait_seconds(data)
            if wait is not None and attempt == 0:
                time.sleep(wait)
                continue
            error = (data.get("error") or {}).get("message")
            if error:
                return _finish(
                    f"❌ Claude 오류: {error}",
                    provider="anthropic", model=model, web_search=web_search,
                    capture_metadata=capture_metadata, provider_failed=True,
                )
            texts, sources = [], []
            search_queries: list[str] = []
            for block in data.get("content") or []:
                if block.get("type") == "server_tool_use":
                    query = (block.get("input") or {}).get("query")
                    if query:
                        search_queries.append(str(query))
                if block.get("type") == "text" and block.get("text"):
                    texts.append(block["text"])
                    for citation in block.get("citations") or []:
                        if citation.get("url"):
                            sources.append({
                                "url": citation["url"],
                                "title": citation.get("title"),
                                "relation": "cited",
                            })
            joined = "\n".join(texts).strip()
            if joined:
                pairs = [(item["url"], item.get("title")) for item in sources]
                return _finish(
                    joined + web_sources_footnote(pairs),
                    provider="anthropic", model=model, web_search=web_search,
                    capture_metadata=capture_metadata,
                    sources=sources,
                    search_queries=list(dict.fromkeys(search_queries)),
                )
            return _finish(
                f"(빈 응답) — raw: {data}",
                provider="anthropic", model=model, web_search=web_search,
                capture_metadata=capture_metadata, provider_failed=True,
            )
    except requests.exceptions.Timeout:
        return _finish(
            "⚠️ API 타임아웃. Opus 5는 정밀 모델이므로 Fable 5나 "
            "Gemini Flash도 시도해 보세요.",
            provider="anthropic", model=model, web_search=web_search,
            capture_metadata=capture_metadata, provider_failed=True,
        )
    except Exception as exc:
        return _finish(
            f"❌ API 호출 실패: {exc}",
            provider="anthropic", model=model, web_search=web_search,
            capture_metadata=capture_metadata, provider_failed=True,
        )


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


def call_api_chat_result(
    messages: list,
    model: str,
    max_tokens: int = 8000,
    effort: str | None = None,
    mode: str | None = None,
    web_search: bool = False,
    *,
    system_prompt: str,
    web_search_addendum: str,
) -> ApiChatResult:
    """답변과 공급자 원시 웹 출처 메타데이터를 함께 반환한다."""
    effective_tokens = effective_max_tokens(max_tokens, effort)
    common = {
        "system_prompt": system_prompt,
        "web_search_addendum": web_search_addendum,
        "max_tokens": effective_tokens,
        "web_search": web_search,
        "capture_metadata": True,
    }
    if model in GEMINI_KEYS:
        result = _call_gemini(messages, model, **common)
    elif model in OPENAI_KEYS:
        result = _call_openai(
            messages, model, effort=effort, mode=mode, **common)
    else:
        result = _call_anthropic(
            messages, model, effort=effort, **common)
    if not isinstance(result, ApiChatResult):
        return ApiChatResult(
            text=str(result),
            provider="unknown",
            model=model,
            web_search_requested=web_search,
            provider_failed=True,
        )
    return result
