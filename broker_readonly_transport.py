"""Explicit one-shot broker reads. No DB, import-time IO, orders or redirects."""
from datetime import datetime, timezone
import hashlib
import json
import re
import time
import uuid

import requests
from urllib3.exceptions import MaxRetryError, NewConnectionError

BASES = {"meritz": "https://openapi.imeritz.com:9443", "toss": "https://openapi.tossinvest.com"}
READ_PATHS = {
    "meritz": {
        "/accounts/v1/me/valuation": frozenset(),
        "/accounts/v1/me/overseas/holdings": frozenset(("tr_cont", "tr_cont_key")),
        "/accounts/v1/me/overseas/currencies": frozenset(),
        "/trading/v1/overseas/orders/history": frozenset(("oder_sta_date", "oder_fin_date", "cntg_cls_code", "seln_byov_clcd", "tr_cont", "tr_cont_key")),
        "/trading/v1/overseas/orders/detail": frozenset(("oder_sta_date", "oder_no")),
        "/accounts/v1/me/transactions": frozenset(("from", "to", "sort", "tr_cont", "tr_cont_key")),
        "/forex/v1/exchanges/history": frozenset(("iqry_sta_date", "iqry_fin_date", "tr_cont", "tr_cont_key")),
    },
    "toss": {
        "/api/v1/accounts": frozenset(),
        "/api/v1/holdings": frozenset(),
        "/api/v1/buying-power": frozenset(("currency",)),
        "/api/v1/transactions": frozenset(("from", "to", "limit", "cursor", "transactionTypes")),
        "/api/v1/orders": frozenset(("status", "symbol", "from", "to", "limit", "cursor")),
    },
}
RESPONSE_HEADERS = frozenset(("content-type", "tr_cont", "tr_cont_key", "x-ratelimit-remaining",
                              "ratelimit-remaining", "retry-after"))
MAX_BYTES = 4_000_000
# Fixed public provider codes only. Provider messages and unknown values never
# become exceptions, console output or a persisted authentication response.
SAFE_ERROR_CODES = frozenset(("EGW00103", "EGW00121", "EGW00123", "EGW00133", "EGW00200",
    "IGW50024", "invalid_client", "invalid_request", "unauthorized_client", "invalid_scope",
    "ip-not-allowed", "IP_NOT_ALLOWED", "UNAUTHORIZED", "FORBIDDEN", "TOO_MANY_REQUESTS"))
_TOKEN_EXPIRED_CODES = frozenset(("EGW00121", "EGW00123"))
_TRANSIENT_GET_STATUSES = frozenset((502, 503, 504))
_CONNECT_TIMEOUT_SECONDS = 5.0
_READ_TIMEOUT_SECONDS = 12.0


class BrokerReadError(ValueError):
    """Only source-owned fixed codes. Never wrap a provider body or exception."""


def _credential(value):
    if (not isinstance(value, dict) or set(value) != {"client_id", "client_secret"}
            or any(not isinstance(item, str) or not 1 <= len(item) <= 4096
                   or not re.fullmatch(r"[\x21-\x7e]+", item) for item in value.values())):
        raise BrokerReadError("BROKER_CREDENTIAL_FORMAT")
    return dict(value)


