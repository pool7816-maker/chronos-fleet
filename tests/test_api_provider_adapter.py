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
