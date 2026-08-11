"""공급자 오류를 사용자 안내와 기술 진단으로 분리하는 공통 계약."""

from __future__ import annotations

from enum import Enum
from typing import Iterable


class AdvisorErrorCode(str, Enum):
    CLI_NOT_FOUND = "CLI_NOT_FOUND"
    LOGIN_REQUIRED = "LOGIN_REQUIRED"
    AUTH_MODE_API_KEY = "AUTH_MODE_API_KEY"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    CAPABILITY_CHANGED = "CAPABILITY_CHANGED"
    RATE_LIMITED = "RATE_LIMITED"
    TIMEOUT = "TIMEOUT"
    CONTEXT_INCOMPLETE = "CONTEXT_INCOMPLETE"
    OUTPUT_SCHEMA_CHANGED = "OUTPUT_SCHEMA_CHANGED"
    FACT_MISMATCH = "FACT_MISMATCH"
    FORBIDDEN_ACTIVITY = "FORBIDDEN_ACTIVITY"
    PROCESS_FAILED = "PROCESS_FAILED"
    OUTPUT_TOO_LARGE = "OUTPUT_TOO_LARGE"
    UNKNOWN = "UNKNOWN"


_DEFAULT_MESSAGES: dict[AdvisorErrorCode, tuple[str, tuple[str, ...]]] = {
    AdvisorErrorCode.CLI_NOT_FOUND: (
        "Codex 실행 프로그램을 찾지 못했습니다.",
        ("Codex Desktop 또는 공식 Codex CLI 설치 상태를 확인하세요.",
         "설치 후 이 화면에서 연결 상태를 다시 확인하세요."),
    ),
    AdvisorErrorCode.LOGIN_REQUIRED: (
        "ChatGPT 로그인이 확인되지 않았습니다.",
        ("Codex에서 Sign in with ChatGPT를 완료하세요.",
         "로그인 후 AI 상담 화면을 새로고침하세요."),
    ),
    AdvisorErrorCode.AUTH_MODE_API_KEY: (
        "Codex가 월정액 로그인이 아닌 API key 인증으로 연결되어 있습니다.",
        ("Codex에서 로그아웃한 뒤 Sign in with ChatGPT로 다시 로그인하세요.",),
    ),
    AdvisorErrorCode.MODEL_UNAVAILABLE: (
        "지정한 최고 품질 모델을 현재 계정에서 사용할 수 없습니다.",
        ("Codex 앱과 CLI를 최신 상태로 갱신한 뒤 다시 확인하세요.",
         "계정의 모델 이용 가능 여부가 복구될 때까지 유료 API로 자동 전환하지 않습니다."),
    ),
    AdvisorErrorCode.CAPABILITY_CHANGED: (
        "Codex 실행 방식이 예상 계약과 달라져 안전하게 중단했습니다.",
        ("Codex 앱과 CLI 버전을 확인하세요.",
         "호환성 검사가 갱신되기 전에는 이 경로의 답변을 사용하지 마세요."),
    ),
    AdvisorErrorCode.RATE_LIMITED: (
        "Codex 월정액 사용 한도 또는 속도 제한에 도달했습니다.",
        ("잠시 후 다시 시도하세요.", "유료 API로는 자동 전환되지 않습니다."),
    ),
    AdvisorErrorCode.TIMEOUT: (
        "Codex 응답 시간이 제한을 초과했습니다.",
        ("같은 조건의 자동 재시도는 수행하지 않았습니다.",
         "연결·문맥 상태를 확인한 뒤 필요할 때만 사용자가 새로 요청하세요."),
    ),
    AdvisorErrorCode.CONTEXT_INCOMPLETE: (
        "선택한 시스템 문맥을 완전하게 묶지 못해 Codex 호출을 중단했습니다.",
        ("AI 상담 화면을 초기화한 뒤 질문을 다시 입력하세요.",
         "반복되면 컨텍스트 원천의 상태·복구 경고를 먼저 해결하세요."),
    ),
    AdvisorErrorCode.OUTPUT_SCHEMA_CHANGED: (
        "Codex 답변 형식이 크로노스 안전 계약과 맞지 않아 폐기했습니다.",
        ("Codex 호환성 검사를 다시 실행하세요.", "문제가 반복되면 앱 업데이트가 필요합니다."),
    ),
    AdvisorErrorCode.FACT_MISMATCH: (
        "AI 답변의 핵심 사실이 최신 크로노스 판단과 일치하지 않아 폐기했습니다.",
        ("같은 조건의 자동 재시도는 중지했습니다.",
         "마지막 연결의 감사 ID와 오류 상세를 먼저 확인하세요."),
    ),
    AdvisorErrorCode.FORBIDDEN_ACTIVITY: (
        "읽기 전용 상담에서 허용되지 않은 도구 사용이 감지되어 답변을 폐기했습니다.",
        ("질문을 다시 시도하세요.", "반복되면 해당 요청은 AI 상담 경로에서 중단하세요."),
    ),
    AdvisorErrorCode.PROCESS_FAILED: (
        "Codex 실행이 정상 완료되지 않았습니다.",
        ("같은 조건의 자동 재시도는 중지했습니다.",
         "연결 상태와 기술 상세를 먼저 확인하세요."),
    ),
    AdvisorErrorCode.OUTPUT_TOO_LARGE: (
        "Codex 실행 결과가 안전 한도를 초과해 폐기했습니다.",
        ("컨텍스트 선택 범위를 줄인 뒤 다시 시도하세요.",),
    ),
    AdvisorErrorCode.UNKNOWN: (
        "AI 상담 중 분류되지 않은 오류가 발생해 안전하게 중단했습니다.",
        ("연결 상태를 다시 확인한 뒤 재시도하세요.",),
    ),
}