class ReadOnlySession:
    """Token lives in this process only. Shared across its reads, never printed.

    This enforces client paths, not broker-side key scopes. A future unattended
    worker needs its own reviewed single token manager and credential recovery.
    """
    def __init__(self, provider, credential, *, sender=None, clock=time.monotonic, sleep=time.sleep,
                 max_seconds=120.0, max_calls=20, max_total_bytes=4_000_000, mac=None, retry_connect=False):
        if provider not in BASES:
            raise BrokerReadError("BROKER_PROVIDER")
        if (not 0 < max_seconds <= 180 or type(max_calls) is not int or not 1 <= max_calls <= 50
                or type(max_total_bytes) is not int or not MAX_BYTES <= max_total_bytes <= 16_000_000
                or type(retry_connect) is not bool):
            raise BrokerReadError("BROKER_BUDGET")
        self.provider = provider
        self._credential = _credential(credential)
        self._clock, self._deadline = clock, clock() + max_seconds
        self._sleep, self._next_request = sleep, 0.
        self._retry_connect = retry_connect
        self._max_calls, self._calls = max_calls, 0
        self._max_total_bytes, self._total_bytes = max_total_bytes, 0
        self._token, self._token_until = None, 0.
        self._token_refreshed = False
        self._auth_error = None
        self._session = None
        if sender is None:
            self._session = requests.Session()
            self._session.trust_env = False
            sender = self._session.request
        self._sender = sender
        self._mac = mac if mac is not None else f"{uuid.getnode():012X}"
        if not isinstance(self._mac, str) or not re.fullmatch(r"[0-9A-F]{12}", self._mac):
            self.close()
            raise BrokerReadError("BROKER_MAC_FORMAT")

    def __repr__(self):
        return f"<ReadOnlySession provider={self.provider!r} calls={self._calls}>"

    @property
    def auth_error(self):
        return self._auth_error

    def close(self):
        if self._session is not None:
            self._session.close()
        self._token = None
        self._credential = {}

    def _can_retry(self, delay=3.):
        return (self._retry_connect and self._calls < self._max_calls
                and self._clock() + delay < self._deadline)

    def _request(self, method, path, *, headers, params, data):
        try:
            return self._connect(method, path, headers=headers, params=params, data=data)
        except requests.exceptions.ReadTimeout:
            if method != "GET" or not self._can_retry(3.):
                raise
            self._next_request = max(self._next_request, self._clock() + 3.)
            return self._connect(method, path, headers=headers, params=params, data=data)
        except requests.exceptions.ConnectionError as error:
            reason = error.args[0] if error.args else None
            before_send = (isinstance(error, requests.exceptions.ConnectTimeout)
                           or isinstance(reason, MaxRetryError) and isinstance(reason.reason, NewConnectionError))
            if not before_send or not self._can_retry(3.):
                raise
            self._next_request = max(self._next_request, self._clock() + 3.)
            return self._connect(method, path, headers=headers, params=params, data=data)

    def _connect(self, method, path, *, headers, params, data):
        wait = self._next_request - self._clock()
        if wait > 0:
            if self._clock() + wait >= self._deadline:
                raise BrokerReadError("BROKER_BUDGET_EXHAUSTED")
            self._sleep(wait)
        remaining = self._deadline - self._clock()
        if remaining <= 0 or self._calls >= self._max_calls:
            raise BrokerReadError("BROKER_BUDGET_EXHAUSTED")
        self._calls += 1
        # Conservative one-shot pacing. ACCOUNT is the strictest Toss group.
        self._next_request = self._clock() + (1.05 if self.provider == "toss" and path == "/api/v1/accounts" else .3)
        return self._sender(method, BASES[self.provider] + path, headers=headers,
            params=params, data=data,
            timeout=(min(_CONNECT_TIMEOUT_SECONDS, remaining), min(_READ_TIMEOUT_SECONDS, remaining)),
            allow_redirects=False, verify=True, stream=True)

    def _send(self, method, path, *, headers, params=None, data=None, _retried_status=False):
        response = None
        try:
            response = self._request(method, path, headers=headers, params=params, data=data)
            status = response.status_code
            if 300 <= status < 400:
                raise BrokerReadError("BROKER_REDIRECT_REFUSED")
            if method == "GET" and status in _TRANSIENT_GET_STATUSES and not _retried_status and self._can_retry(3.):
                response.close()
                response = None
                self._next_request = max(self._next_request, self._clock() + 3.)
                return self._send(method, path, headers=headers, params=params, data=data, _retried_status=True)
            pieces, size = [], 0
            for piece in response.iter_content(chunk_size=65536):
                if self._clock() >= self._deadline:
                    raise BrokerReadError("BROKER_BUDGET_EXHAUSTED")
                size += len(piece)
                self._total_bytes += len(piece)
                if size > MAX_BYTES or self._total_bytes > self._max_total_bytes:
                    raise BrokerReadError("BROKER_RESPONSE_SIZE")
                pieces.append(piece)
            raw = b"".join(pieces)
            if status != 200:
                code = None
                try:
                    error_body = json.loads(raw.decode("utf-8-sig"))
                    if isinstance(error_body, dict):
                        for name in ("error", "code", "rsp_cd"):
                            value = error_body.get(name)
                            if isinstance(value, str) and value in SAFE_ERROR_CODES:
                                code = value
                                break
                except (ValueError, UnicodeError):
                    pass
                raise BrokerReadError("BROKER_HTTP_" + str(status) + ("_" + code if code else ""))
            decoded = json.loads(raw.decode("utf-8-sig"))
            if not isinstance(decoded, dict):
                raise BrokerReadError("BROKER_RESPONSE_SHAPE")
            clean_headers = {k.lower(): v for k, v in response.headers.items() if k.lower() in RESPONSE_HEADERS}
            return {"data": decoded, "headers": clean_headers, "http_status": 200,
                    "read_at": datetime.now(timezone.utc).isoformat(),
                    "raw_body_utf8": raw.decode("utf-8"), "source_sha256": hashlib.sha256(raw).hexdigest()}
        except BrokerReadError:
            raise
        except requests.exceptions.ConnectTimeout:
            raise BrokerReadError("BROKER_CONNECT_TIMEOUT") from None
        except requests.exceptions.ReadTimeout:
            raise BrokerReadError("BROKER_READ_TIMEOUT") from None
        except requests.exceptions.SSLError:
            raise BrokerReadError("BROKER_TLS_FAILED") from None
        except requests.exceptions.ConnectionError:
            raise BrokerReadError("BROKER_CONNECTION_FAILED") from None
        except Exception:
            raise BrokerReadError("BROKER_TRANSPORT_OR_JSON_FAILED") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass

    def _access_token(self):
        if self._auth_error is not None:
            raise BrokerReadError(self._auth_error)
        if self._token is not None and self._clock() < self._token_until:
            return self._token
        if not self._credential:
            raise BrokerReadError("BROKER_SESSION_CLOSED")
        form = {"grant_type": "client_credentials", **self._credential}
        if self.provider == "meritz":
            form["scope"] = "login"
        try:
            result = self._send("POST", "/oauth2/token", headers={"Content-Type": "application/x-www-form-urlencoded"}, data=form)
        except BrokerReadError as error:
            # A failed credential/IP check ends authentication for this run.
            # Separate resource readers must not blindly issue the token again.
            self._auth_error = str(error)
            raise
        body = result["data"]
        token, expiry = body.get("access_token"), body.get("expires_in")
        try:
            valid_expiry = not isinstance(expiry, bool) and 0 < int(expiry) <= 31_536_000
        except (TypeError, ValueError, OverflowError):
            valid_expiry = False
        if (not isinstance(token, str) or not 1 <= len(token) <= 32768
                or not re.fullmatch(r"[\x21-\x7e]+", token) or not valid_expiry):
            self._auth_error = "BROKER_AUTH_RESPONSE_INVALID"
            raise BrokerReadError("BROKER_AUTH_RESPONSE_INVALID")
        self._token, self._token_until = token, self._clock() + max(0, int(expiry) - 30)
        return token

    def call(self, path, params, *, headers=None):
        # Validate everything before any token request. No arbitrary URLs,
        # order paths, query-supplied credentials or caller Authorization.
        allowed = READ_PATHS[self.provider]
        if not isinstance(path, str) or path not in allowed:
            raise BrokerReadError("BROKER_NON_READ_PATH_REFUSED")
        if (not isinstance(params, dict) or set(params) - allowed[path]
                or any(not isinstance(v, (str, int)) or isinstance(v, bool) or len(str(v)) > 4096
                       or any(ord(c) < 32 for c in str(v)) for v in params.values())):
            raise BrokerReadError("BROKER_QUERY_REFUSED")
        extra = dict(headers or {})
        if (self.provider == "meritz" and extra) or (self.provider == "toss" and
                (set(extra) - {"X-Tossinvest-Account"} or any(not isinstance(v, str)
                 or not re.fullmatch(r"0|[1-9][0-9]{0,18}", v) for v in extra.values()))):
            raise BrokerReadError("BROKER_HEADER_REFUSED")
        if self.provider == "toss" and path != "/api/v1/accounts" and "X-Tossinvest-Account" not in extra:
            raise BrokerReadError("BROKER_ACCOUNT_SELECTION_REQUIRED")
        token = self._access_token()
        outbound = {"Authorization": "Bearer " + token, **extra}
        if self.provider == "meritz":
            outbound["mac_address"] = self._mac
        try:
            return self._send("GET", path, headers=outbound, params=dict(params))
        except BrokerReadError as error:
            code = str(error)
            expired_token = (
                any(code.endswith("_" + item) for item in _TOKEN_EXPIRED_CODES)
                or (self.provider == "toss" and code in ("BROKER_HTTP_401", "BROKER_HTTP_401_UNAUTHORIZED"))
            )
            if (not expired_token or self._token_refreshed or self._auth_error is not None
                    or self._calls + 2 > self._max_calls or self._clock() + 1. >= self._deadline):
                raise
            self._token_refreshed = True
            self._token, self._token_until = None, 0.
            token = self._access_token()
            outbound = {"Authorization": "Bearer " + token, **extra}
            if self.provider == "meritz":
                outbound["mac_address"] = self._mac
            return self._send("GET", path, headers=outbound, params=dict(params))
