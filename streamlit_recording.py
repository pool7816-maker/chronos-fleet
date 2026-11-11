"""Explicit-click HTTPS client. Never grants a local writer channel or opens SQLite.

Tailscale Serve supplies identity; this client never manufactures identity headers.
Only unresolved requests and their outcomes are kept in protected local data storage.
Import/construction/ordinary Streamlit reruns perform no network or journal writes.
"""
from contextlib import contextmanager
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import time
from urllib.parse import urlencode, urlsplit
import uuid


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


class RecordingError(RuntimeError):
    def __init__(self, code, message="기록 연결 상태를 확인하세요."):
        self.code = code
        super().__init__(message)


def require_local_ui(address, headers, *, cors=True, xsrf=True):
    """A node-identity bridge is only available to the local, CSRF-protected UI.

    Do not use st.context.ip_address: Streamlit documents it as spoofable.
    The effective listener setting and WebSocket Host/Origin must all be local.
    """
    try:
        if not ipaddress.ip_address(address).is_loopback or cors is not True or xsrf is not True:
            raise ValueError()
        host = headers.get("Host", "")
        origin = urlsplit(headers.get("Origin", ""))
        parsed_host = urlsplit("http://" + host)
        if (not parsed_host.hostname or parsed_host.username or parsed_host.password
                or parsed_host.hostname not in {"localhost", "127.0.0.1", "::1"}
                or origin.scheme not in {"http", "https"} or origin.netloc != host
                or origin.path or origin.query or origin.fragment
                or any(headers.get(key) for key in ("Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "Tailscale-User-Login"))):
            raise ValueError()
    except (TypeError, ValueError):
        raise RecordingError("LOCAL_UI_REQUIRED", "이 기록 기능은 본인 PC의 localhost 화면과 기본 접속 보호 설정에서 사용하세요.") from None


class HTTPSAPI:
    def __init__(self, origin, *, expected_config_sha256=None):
        from platform_api import AccessPolicy
        AccessPolicy("local-client", origin)
        if not urlsplit(origin).hostname.endswith(".ts.net"):
            raise RecordingError("CONFIGURATION_REQUIRED")
        self.origin = origin
        self.expected_config_sha256 = expected_config_sha256

    def __call__(self, path, body=None):
        if self.expected_config_sha256 is not None:
            health = self._request("/api/v1/health")
            runtime = health.get("runtime")
            if (health.get("service") != "chronos.platform.api.v1" or not isinstance(runtime, dict)
                    or runtime.get("contract") != "chronos.server_instance.v1"
                    or runtime.get("config_sha256") != self.expected_config_sha256):
                raise RecordingError("SERVER_BINDING_MISMATCH", "실행 중인 기록 서버의 원장·설정이 이 설치와 다릅니다. 새 저장 전에 확인하세요.")
        return self._request(path, body)

    def _request(self, path, body=None):
        import requests
        if not path.startswith("/api/v1/") or ".." in path or "#" in path or "\\" in path:
            raise RecordingError("INVALID_PATH")
        headers = {"Accept": "application/json", "Cache-Control": "no-store"}
        if body is not None:
            headers.update({"Origin": self.origin, "Content-Type": "application/json", "X-Chronos-Confirm": "record"})
        try:
            deadline = time.monotonic() + 20
            with requests.Session() as session:
                # No inherited proxies, netrc credentials, redirect or TLS bypass.
                session.trust_env = False
                with session.request("GET" if body is None else "POST", self.origin + path,
                                     headers=headers, data=None if body is None else canonical(body).encode("utf-8"),
                                     timeout=(3, 20), allow_redirects=False, verify=True, stream=True) as response:
                    raw = bytearray()
                    for block in response.iter_content(16384):
                        raw.extend(block)
                        if len(raw) > 1048576 or time.monotonic() > deadline:
                            raise RecordingError("INVALID_RESPONSE")
                    value = json.loads(raw)
                    if response.status_code != 200:
                        code = value.get("code") if isinstance(value, dict) else None
                        allowed = DEFINITE_FAILURES | {"RECEIPT_NOT_FOUND", "REQUEST_ID_REUSED", "RECEIPT_INTEGRITY"}
                        raise RecordingError(code if code in allowed else "CONNECTION_UNCERTAIN",
                                             ERROR_MESSAGES.get(code, "응답을 확정할 수 없습니다. 같은 요청의 저장 확인서를 조회하세요."))
                    if not isinstance(value, dict):
                        raise RecordingError("INVALID_RESPONSE")
                    return value
        except RecordingError:
            raise
        except (requests.RequestException, ValueError, TypeError, OverflowError):
            # Never expose raw HTTP exceptions, identity, URL or response bodies.
            raise RecordingError("CONNECTION_UNCERTAIN", "연결 응답을 확인할 수 없습니다. 미확인 요청을 먼저 조회하세요.") from None


DEFINITE_FAILURES = frozenset({"INVALID_COMMAND", "INVALID_RECORD", "STALE_TARGET", "TARGET_NOT_FOUND", "STALE_RECORD_STATE",
    "WRITES_DISABLED", "UNAUTHORIZED", "WRITE_ORIGIN_REQUIRED", "OPTIONAL_MIGRATION_REQUIRED", "INVALID_JSON",
    "REQUEST_TOO_LARGE", "REQUEST_TIMEOUT", "BACKUP_NOT_READY", "BROKER_IMPORT_NOT_ENABLED",
    "BROKER_DAY_NOT_ENROLLED", "BROKER_DAY_UNVERIFIED", "BROKER_DAY_ALREADY_RECORDED",
    "BROKER_TRADE_UNVERIFIED", "BROKER_TRADE_STALE_REVIEW"})
STALE_FAILURES = frozenset({"STALE_TARGET", "TARGET_NOT_FOUND", "STALE_RECORD_STATE", "BROKER_TRADE_STALE_REVIEW"})
ERROR_MESSAGES = {
    "BROKER_TRADE_UNVERIFIED": "검토 등록된 메리츠 결제·USD 차감·RP 근거가 필요합니다.",
    "BROKER_TRADE_STALE_REVIEW": "결제 근거 또는 원장이 변경됐습니다. 미리보기부터 다시 확인하세요.",
    "BROKER_IMPORT_NOT_ENABLED": "토스 배당 원장 연결 설정이 아직 준비되지 않았습니다.",
    "BROKER_DAY_NOT_ENROLLED": "검토 범위에 포함된 결제일을 선택하세요.",
    "BROKER_DAY_UNVERIFIED": "배당 원천이 달라졌거나 확인되지 않았습니다. 미리보기부터 확인하세요.",
    "BROKER_DAY_ALREADY_RECORDED": "이 결제일은 이미 반영했습니다. 기존 확인서를 조회하세요.",
    "UNAUTHORIZED": "본인 Tailscale 접속 인증을 확인하세요.",
    "WRITE_ORIGIN_REQUIRED": "본인 앱의 기록 연결 설정을 확인하세요.",
    "WRITES_DISABLED": "공통 기록 서버의 금융 저장이 비활성 상태입니다.",
    "BACKUP_NOT_READY": "최근 클라우드 백업 확인이 없어 새 저장이 차단됐습니다.",
    "STALE_TARGET": "선택한 거래가 바뀌었습니다. 다시 조회하고 확인하세요.",
    "STALE_RECORD_STATE": "원장이 바뀌었습니다. 다시 미리보기하고 확인하세요.",
    "INVALID_COMMAND": "입력값과 연결 현금의 정합성을 확인하세요.",
    "RECEIPT_NOT_FOUND": "아직 저장 확인서가 없습니다. 원래 요청을 유지한 채 재확인하거나 같은 요청으로 재전송하세요.",
}


class Journal:
    """Append-only request/outcome files; a cross-session lock serializes staging.

    Parent is the existing protected operating data directory. No auth or account
    snapshots are stored. A damaged/foreign/pending journal blocks new saves.
    """
    def __init__(self, directory, binding):
        self.directory, self.binding = Path(directory), binding

    @contextmanager
    def _lock(self):
        if self.directory.resolve() != self.directory.absolute():
            raise RecordingError("JOURNAL_INTEGRITY")
        self.directory.mkdir(exist_ok=True, mode=0o700)
        lock = self.directory / ".recording.lock"
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise RecordingError("JOURNAL_BUSY", "다른 기록 처리 또는 중단된 잠금이 있습니다. 새 저장 전에 확인하세요.") from None
        try:
            os.close(fd)
            yield
        finally:
            lock.unlink()  # Only our ephemeral lock; evidence files are never removed.

    def _read(self, path):
        if path.resolve() != path.absolute() or path.stat().st_size > 524288:
            raise RecordingError("JOURNAL_INTEGRITY")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                raise ValueError()
            return value
        except (ValueError, UnicodeError):
            raise RecordingError("JOURNAL_INTEGRITY") from None

    @staticmethod
    def _write(path, value):
        with path.open("x", encoding="utf-8") as handle:
            handle.write(canonical(value))
            handle.flush()
            os.fsync(handle.fileno())

    def pending(self):
        if not self.directory.exists():
            return None
        if self.directory.resolve() != self.directory.absolute():
            raise RecordingError("JOURNAL_INTEGRITY")
        found = []
        for index, path in enumerate(self.directory.glob("*.request.json")):
            if index >= 2000:
                raise RecordingError("JOURNAL_REVIEW_REQUIRED")
            value = self._read(path)
            request = value.get("request", {})
            try:
                if not isinstance(request, dict) or not isinstance(request.get("request_id"), str):
                    raise ValueError()
                request_id = str(uuid.UUID(request["request_id"]))
                valid = (value["binding"] == self.binding and value["sha256"] == digest(request)
                         and path.name == request_id + ".request.json")
            except (ValueError, KeyError, TypeError):
                valid = False
            if not valid:
                raise RecordingError("JOURNAL_INTEGRITY")
            outcome = self.directory / (request_id + ".outcome.json")
            if outcome.exists():
                result = self._read(outcome)
                if (result.get("request_sha256") != value["sha256"] or not isinstance(result.get("status"), str)
                        or result["status"] not in {"saved", "rejected"}):
                    raise RecordingError("JOURNAL_INTEGRITY")
                if result["status"] == "saved":
                    receipt = result.get("receipt", {})
                    if (not isinstance(receipt, dict) or receipt.get("saved") is not True or receipt.get("request_id") != request_id
                            or receipt.get("request_sha256") != value["sha256"]
                            or canonical(receipt.get("request")) != canonical(request)):
                        raise RecordingError("JOURNAL_INTEGRITY")
            else:
                found.append(request)
        if len(found) > 1:
            raise RecordingError("JOURNAL_INTEGRITY")
        return found[0] if found else None

    def stage(self, request):
        with self._lock():
            if self.pending() is not None:
                raise RecordingError("PENDING_REQUEST", "미확인 요청의 저장 확인서를 먼저 조회하세요.")
            self._write(self.directory / (request["request_id"] + ".request.json"),
                        {"binding": self.binding, "sha256": digest(request), "request": request})

    def finish(self, request, status, **details):
        with self._lock():
            # Another tab may have recovered this exact request in the meantime.
            path = self.directory / (request["request_id"] + ".outcome.json")
            value = {"request_sha256": digest(request), "status": status, **details}
            if path.exists():
                previous = self._read(path)
                if previous["request_sha256"] != value["request_sha256"] or previous["status"] != status:
                    raise RecordingError("JOURNAL_INTEGRITY")
                return
            self._write(path, value)


class RecordingClient:
    def __init__(self, transport, journal):
        self.transport, self.journal = transport, journal

    @classmethod
    def installed(cls):
        import host_config
        import server_runtime
        try:
            host = host_config.load()
            server = server_runtime.load()
            if (not host or host["schema_version"] != 3 or host["host_role"] != "PRIMARY"
                    or host["write_policy"] != "API_ONLY" or server["schema_version"] != 2
                    or host["writer_host"].casefold() != socket.gethostname().casefold()
                    or Path(host["db_path"]).resolve() != Path(server["db_path"]).resolve()
                    or os.environ.get("CHRONOS_FORCE_READ_ONLY", "").lower() in {"1", "true", "yes", "on"}):
                raise ValueError()
            binding = digest({"origin": server["origin"], "owner": server["owner_login"],
                              "db_path": str(Path(host["db_path"]).resolve())})
            config_hash = hashlib.sha256(json.dumps(server, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            return cls(HTTPSAPI(server["origin"], expected_config_sha256=config_hash),
                       Journal(Path(host["db_path"]).parent / "streamlit-recording", binding))
        except (OSError, ValueError, KeyError, RuntimeError):
            raise RecordingError("CONFIGURATION_REQUIRED", "이 설치의 공통 기록 서버·원장 연결을 확인하세요.") from None

    def preview(self, command, body, target, *, context=None):
        if self.journal.pending() is not None:
            raise RecordingError("PENDING_REQUEST", "미확인 요청을 먼저 조회하세요.")
        state = context if context is not None else self.target(target)
        if state.get("_client_binding") != self.journal.binding:
            raise RecordingError("PREVIEW_BINDING_MISMATCH", "설치의 기록 연결이 바뀌었습니다. 대상을 다시 조회하고 확인하세요.")
        if state.get("target") != target:
            raise RecordingError("TARGET_MISMATCH")
        request = {"command": command, "body": body, "target": target,
                   "expected_state_token": state["record_state"]["state_token"],
                   "expected_target_sha256": None if target == {"kind": "NEW"} else state["target_sha256"]}
        result = self.transport("/api/v1/command-preview", request)
        if canonical(result.get("request")) != canonical(request):
            raise RecordingError("PREVIEW_MISMATCH")
        return {**result, "_client_binding": self.journal.binding}

    def target(self, target):
        return {**self.transport("/api/v1/manage/target?" + urlencode(target)), "_client_binding": self.journal.binding}

    def preview_broker_trade(self, command, body, target, *, context=None):
        state = self.target(target) if context is None else context
        first = self.preview(command, body, target, context=state)
        after = first.get("after")
        review_sha = after.get("review_sha256") if isinstance(after, dict) else None
        if not isinstance(review_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", review_sha):
            raise RecordingError("PREVIEW_MISMATCH")
        bound = {**body, "expected_review_sha256": review_sha}
        return self.preview(command, bound, target, context=state)

    def preview_broker_dividend_day(self, body, target, *, context=None):
        from platform_broker_dividends import COMMAND

        state = self.target(target) if context is None else context
        draft = self.preview(COMMAND, body, target, context=state)
        after = draft.get("after")
        review_sha = after.get("review_sha256") if isinstance(after, dict) else None
        if not isinstance(review_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", review_sha):
            raise RecordingError("PREVIEW_MISMATCH")
        return self.preview(COMMAND, {**body, "expected_review_sha256": review_sha}, target, context=state)

    def preview_trade(self, body):
        if self.journal.pending() is not None:
            raise RecordingError("PENDING_REQUEST", "미확인 요청을 먼저 조회하세요.")
        state = self.target({"kind": "NEW"})
        request = {"operation": "TRADE", "body": body, "expected_state_token": state["record_state"]["state_token"]}
        result = self.transport("/api/v1/record-preview", request)
        if canonical(result.get("request")) != canonical(request):
            raise RecordingError("PREVIEW_MISMATCH")
        return {**result, "_client_binding": self.journal.binding}

    def submit(self, preview):
        if preview.get("_client_binding") != self.journal.binding:
            raise RecordingError("PREVIEW_BINDING_MISMATCH", "설치의 기록 연결이 바뀌었습니다. 미리보기부터 다시 확인하세요.")
        request = {**preview["request"], "request_id": str(uuid.uuid4()), "confirmed": True}
        if "command" in request:
            request["contract_version"] = 1
        self.journal.stage(request)  # Must survive response loss before any financial POST.
        return self._send(request, uncertain=False)

    def _complete(self, request, receipt):
        if (not isinstance(receipt, dict) or receipt.get("saved") is not True or receipt.get("request_id") != request["request_id"]
                or canonical(receipt.get("request")) != canonical(request)
                or receipt.get("request_sha256") != digest(request)):
            raise RecordingError("RECEIPT_MISMATCH", "저장 확인서가 원래 입력과 다릅니다. 새 저장 전에 확인하세요.")
        journal_warning = False
        try:
            self.journal.finish(request, "saved", receipt=receipt)
        except (OSError, RecordingError):
            # Receipt proves the financial save even if local outcome storage failed.
            journal_warning = True
        try:
            effect = self.transport("/api/v1/receipts/" + request["request_id"] + "/effects")
            if (not isinstance(effect, dict) or effect.get("request_id") != request["request_id"]
                    or not isinstance(effect.get("status"), str) or effect["status"] not in {"pending", "partial", "complete"}):
                raise RecordingError("EFFECT_MISMATCH")
        except RecordingError:
            effect = {"status": "partial", "reason": "EFFECT_STATUS_UNAVAILABLE"}
        return {"receipt": receipt, "refresh": effect, "journal_warning": journal_warning}

    def _send(self, request, *, uncertain):
        try:
            result = self.transport("/api/v1/commands" if "command" in request else "/api/v1/records", request)
            return self._complete(request, result.get("receipt", {}))
        except RecordingError as exc:
            if (not uncertain and exc.code in DEFINITE_FAILURES) or exc.code in STALE_FAILURES:
                self.journal.finish(request, "rejected", code=exc.code)
            raise

    def recover(self, *, resend=False, expected_request=None):
        request = self.journal.pending()
        if request is None:
            raise RecordingError("NO_PENDING", "미확인 요청이 없습니다.")
        if expected_request is not None and canonical(request) != canonical(expected_request):
            raise RecordingError("PENDING_CHANGED", "다른 탭에서 미확인 요청이 바뀌었습니다. 다시 조회하고 원래 내용을 확인하세요.")
        if resend:
            return self._send(request, uncertain=True)
        receipt = self.transport("/api/v1/receipts/" + request["request_id"])
        return self._complete(request, receipt)
