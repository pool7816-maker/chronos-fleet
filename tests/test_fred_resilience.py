import requests

from collectors import fred


class _Response:
    def __init__(self, status_code, headers=None):
        self.status_code = status_code
        self.headers = headers or {}


def test_redact_masks_query_secret_even_when_key_lookup_fails(monkeypatch):
    monkeypatch.setattr(
        fred, "get_fred_key", lambda: (_ for _ in ()).throw(OSError("offline")))

    message = (
        "request failed: https://api.stlouisfed.org/fred/series/observations"
        "?series_id=GDP&api_key=top-secret-value&file_type=json"
    )

    redacted = fred._redact(message)
    assert "top-secret-value" not in redacted
    assert "api_key=***" in redacted


def test_retry_honors_429_retry_after_without_logging_url(monkeypatch, capsys):
    responses = [
        _Response(429, {"Retry-After": "4"}),
        _Response(200),
    ]
    sleeps = []
    monkeypatch.setattr(fred.requests, "get", lambda *_a, **_k: responses.pop(0))
    monkeypatch.setattr(fred.time, "sleep", sleeps.append)

    response = fred._get_with_retry(
        "https://example.test?api_key=must-not-appear", retries=3, delay=1)

    assert response.status_code == 200
    assert sleeps == [4.0]
    output = capsys.readouterr().out
    assert "HTTP 429" in output
    assert "must-not-appear" not in output


def test_retry_recovers_from_transient_connection_error(monkeypatch, capsys):
    outcomes = [
        requests.exceptions.ConnectionError(
            "https://example.test?api_key=must-not-appear"),
        _Response(200),
    ]
    sleeps = []

    def _request(*_args, **_kwargs):
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(fred.requests, "get", _request)
    monkeypatch.setattr(fred.time, "sleep", sleeps.append)

    response = fred._get_with_retry(
        "https://example.test?api_key=must-not-appear", retries=3, delay=2)

    assert response.status_code == 200
    assert sleeps == [2.0]
    output = capsys.readouterr().out
    assert "일시적 네트워크 오류" in output
    assert "must-not-appear" not in output


def test_retry_returns_final_429_for_caller_fail_closed(monkeypatch):
    responses = [_Response(429), _Response(429), _Response(429)]
    monkeypatch.setattr(fred.requests, "get", lambda *_a, **_k: responses.pop(0))
    monkeypatch.setattr(fred.time, "sleep", lambda _seconds: None)

    response = fred._get_with_retry(
        "https://example.test?api_key=secret", retries=3, delay=0)

    assert response.status_code == 429
