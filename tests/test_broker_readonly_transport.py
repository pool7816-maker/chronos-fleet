import json

import pytest
from requests.exceptions import ConnectTimeout, ConnectionError

from broker_readonly_transport import BrokerReadError, ReadOnlySession

CREDS = {"client_id": "PRIVATE_ID_SENTINEL", "client_secret": "PRIVATE_SECRET_SENTINEL"}


class Response:
    def __init__(self, body=None, status=200, raw=None, headers=None):
        self.status_code, self.headers = status, headers or {"Content-Type": "application/json", "Set-Cookie": "PRIVATE_COOKIE"}
        self.raw = raw if raw is not None else json.dumps(body or {}).encode()
        self.closed = False

    def iter_content(self, chunk_size):
        yield self.raw

    def close(self):
        self.closed = True


def fake():
    calls, responses = [], []
    def sender(method, url, **kw):
        calls.append((method, url, kw))
        response = Response({"access_token": "PRIVATE_TOKEN", "expires_in": 3600} if method == "POST" else {"result": []})
        responses.append(response)
        return response
    return sender, calls, responses


@pytest.mark.parametrize("provider,path", [("toss", "/api/v1/orders/abc/cancel"),
    ("toss", "https://other.invalid/api/v1/holdings"), ("toss", "/api/v1/conditional-orders"),
    ("meritz", "/trading/v1/overseas/orders"), ("meritz", "/forex/v1/exchanges")])
def test_nonread_paths_fail_before_auth(provider, path):
    sender, calls, _ = fake()
    client = ReadOnlySession(provider, CREDS, sender=sender)
    with pytest.raises(BrokerReadError, match="NON_READ_PATH"):
        client.call(path, {})
    assert calls == []


def test_toss_auth_once_and_headers_body_never_exposed():
    sender, calls, responses = fake()
    client = ReadOnlySession("toss", CREDS, sender=sender)
    first = client.call("/api/v1/accounts", {})
    client.call("/api/v1/holdings", {}, headers={"X-Tossinvest-Account": "1"})
    assert [item[0] for item in calls] == ["POST", "GET", "GET"]
    assert calls[0][2]["data"] == {"grant_type": "client_credentials", **CREDS}
    assert calls[2][2]["headers"]["X-Tossinvest-Account"] == "1"
    assert "set-cookie" not in first["headers"]
    assert "PRIVATE_TOKEN" not in json.dumps(first) and "PRIVATE_SECRET" not in repr(client)
    assert all(r.closed for r in responses)
    assert all(c[2]["verify"] is True and c[2]["allow_redirects"] is False for c in calls)


def test_meritz_login_scope_mac_and_opaque_continuation_preserved():
    sender, calls, _ = fake()
    client = ReadOnlySession("meritz", CREDS, sender=sender, mac="AABBCCDDEEFF")
    client.call("/accounts/v1/me/overseas/holdings", {"tr_cont": "1", "tr_cont_key": "  opaque  "})
    assert calls[0][2]["data"]["scope"] == "login"
    assert calls[1][2]["headers"]["mac_address"] == "AABBCCDDEEFF"
    assert calls[1][2]["params"]["tr_cont_key"] == "  opaque  "


@pytest.mark.parametrize("params,headers", [({"client_secret": "secret"}, {}),
    ({}, {"Authorization": "other"}), ({}, {"X-Tossinvest-Account": "1\r\nsecret"}), ({}, {})])
def test_invalid_query_or_account_headers_do_not_auth(params, headers):
    sender, calls, _ = fake()
    client = ReadOnlySession("toss", CREDS, sender=sender)
    with pytest.raises(BrokerReadError):
        client.call("/api/v1/holdings", params, headers=headers)
    assert not calls


@pytest.mark.parametrize("response,code", [(Response(status=302), "REDIRECT_REFUSED"),
    (Response(status=403), "HTTP_403"), (Response(raw=b"PRIVATE_SECRET_NOT_JSON"), "TRANSPORT_OR_JSON_FAILED"),
    (Response({"access_token": "PRIVATE_TOKEN", "expires_in": False}), "AUTH_RESPONSE_INVALID")])
def test_safe_failure_does_not_expose_raw_body(response, code):
    client = ReadOnlySession("toss", CREDS, sender=lambda *a, **k: response)
    with pytest.raises(BrokerReadError, match=code) as error:
        client.call("/api/v1/accounts", {})
    assert "PRIVATE" not in str(error.value) and response.closed


