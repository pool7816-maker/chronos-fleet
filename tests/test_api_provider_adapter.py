from advisor.providers import api


def test_api_adapter_reports_missing_key_without_network(monkeypatch):
    monkeypatch.setattr(api, "get_openai_key", lambda: None)
    monkeypatch.setattr(
        api.requests,
        "post",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("network called")),
    )
    result = api.call_api_chat(
        [{"role": "user", "content": "질문"}],
        "gpt-luna",
        system_prompt="system",
        web_search_addendum="web",
    )
    assert "OPENAI_API_KEY" in result


def test_api_dispatch_preserves_options(monkeypatch):
    captured = {}

    def fake_openai(messages, model, **kwargs):
        captured.update({"messages": messages, "model": model, **kwargs})
        return "ok"

    monkeypatch.setattr(api, "_call_openai", fake_openai)
    result = api.call_api_chat(
        [{"role": "user", "content": "질문"}],
        "gpt-luna",
        max_tokens=8000,
        effort="high",
        mode="pro",
        web_search=True,
        system_prompt="system",
        web_search_addendum="web",
    )
    assert result == "ok"
    assert captured["max_tokens"] == 24000
    assert captured["effort"] == "high"
    assert captured["mode"] == "pro"
    assert captured["web_search"] is True
    assert captured["system_prompt"] == "system"


def test_openai_result_preserves_provider_reported_sources_and_queries(monkeypatch):
    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "status": "completed",
                "output": [
                    {
                        "type": "web_search_call",
                        "action": {
                            "type": "search",
                            "query": "latest market event",
                            "sources": [
                                {"url": "https://example.com/all", "title": "All"},
                            ],
                        },
                    },
                    {
                        "type": "message",
                        "content": [{
                            "type": "output_text",
                            "text": "외부 사실",
                            "annotations": [{
                                "type": "url_citation",
                                "url": "https://example.com/cited",
                                "title": "Cited",
                            }],
                        }],
                    },
                ],
            }

        def raise_for_status(self):
            return None

    monkeypatch.setattr(api, "get_openai_key", lambda: "test-key")
    monkeypatch.setattr(api.requests, "post", lambda *args, **kwargs: FakeResponse())
    result = api.call_api_chat_result(
        [{"role": "user", "content": "질문"}],
        "gpt-sol",
        web_search=True,
        system_prompt="system",
        web_search_addendum="web",
    )

    assert isinstance(result, api.ApiChatResult)
    assert result.provider == "openai"
    assert result.web_search_requested is True
    assert result.search_queries == ("latest market event",)
    assert {source["relation"] for source in result.sources} == {"consulted", "cited"}
    assert result.text == "외부 사실"
    assert "https://example.com/cited" not in result.text


def test_result_path_reports_missing_key_without_network(monkeypatch):
    monkeypatch.setattr(api, "get_openai_key", lambda: None)
    monkeypatch.setattr(
        api.requests,
        "post",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("network called")),
    )
    result = api.call_api_chat_result(
        [{"role": "user", "content": "질문"}],
        "gpt-sol",
        web_search=True,
        system_prompt="system",
        web_search_addendum="web",
    )
    assert result.provider_failed is True
    assert result.sources == ()
    assert "OPENAI_API_KEY" in result.text
