"""원문을 저장하지 않는 ASK 호출 감사 JSONL."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

from advisor.contracts import canonical_json, normalize_json_value
from advisor.evaluation import REPRESENTATIVE_QUESTIONS


AUDIT_SCHEMA_VERSION = "chronos.advisor_audit.v1"
_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_AUDIT_PATH = _ROOT / "logs" / "advisor_audit.jsonl"
_USAGE_KEYS = {
    "input_tokens", "output_tokens", "total_tokens", "cached_input_tokens",
    "reasoning_output_tokens",
}


def _identity(value: Mapping[str, Any] | None, *keys: str) -> dict:
    source = dict(value or {})
    return {key: source.get(key) for key in keys if source.get(key) is not None}


def _safe_usage(value: Mapping[str, Any] | None) -> dict:
    result = {}
    for key, item in (value or {}).items():
        normalized = str(key).lower()
        if normalized in _USAGE_KEYS and isinstance(item, (int, float)):
            result[normalized] = item
    return result


def build_advisor_audit(
    *,
    request_id: str,
    question: str,
    packet: Mapping[str, Any] | None,
    context_envelope: Mapping[str, Any] | None,
    provider_meta: Mapping[str, Any],
    guarded_response: Any,
    evaluation: Mapping[str, Any] | None,
    started_at: str,
    completed_at: str,
    duration_ms: int,
    surface: str = "ask",
) -> dict:
    packet_identity = (packet or {}).get("identity") or {}
    envelope_identity = (context_envelope or {}).get("identity") or {}
    provider = dict(provider_meta or {})
    research = provider.get("external_research") or {}
    error = provider.get("error") or {}
    retry = provider.get("retry") or {}
    response_rejected = provider.get("packet_mode") == "SENT_BUT_RESPONSE_REJECTED"
    supplement_unavailable = (
        provider.get("packet_mode") == "SENT_BUT_SUPPLEMENT_UNAVAILABLE"
    )
    provider_called = bool(
        getattr(guarded_response, "provider_called", False)
        or response_rejected
        or supplement_unavailable
        or provider.get("provider_attempted")
    )
    execution = (packet or {}).get("execution") or {}
    question_sha = hashlib.sha256(question.encode("utf-8")).hexdigest()
    representative_case_id = next((
        str(item["id"])
        for item in REPRESENTATIVE_QUESTIONS
        if question.strip() == str(item["question"]).strip()
    ), None)
    body = normalize_json_value({
        "schema_version": AUDIT_SCHEMA_VERSION,
        "surface": surface,
        "request_id": request_id,
        "question": {
            "sha256": question_sha,
            "characters": len(question),
            "intent_kind": (((packet or {}).get("question") or {}).get("intent") or {}).get("kind"),
            "representative_case_id": representative_case_id,
        },
        "packet": _identity(
            packet_identity, "packet_id", "packet_hash", "as_of", "built_at"),
        "context_envelope": _identity(
            envelope_identity, "envelope_id", "envelope_hash", "packet_id", "built_at"),
        "provider": {
            "provider": provider.get("provider"),
            "contract_version": provider.get("contract_version"),
            "model": provider.get("model"),
            "auth_mode": provider.get("auth_mode"),
            "reasoning_effort": provider.get("reasoning_effort"),
            "status": provider.get("status"),
            "packet_mode": provider.get("packet_mode"),
            "error_code": error.get("code"),
            "retry_count": retry.get("count"),
            "initial_error_code": retry.get("initial_error_code"),
            "initial_context_characters": retry.get("initial_context_characters"),
            "retry_context_characters": retry.get("retry_context_characters"),
            "provider_payload_characters": provider.get(
                "provider_payload_characters"),
            "initial_payload_characters": retry.get(
                "initial_payload_characters"),
            "retry_payload_characters": retry.get("retry_payload_characters"),
            "initial_reasoning_effort": retry.get("initial_reasoning_effort"),
            "retry_reasoning_effort": retry.get("retry_reasoning_effort"),
        },
        "execution": {
            "state": execution.get("state"),
            "plan_kind": (execution.get("plan") or {}).get("kind"),
        },
        "guard": {
            "provider_called": provider_called,
            "applied": bool(getattr(guarded_response, "guard_applied", False)),
            "rejected": bool(
                getattr(guarded_response, "rejected", False)
                or response_rejected
                or supplement_unavailable
            ),
            "reason": (
                provider.get("status")
                if response_rejected or supplement_unavailable
                else getattr(guarded_response, "reason", None)
            ),
        },
        "evaluation": dict(evaluation or {}),
        "external_research": _identity(
            research, "packet_id", "decision_packet_id", "status", "source_count"),
        "timing": {
            "started_at": started_at,
            "completed_at": completed_at,
            "duration_ms": max(0, int(duration_ms)),
        },
        "usage": _safe_usage(provider.get("usage")),
    })
    digest = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
    return {**body, "audit_id": f"aa_{digest[:16]}", "audit_hash": digest}


def append_advisor_audit(
    record: Mapping[str, Any],
    path: str | Path = DEFAULT_AUDIT_PATH,
) -> Path:
    """질문 action 뒤 한 줄만 append한다. 페이지 load에서는 호출하지 않는다."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = (canonical_json(record) + "\n").encode("utf-8")
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(descriptor, payload)
    finally:
        os.close(descriptor)
    return target


def read_advisor_audits(
    path: str | Path = DEFAULT_AUDIT_PATH,
) -> list[dict]:
    target = Path(path)
    if not target.is_file():
        return []
    rows = []
    for line in target.read_text(encoding="utf-8").splitlines():
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and value.get("schema_version") == AUDIT_SCHEMA_VERSION:
            rows.append(value)
    return rows


def summarize_advisor_audits(records: Iterable[Mapping[str, Any]]) -> dict:
    rows = list(records)
    called = [row for row in rows if (row.get("guard") or {}).get("provider_called")]
    graded = [row for row in called if (row.get("evaluation") or {}).get("status") in {"PASS", "FAIL"}]
    passed = [row for row in graded if (row.get("evaluation") or {}).get("status") == "PASS"]
    rejected = [row for row in called if (row.get("guard") or {}).get("rejected")]
    intercepted = [row for row in rows if (row.get("guard") or {}).get("applied")]
    case_counts = {
        str(item["id"]): sum(
            1 for row in graded
            if (row.get("question") or {}).get("representative_case_id") == item["id"]
        )
        for item in REPRESENTATIVE_QUESTIONS
    }
    representative_ready = all(count >= 5 for count in case_counts.values())
    return {
        "total_requests": len(rows),
        "provider_calls": len(called),
        "graded_calls": len(graded),
        "fact_pass_rate_pct": round(len(passed) / len(graded) * 100, 2) if graded else None,
        "provider_rejection_rate_pct": round(len(rejected) / len(called) * 100, 2) if called else None,
        "guard_intervention_rate_pct": round(len(intercepted) / len(rows) * 100, 2) if rows else None,
        "representative_case_counts": case_counts,
        "promotion_ready": bool(
            representative_ready and len(passed) == len(graded) and not rejected
        ),
        "minimum_graded_calls": 30,
        "minimum_per_representative_case": 5,
    }