def test_budget_and_response_size_are_bounded(monkeypatch):
    sender, calls, _ = fake()
    client = ReadOnlySession("toss", CREDS, sender=sender, max_calls=1)
    with pytest.raises(BrokerReadError, match="BUDGET_EXHAUSTED"):
        client.call("/api/v1/accounts", {})
    assert len(calls) == 1
    monkeypatch.setattr("broker_readonly_transport.MAX_BYTES", 100)
    client = ReadOnlySession("toss", CREDS, sender=lambda *a, **k: Response(raw=b"x" * 101))
    with pytest.raises(BrokerReadError, match="RESPONSE_SIZE"):
        client.call("/api/v1/accounts", {})


def test_closed_session_and_secret_validation_fail_safely():
    sender, calls, _ = fake()
    client = ReadOnlySession("toss", CREDS, sender=sender)
    client.close()
    with pytest.raises(BrokerReadError, match="SESSION_CLOSED"):
        client.call("/api/v1/accounts", {})
    assert calls == []
    with pytest.raises(BrokerReadError, match="CREDENTIAL_FORMAT") as error:
        ReadOnlySession("toss", {"client_id": "PRIVATE\nKEY", "client_secret": "secret"})
    assert "PRIVATE" not in str(error.value)


def test_provider_error_only_exposes_allowlisted_code():
    for body, suffix in [({"error": "ip-not-allowed", "message": "PRIVATE_SECRET"}, "_ip-not-allowed"),
                         ({"rsp_cd": "PRIVATE_SECRET", "rsp_msg": "PRIVATE_TOKEN"}, "")]:
        client = ReadOnlySession("toss", CREDS, sender=lambda *a, **k: Response(body, status=403))
        with pytest.raises(BrokerReadError) as error:
            client.call("/api/v1/accounts", {})
        assert str(error.value) == "BROKER_HTTP_403" + suffix


def test_pacing_and_default_aggregate_caps():
    now, waits = [0.], []
    sender, calls, _ = fake()
    def sleep(seconds):
        waits.append(seconds)
        now[0] += seconds
    client = ReadOnlySession("toss", CREDS, sender=sender, clock=lambda: now[0], sleep=sleep)
    client.call("/api/v1/accounts", {})
    client.call("/api/v1/holdings", {}, headers={"X-Tossinvest-Account": "1"})
    assert waits == pytest.approx([.3, 1.05])
    assert client._max_calls == 20 and client._max_total_bytes == 4_000_000


def test_failed_auth_does_not_reissue_token_for_each_resource():
    calls = []
    def sender(*args, **kwargs):
        calls.append(args)
        return Response({"error": "invalid_client", "message": "PRIVATE_SECRET"}, status=401)
    client = ReadOnlySession("meritz", CREDS, sender=sender)
    for path in ("/accounts/v1/me/valuation", "/accounts/v1/me/overseas/holdings", "/accounts/v1/me/overseas/currencies"):
        with pytest.raises(BrokerReadError, match="HTTP_401_invalid_client"):
            client.call(path, {})
    assert len(calls) == 1


def test_scheduled_retry_waits_once_for_confirmed_connection_failure():
    now = [0.]
    calls = []

    def sender(method, url, **kwargs):
        calls.append((method, now[0]))
        if len(calls) == 1:
            raise ConnectTimeout("PRIVATE")
        return Response({"access_token": "PRIVATE_TOKEN", "expires_in": 3600} if method == "POST" else {})

    def sleep(seconds):
        now[0] += seconds

    session = ReadOnlySession("toss", CREDS, sender=sender, clock=lambda: now[0], sleep=sleep, retry_connect=True)
    session.call("/api/v1/accounts", {})
    assert calls == [("POST", 0.), ("POST", 3.), ("GET", 3.3)]


@pytest.mark.parametrize("failure", [ConnectionError("ambiguous dispatch"), Response(status=403), Response(status=429)])
def test_scheduled_retry_does_not_repeat_auth_denials_or_uncertain_transmission(failure):
    calls = []

    def sender(method, url, **kwargs):
        calls.append(method)
        if isinstance(failure, Exception):
            raise failure
        return failure

    session = ReadOnlySession("toss", CREDS, sender=sender, retry_connect=True)
    with pytest.raises(BrokerReadError):
        session.call("/api/v1/accounts", {})
    assert calls == ["POST"]
