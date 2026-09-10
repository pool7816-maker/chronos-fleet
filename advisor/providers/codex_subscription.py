"""저장된 ChatGPT 로그인을 쓰는 Codex 비대화형 ASK adapter.

인증 파일을 직접 읽지 않고 공식 ``codex exec`` 경로만 사용한다. ASK 호출은
빈 임시 폴더, read-only sandbox, ephemeral session, 사용자 설정·rules 제외로
실행한다. 모델이 셸·파일·MCP·웹 도구를 호출하면 응답을 폐기한다.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Callable, Mapping, Sequence

from advisor.contracts import (
    AdvisorRequest,
    AdvisorResponse,
    AuthMode,
    ProviderCapabilities,
    ProviderHealth,
    ProviderStatus,
    canonical_json,
    validate_decision_packet,
)
from advisor.context_envelope import (
    ContextEnvelopeError,
    validate_context_envelope,
)
from advisor.errors import (
    AdvisorErrorCode,
    AdvisorRuntimeError,
    classify_process_failure,
)
from advisor.evaluation import (
    evaluate_structured_response,
)
from advisor.model_policy import (
    CODEX_REASONING_DEFAULT,
    CODEX_SUBSCRIPTION_MODEL,
    validate_codex_model_policy,
)
from advisor.provider_projection import build_provider_payload


PROVIDER_ID = "codex_subscription"
MAX_STDOUT_CHARS = 2_000_000
MAX_STDERR_CHARS = 200_000
FORBIDDEN_ITEM_TYPES = {
    "command_execution",
    "file_change",
    "mcp_tool_call",
    "web_search",
    "computer_use",
    "dynamic_tool_call",
}
RESPONSE_FIELDS = ("explanation", "packet_id", "evidence_refs", "uncertainties")
_DETERMINISTIC_NUMBER_PATTERN = re.compile(
    r"(?:[$₩]\s*\d|\d[\d,.]*\s*(?:%|퍼센트|달러|원|"
    r"주(?!간|일|차|\s+(?:동안|간격))|USD|KRW))",
    re.IGNORECASE,
)
_PROFIT_ASSERTION_PATTERN = re.compile(r"(?:현재|지금).{0,12}(?:수익\s*중|수익권|이익\s*중)")
_AVERAGE_COST_ASSERTION_PATTERN = re.compile(
    r"(?:평단|평균\s*단가).{0,20}(?:올라|내려|낮아|높아|개선|악화)|"
    r"(?:추가\s*매수|물타기).{0,20}(?:평단|평균\s*단가)")
_CLAIM_CLAUSE_BOUNDARY = re.compile(
    r"[.!?;\n,]|하지만|그러나|다만|반면|그래도|지만|으나|는데|"
    r"(?<![다라])고\s+")
_EXPLICIT_CLAIM_UNCERTAINTY = re.compile(
    r"(?:다고|라고|다는|라는|인지(?:는)?|는지(?:는)?|"
    r"(?:여부|영향|방향|변화)(?:은|는|을|를)?)\s*"
    r"(?:아직\s*|현재\s*|명확히\s*|정확히\s*)*"
    r"(?:(?:(?:단정|확인|판단|주장|보장|말)할|알|볼)\s*수\s*"
    r"없(?:습니다|다|음)|(?:주장|판단)(?:은|을)\s*보류(?:합니다|한다|함))\s*$")
_CLAIM_UNCERTAINTY_LINK = re.compile(
    r"\s*(?:[이가은는을를도의]\s*)?"
    r"(?:(?:낮아|높아|올라|내려)(?:지|진|질|졌|가|간|갈|갔)|"
    r"낮춘|높인|오른|내린|(?:개선|악화)(?:된|되는|될)|"
    r"지|진|질|졌|가|간|갈|갔)?\s*")
ADVISOR_INSTRUCTION = """You are the optional explanation layer for the Chronos investment system.
Use only the supplied DecisionBrief, ContextEnvelope, and current question. Do not call tools,
run commands, read files, browse the web, or infer missing market data. The packet's
production authority, data gates, cash, deterministic execution plan, transition phase,
and active tactics are immutable. Copy packet_id exactly and include packet:<packet_id>
in evidence_refs. Other references must be existing decision_brief.<field.path> or
context_envelope.<field.path> paths in this payload, never invented paths or URLs.
Current market state, production policy and automatic-order authority must agree with
the supplied brief, including in uncertainties. Do not restate order quantities, fees, weights, tax values, or other
deterministic numbers; the local renderer owns those facts. Explain the meaning and tradeoffs
qualitatively. If tax_basis_evidence does not explicitly allow a claim, never assert that a
position is currently profitable or that an additional purchase raises/lowers average cost.
Report the evidence status as COMPLETE, PARTIAL, or UNAVAILABLE instead. Never promote the
destination policy or turn REVIEW_ONLY into an order.
Answer in Korean and conform exactly to the supplied JSON schema. If facts are missing,
put them in uncertainties instead of guessing."""


class CodexSubscriptionError(AdvisorRuntimeError):
    """구독형 Codex 실행이 안전하게 완료되지 못한 경우."""


def _candidate_binaries(env: Mapping[str, str] | None = None) -> list[Path]:
    values = dict(env or os.environ)
    candidates: list[Path] = []
    explicit = str(values.get("CHRONOS_CODEX_BIN") or "").strip()
    if explicit:
        candidates.append(Path(explicit))
    on_path = shutil.which("codex", path=values.get("PATH"))
    if on_path:
        candidates.append(Path(on_path))
    local_app_raw = str(values.get("LOCALAPPDATA") or "").strip()
    if local_app_raw:
        local_app = Path(local_app_raw)
        bundled = local_app / "OpenAI" / "Codex" / "bin"
        if bundled.is_dir():
            discovered = list(bundled.glob("*/codex.exe"))
            def _modified_at(path: Path) -> float:
                try:
                    return path.stat().st_mtime
                except OSError:
                    return 0.0
            candidates.extend(sorted(
                discovered,
                key=_modified_at,
                reverse=True,
            ))
    unique: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        try:
            key = str(candidate.resolve()) if candidate.exists() else str(candidate)
        except OSError:
            key = str(candidate)
        if key not in seen:
            seen.add(key)
            unique.append(candidate)
    return unique


def find_codex_binary(env: Mapping[str, str] | None = None) -> Path | None:
    for candidate in _candidate_binaries(env):
        if candidate.is_file():
            return candidate.resolve()
    return None


def _subscription_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    safe = dict(env or os.environ)
    for key in (
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "CHRONOS_DB_PATH",
    ):
        safe.pop(key, None)
    safe["NO_COLOR"] = "1"
    return safe


def _validate_structured(value: object) -> dict:
    if not isinstance(value, dict):
        raise CodexSubscriptionError(
            AdvisorErrorCode.OUTPUT_SCHEMA_CHANGED,
            technical_detail="Codex final response is not a JSON object",
        )
    missing = [field for field in RESPONSE_FIELDS if field not in value]
    if missing:
        raise CodexSubscriptionError(
            AdvisorErrorCode.OUTPUT_SCHEMA_CHANGED,
            technical_detail=(
                "Codex response schema fields missing: " + ", ".join(missing)
            ),
        )
    for field in RESPONSE_FIELDS[:2]:
        if not isinstance(value[field], str):
            raise CodexSubscriptionError(
                AdvisorErrorCode.OUTPUT_SCHEMA_CHANGED,
                technical_detail=f"Codex response field must be text: {field}",
            )
    for field in RESPONSE_FIELDS[2:]:
        if not isinstance(value[field], list) or not all(
            isinstance(item, str) for item in value[field]
        ):
            raise CodexSubscriptionError(
                AdvisorErrorCode.OUTPUT_SCHEMA_CHANGED,
                technical_detail=f"Codex response field must be text list: {field}",
            )
    if _DETERMINISTIC_NUMBER_PATTERN.search(value["explanation"]):
        raise CodexSubscriptionError(
            AdvisorErrorCode.FACT_MISMATCH,
            technical_detail=(
                "Codex qualitative explanation restated a deterministic numeric claim"
            ),
        )
    return value


def _has_unverified_assertion(text: str, pattern: re.Pattern) -> bool:
    """명시적인 판단 유보만 허용한다. 다른 절의 부정은 단정을 면제하지 않는다.

    일반적인 부정어/이중부정은 허용 목록이 아니다. 이 검사는 자연어 의미 전체의
    증명이 아니며, 인식하지 못하는 표현은 기존처럼 보수적으로 차단한다.
    """
    for clause in _CLAIM_CLAUSE_BOUNDARY.split(text):
        uncertainty = _EXPLICIT_CLAIM_UNCERTAINTY.search(clause)
        for claim in pattern.finditer(clause):
            # 허용 어미로 주장과 유보를 직접 연결한다. '세금이 정확하다고'처럼
            # 다른 주어/서술어의 유보를 문장 끝에서 발견해도 현재 주장을 면제하지 않는다.
            if (not uncertainty or uncertainty.start() < claim.end()
                    or not _CLAIM_UNCERTAINTY_LINK.fullmatch(
                        clause, claim.end(), uncertainty.start())
            ):
                return True
    return False


def _validate_tax_basis_language(value: Mapping[str, object], packet: Mapping) -> None:
    plan = dict((packet.get("execution") or {}).get("plan") or {})
    basis = dict(plan.get("tax_basis_evidence") or {})
    # 불확실성 항목도 화면에 표시되는 모델 문장이다. 그쪽으로 옮긴 단정 역시 검사한다.
    texts = [str(value.get("explanation") or ""), *(
        str(item) for item in value.get("uncertainties") or []
    )]
    if not basis.get("current_profit_claim_allowed") and any(
        _has_unverified_assertion(text, _PROFIT_ASSERTION_PATTERN) for text in texts
    ):
        raise CodexSubscriptionError(
            AdvisorErrorCode.FACT_MISMATCH,
            technical_detail="profit assertion prohibited by incomplete FIFO/broker evidence",
        )
    if not basis.get("average_cost_claim_allowed") and any(
        _has_unverified_assertion(text, _AVERAGE_COST_ASSERTION_PATTERN) for text in texts
    ):
        raise CodexSubscriptionError(
            AdvisorErrorCode.FACT_MISMATCH,
            technical_detail="average-cost assertion prohibited by incomplete broker evidence",
        )


def render_structured_response(
    value: Mapping[str, object], packet: Mapping | None = None,
) -> str:
    from analyzers.execution_planner import (
        resolve_effective_execution_state, resolve_execution_block_reason,
    )

    execution = dict((packet or {}).get("execution") or {})
    gate = dict(execution.get("production_gate") or {})
    plan = dict(execution.get("plan") or {})
    state, blocked = resolve_effective_execution_state(
        execution_state=execution.get("state"), production_gate=gate,
        plan_state=plan.get("state"), intent=execution.get("intent") or {},
        plan_present=bool(plan),
    )
    parts: list[str] = []
    if blocked:
        reason = resolve_execution_block_reason(
            effective_state=state, production_gate=gate, execution=execution, plan=plan)
        parts.append(
            "현재 주문 수량 계산은 보류 중입니다. 아래 설명은 실행 승인이 아닙니다."
            f"\n\n사유: {reason}")
    parts.append(str(value["explanation"]))
    refs = list(value.get("evidence_refs") or [])
    if refs:
        parts.append("**근거 식별자:** " + ", ".join(f"`{item}`" for item in refs))
    uncertainties = list(value.get("uncertainties") or [])
    if uncertainties:
        parts.append("**불확실성:**\n\n" + "\n".join(f"- {item}" for item in uncertainties))
    return "\n\n".join(parts)


def _parse_jsonl(stdout: str) -> tuple[dict, dict | None, str | None]:
    final_text: str | None = None
    usage: dict | None = None
    thread_id: str | None = None
    for raw_line in stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise CodexSubscriptionError(
                AdvisorErrorCode.CAPABILITY_CHANGED,
                technical_detail="Codex JSONL stream is malformed",
            ) from exc
        event_type = str(event.get("type") or "")
        if event_type == "thread.started":
            thread_id = str(event.get("thread_id") or "") or None
        if event_type in {"error", "turn.failed"}:
            raise CodexSubscriptionError(
                classify_process_failure(
                    str(event.get("message") or event.get("error") or event_type)
                ),
                technical_detail=str(
                    event.get("message") or event.get("error") or event_type
                ),
            )
        item = event.get("item") or {}
        item_type = str(item.get("type") or "")
        if item_type in FORBIDDEN_ITEM_TYPES:
            raise CodexSubscriptionError(
                AdvisorErrorCode.FORBIDDEN_ACTIVITY,
                technical_detail=(
                    f"Codex attempted forbidden tool activity: {item_type}"
                ),
            )
        if event_type == "item.completed" and item_type == "agent_message":
            final_text = str(item.get("text") or "").strip()
        if event_type == "turn.completed":
            usage = dict(event.get("usage") or {}) or None
    if not final_text:
        raise CodexSubscriptionError(
            AdvisorErrorCode.OUTPUT_SCHEMA_CHANGED,
            technical_detail="Codex completed without a final agent message",
        )
    try:
        structured = json.loads(final_text)
    except json.JSONDecodeError as exc:
        raise CodexSubscriptionError(
            AdvisorErrorCode.OUTPUT_SCHEMA_CHANGED,
            technical_detail="Codex final response is not valid JSON",
        ) from exc
    return _validate_structured(structured), usage, thread_id


def _timeout_progress(value: object) -> str:
    """타임아웃 직전 JSONL의 비민감 진행 상태만 남긴다."""
    if isinstance(value, bytes):
        text = value.decode("utf-8", errors="replace")
    else:
        text = str(value or "")
    event_types: list[str] = []
    item_types: list[str] = []
    thread_started = False
    for raw_line in text.splitlines()[-50:]:
        try:
            event = json.loads(raw_line)
        except (json.JSONDecodeError, TypeError):
            continue
        event_type = str(event.get("type") or "")
        item_type = str((event.get("item") or {}).get("type") or "")
        if event_type:
            event_types.append(event_type)
        if item_type:
            item_types.append(item_type)
        thread_started = thread_started or event_type == "thread.started"
    return (
        f"thread_started={thread_started}; "
        f"last_event={event_types[-1] if event_types else 'none'}; "
        f"last_item={item_types[-1] if item_types else 'none'}; "
        f"captured_chars={len(text)}"
    )


class CodexSubscriptionProvider:
    provider_id = PROVIDER_ID

    def __init__(
        self,
        codex_bin: str | Path | None = None,
        *,
        runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
        env: Mapping[str, str] | None = None,
        schema_path: str | Path | None = None,
    ) -> None:
        self._env_source = dict(env or os.environ)
        self._codex_bin = (
            Path(codex_bin).resolve() if codex_bin else find_codex_binary(self._env_source)
        )
        self._runner = runner
        self._schema_path = Path(schema_path or (
            Path(__file__).resolve().parents[1] / "schemas" / "advisor_response_v3.json"
        ))

    @property
    def codex_bin(self) -> Path | None:
        return self._codex_bin

    def _run(self, args: Sequence[str], **kwargs) -> subprocess.CompletedProcess:
        if self._codex_bin is None:
            raise CodexSubscriptionError(
                AdvisorErrorCode.CLI_NOT_FOUND,
                technical_detail="Codex CLI executable not found",
            )
        return self._runner(
            [str(self._codex_bin), *args],
            env=_subscription_env(self._env_source),
            **kwargs,
        )

    def probe(self) -> ProviderStatus:
        capabilities = ProviderCapabilities(
            structured_output=True,
            conversation_resume=False,
            local_subscription_auth=True,
            tool_calling=False,
            usage_reporting=True,
        )
        if self._codex_bin is None:
            return ProviderStatus(
                self.provider_id,
                ProviderHealth.UNAVAILABLE,
                AuthMode.SUBSCRIPTION_NATIVE,
                "ChatGPT/Codex 월정액",
                capabilities,
                "공식 Codex CLI 또는 CHRONOS_CODEX_BIN을 찾지 못했습니다.",
            )
        try:
            version = self._run(
                ["--version"], capture_output=True, text=True, timeout=10, check=False)
            login = self._run(
                ["login", "status"], capture_output=True, text=True, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return ProviderStatus(
                self.provider_id,
                ProviderHealth.ERROR,
                AuthMode.SUBSCRIPTION_NATIVE,
                "ChatGPT/Codex 월정액",
                capabilities,
                f"Codex 로컬 상태 확인 실패: {type(exc).__name__}: {exc}",
            )
        login_text = f"{login.stdout}\n{login.stderr}".strip()
        version_text = f"{version.stdout}\n{version.stderr}".strip()
        if login.returncode == 0 and "chatgpt" in login_text.lower():
            return ProviderStatus(
                self.provider_id,
                ProviderHealth.READY,
                AuthMode.SUBSCRIPTION_NATIVE,
                "ChatGPT/Codex 월정액",
                capabilities,
                version_text or "Codex CLI · ChatGPT 로그인 확인",
            )
        if "api key" in login_text.lower():
            return ProviderStatus(
                self.provider_id,
                ProviderHealth.POLICY_UNVERIFIED,
                AuthMode.SUBSCRIPTION_NATIVE,
                "ChatGPT/Codex 월정액",
                capabilities,
                "현재 Codex가 API key 인증입니다. 월정액 경로로 간주하지 않습니다.",
            )
        return ProviderStatus(
            self.provider_id,
            ProviderHealth.LOGIN_REQUIRED,
            AuthMode.SUBSCRIPTION_NATIVE,
            "ChatGPT/Codex 월정액",
            capabilities,
            login_text or "Codex에서 Sign in with ChatGPT가 필요합니다.",
        )

    def invoke(self, request: AdvisorRequest) -> AdvisorResponse:
        validate_decision_packet(request.packet)
        status = self.probe()
        if status.health is not ProviderHealth.READY:
            status_codes = {
                ProviderHealth.UNAVAILABLE: AdvisorErrorCode.CLI_NOT_FOUND,
                ProviderHealth.LOGIN_REQUIRED: AdvisorErrorCode.LOGIN_REQUIRED,
                ProviderHealth.POLICY_UNVERIFIED: AdvisorErrorCode.AUTH_MODE_API_KEY,
                ProviderHealth.RATE_LIMITED: AdvisorErrorCode.RATE_LIMITED,
            }
            raise CodexSubscriptionError(
                status_codes.get(status.health, AdvisorErrorCode.PROCESS_FAILED),
                technical_detail=(
                    f"Codex subscription is not ready: {status.health.value}; "
                    f"{status.detail or ''}"
                ),
            )
        model = request.model or CODEX_SUBSCRIPTION_MODEL
        reasoning_effort = request.reasoning_effort or CODEX_REASONING_DEFAULT
        try:
            validate_codex_model_policy(model, reasoning_effort)
        except ValueError as exc:
            raise CodexSubscriptionError(
                AdvisorErrorCode.MODEL_UNAVAILABLE,
                technical_detail=str(exc),
            ) from exc
        if request.context_envelope is None:
            raise CodexSubscriptionError(
                AdvisorErrorCode.CONTEXT_INCOMPLETE,
                technical_detail="AdvisorRequest.context_envelope is required",
            )
        try:
            validate_context_envelope(
                request.context_envelope,
                expected_packet_id=str(request.packet["identity"]["packet_id"]),
            )
        except ContextEnvelopeError as exc:
            raise CodexSubscriptionError(
                AdvisorErrorCode.CONTEXT_INCOMPLETE,
                technical_detail=str(exc),
            ) from exc
        if not self._schema_path.is_file():
            raise CodexSubscriptionError(
                AdvisorErrorCode.OUTPUT_SCHEMA_CHANGED,
                technical_detail="Advisor response schema file is missing",
            )
        try:
            configured_schema = json.loads(self._schema_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CodexSubscriptionError(
                AdvisorErrorCode.OUTPUT_SCHEMA_CHANGED,
                technical_detail="Advisor response schema is unreadable",
            ) from exc
        if canonical_json(request.response_schema) != canonical_json(configured_schema):
            raise CodexSubscriptionError(
                AdvisorErrorCode.OUTPUT_SCHEMA_CHANGED,
                technical_detail="Advisor request schema does not match v3 contract",
            )
        payload = canonical_json(build_provider_payload(
            packet=request.packet,
            context_envelope=request.context_envelope,
            current_question=request.user_prompt,
        ))
        prompt = (
            ADVISOR_INSTRUCTION
            + "\n\nThe following JSON is the complete request payload:\n"
            + payload
        )
        with tempfile.TemporaryDirectory(prefix="chronos-advisor-") as runtime:
            try:
                completed = self._run(
                    [
                        "exec",
                        "--ephemeral",
                        "--sandbox", "read-only",
                        "--skip-git-repo-check",
                        "--ignore-user-config",
                        "--ignore-rules",
                        "--strict-config",
                        "--model", model,
                        "-c", f'model_reasoning_effort="{reasoning_effort}"',
                        "--json",
                        "--output-schema", str(self._schema_path),
                        "-C", runtime,
                        "-",
                    ],
                    input=prompt,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="strict",
                    timeout=max(10, min(int(request.timeout_seconds), 600)),
                    check=False,
                    cwd=runtime,
                )
            except subprocess.TimeoutExpired as exc:
                progress = _timeout_progress(
                    getattr(exc, "stdout", None) or getattr(exc, "output", None))
                raise CodexSubscriptionError(
                    AdvisorErrorCode.TIMEOUT,
                    technical_detail=(
                        f"Codex response timed out after {request.timeout_seconds}s; "
                        f"{progress}; automatic_retry=false"
                    ),
                ) from exc
            except OSError as exc:
                raise CodexSubscriptionError(
                    AdvisorErrorCode.PROCESS_FAILED,
                    technical_detail=f"Codex process launch failed: {type(exc).__name__}: {exc}",
                ) from exc
        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        if len(stdout) > MAX_STDOUT_CHARS or len(stderr) > MAX_STDERR_CHARS:
            raise CodexSubscriptionError(
                AdvisorErrorCode.OUTPUT_TOO_LARGE,
                technical_detail="Codex process output exceeded the safety limit",
            )
        if completed.returncode != 0:
            detail = stderr.strip().splitlines()[-1] if stderr.strip() else "unknown error"
            raise CodexSubscriptionError(
                classify_process_failure(detail),
                technical_detail=f"Codex exec failed: {detail[:500]}",
            )
        structured, usage, thread_id = _parse_jsonl(stdout)
        _validate_tax_basis_language(structured, request.packet)
        evaluation = evaluate_structured_response(
            request.packet, structured, context_envelope=request.context_envelope)
        if evaluation.status not in {"PASS", "PASS_IDENTITY_ONLY"}:
            detail = ", ".join(
                (*evaluation.mismatch_paths, *evaluation.missing_evidence_refs)
            ) or evaluation.status
            raise CodexSubscriptionError(
                AdvisorErrorCode.FACT_MISMATCH,
                technical_detail=f"deterministic response evaluation failed: {detail}",
            )
        warnings = (f"ephemeral_thread={thread_id}",) if thread_id else ()
        return AdvisorResponse(
            request_id=request.request_id,
            provider=self.provider_id,
            model=model,
            auth_mode=AuthMode.SUBSCRIPTION_NATIVE,
            text=render_structured_response(structured, request.packet),
            structured=structured,
            usage=usage,
            finish_reason="completed",
            warnings=warnings + (f"reasoning_effort={reasoning_effort}",),
        )

    def cancel(self, request_id: str) -> None:
        # Phase 47-D1은 요청별 child process와 timeout을 사용한다. Streamlit의
        # 동기식 버튼 호출 중 별도 취소 핸들은 노출하지 않는다.
        return None
