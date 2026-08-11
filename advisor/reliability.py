"""ASK 공급자 실패가 정상 준비 상태로 가려지지 않게 하는 회로 차단기."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Mapping


CODEX_CONTRACT_VERSION = "advisor_explanation_v3"
CODEX_CIRCUIT_COOLDOWN = timedelta(minutes=30)
_FAILURE_STATUSES = frozenset({
    "TIMEOUT",
    "OUTPUT_SCHEMA_CHANGED",
    "FACT_MISMATCH",
    "PROCESS_FAILED",
    "CAPABILITY_CHANGED",
    "FORBIDDEN_ACTIVITY",
    "OUTPUT_TOO_LARGE",
    "UNKNOWN",
})


@dataclass(frozen=True)
class CircuitState:
    open: bool
    status: str
    detail: str
    failed_at: str | None = None


def _parse_datetime(value: object) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def codex_circuit_state(
    records: Iterable[Mapping[str, object]],
    *,
    now: datetime | None = None,
    contract_version: str = CODEX_CONTRACT_VERSION,
) -> CircuitState:
    """같은 계약의 최근 실패 뒤 자동 재호출을 잠시 막는다.

    이전 응답 계약의 실패는 새 계약을 영구 차단하지 않는다. 성공한 최신 호출은
    회로를 닫고, 시간 정보를 신뢰할 수 없는 실패는 보수적으로 열린 상태로 둔다.
    """
    current = now or datetime.now().astimezone()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)

    candidates: list[tuple[datetime, Mapping[str, object]]] = []
    undated: list[Mapping[str, object]] = []
    for row in records:
        provider = row.get("provider") or {}
        if not isinstance(provider, Mapping):
            continue
        if provider.get("provider") != "codex_subscription":
            continue
        if provider.get("contract_version") != contract_version:
            continue
        completed = _parse_datetime((row.get("timing") or {}).get("completed_at")) if isinstance(row.get("timing"), Mapping) else None
        if completed is None:
            undated.append(row)
        else:
            candidates.append((completed, row))

    if candidates:
        completed, latest = max(candidates, key=lambda item: item[0])
    elif undated:
        latest = undated[-1]
        completed = None
    else:
        return CircuitState(False, "CLOSED_NO_FAILURE", "새 응답 계약의 차단 이력이 없습니다.")

    provider = latest.get("provider") or {}
    status = str(provider.get("status") or "UNKNOWN")
    if status == "COMPLETED":
        return CircuitState(False, "CLOSED_AFTER_SUCCESS", "최근 Codex 호출이 정상 완료됐습니다.")
    if status not in _FAILURE_STATUSES:
        return CircuitState(False, "CLOSED_NON_RUNTIME_STATUS", "최근 기록이 실행 실패가 아닙니다.")

    if completed is not None and current.astimezone(timezone.utc) - completed.astimezone(timezone.utc) >= CODEX_CIRCUIT_COOLDOWN:
        return CircuitState(
            False,
            "HALF_OPEN_COOLDOWN_COMPLETE",
            "실패 보호 시간이 지나 사용자가 다음 질문에서 1회 다시 시험할 수 있습니다.",
            completed.isoformat(),
        )
    failed_at = completed.isoformat() if completed is not None else None
    return CircuitState(
        True,
        status,
        f"최근 Codex 호출이 {status}로 실패해 같은 경로의 자동 호출을 중지했습니다.",
        failed_at,
    )