class AdvisorRuntimeError(RuntimeError):
    """채팅에는 안전한 안내만, 감사 로그에는 기술 상세를 남기는 오류."""

    def __init__(
        self,
        code: AdvisorErrorCode,
        *,
        user_message: str | None = None,
        recovery_steps: Iterable[str] | None = None,
        technical_detail: str | None = None,
    ) -> None:
        default_message, default_steps = _DEFAULT_MESSAGES[code]
        self.code = code
        self.user_message = user_message or default_message
        self.recovery_steps = tuple(recovery_steps or default_steps)
        self.technical_detail = technical_detail
        super().__init__(self.user_message)

    def as_dict(self, *, include_technical: bool = False) -> dict:
        value = {
            "code": self.code.value,
            "message": self.user_message,
            "recovery_steps": list(self.recovery_steps),
        }
        if include_technical and self.technical_detail:
            value["technical_detail"] = self.technical_detail
        return value

    def user_markdown(self) -> str:
        steps = "\n".join(f"- {step}" for step in self.recovery_steps)
        return (
            f"오류 코드: `{self.code.value}`\n\n{self.user_message}"
            + (f"\n\n해결 방법:\n\n{steps}" if steps else "")
        )


def classify_process_failure(detail: str) -> AdvisorErrorCode:
    """CLI stderr 문구 변화에 과도하게 의존하지 않는 보수적 분류."""
    lowered = detail.lower()
    if any(token in lowered for token in ("rate limit", "usage limit", "quota")):
        return AdvisorErrorCode.RATE_LIMITED
    if any(token in lowered for token in (
        "model not found", "model is not available", "unsupported model",
        "does not have access to model",
    )):
        return AdvisorErrorCode.MODEL_UNAVAILABLE
    if any(token in lowered for token in (
        "unknown option", "unexpected argument", "unrecognized option",
        "unknown configuration", "unrecognized configuration", "not recognized",
    )):
        return AdvisorErrorCode.CAPABILITY_CHANGED
    return AdvisorErrorCode.PROCESS_FAILED
