"""Codex ChatGPT 로그인 ASK 경로를 로컬 상태 또는 실제 1회 호출로 점검한다."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import time

from advisor.contracts import AdvisorRequest, normalize_json_value
from advisor.context_envelope import build_context_envelope
from advisor.context_profiles import GENERAL_CONTEXT_PROFILE, build_general_explanation_context
from advisor.errors import AdvisorRuntimeError
from advisor.evaluation import evaluate_structured_response
from advisor.model_policy import CODEX_GENERAL_TIMEOUT_SECONDS
from advisor.providers.codex_subscription import CodexSubscriptionProvider
from chronos_mcp.service import LivePacketLoader


ROOT = Path(__file__).resolve().parent
SCHEMA = ROOT / "advisor" / "schemas" / "advisor_response_v3.json"
SMOKE_QUESTION = "현재 생산 전략, 보관 전략, 전환 단계와 실행 제약을 구분해 요약해줘."
SMOKE_CASES = {
    "authority": SMOKE_QUESTION,
    "market_state": "지금 시장 상태와 근거는?",
    "tactics": "현재 겹쳐 작동하는 전술과 아직 확인되지 않은 근거를 설명해줘.",
}


def _probe(provider: CodexSubscriptionProvider) -> dict:
    status = provider.probe()
    return {
        "mode": "probe",
        "ok": status.health.value == "READY",
        "status": normalize_json_value(asdict(status)),
    }


def _live(provider: CodexSubscriptionProvider, *, case: str = "authority",
          show_answer: bool = False) -> dict:
    started = time.perf_counter()
    question = SMOKE_CASES[case]
    packet = LivePacketLoader()(question)
    identity = packet["identity"]
    context, meta = build_general_explanation_context(
        methodology_digest=(ROOT / "docs/METHODOLOGY_DIGEST.md").read_text("utf-8"),
        built_at=identity["built_at"], fingerprint=identity["packet_hash"],
        refresh_reason="explicit_subscription_smoke",
    )
    envelope = build_context_envelope(
        selected_context=context, context_meta=meta, visible_messages=[],
        current_question=question, packet_identity=identity,
        built_at=identity["built_at"], context_profile=GENERAL_CONTEXT_PROFILE,
    )
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    response = provider.invoke(AdvisorRequest(
        request_id=f"smoke_{packet['identity']['packet_id']}",
        packet=packet,
        user_prompt=question,
        response_schema=schema,
        timeout_seconds=CODEX_GENERAL_TIMEOUT_SECONDS,
        context_envelope=envelope,
    ))
    evaluation = evaluate_structured_response(
        packet, response.structured, context_envelope=envelope)
    result = {
        "mode": "live",
        "case": case,
        "ok": evaluation.status in {"PASS", "PASS_IDENTITY_ONLY"},
        "packet_id": packet["identity"]["packet_id"],
        "as_of": packet["identity"].get("as_of"),
        "production": packet["authority"]["production"]["policy_version"],
        "destination": packet["authority"]["destination"]["policy_version"],
        "migration_phase": packet["authority"]["migration_phase"],
        "provider": response.provider,
        "auth_mode": response.auth_mode.value,
        "model": response.model,
        "usage": response.usage,
        "evaluation": evaluation.as_dict(),
        "quality_review": "MANUAL_REVIEW_REQUIRED",
        "context_profile": GENERAL_CONTEXT_PROFILE,
        "raw_journals_sent": False,
        "raw_trade_history_sent": False,
        "duration_seconds": round(time.perf_counter() - started, 2),
        "automatic_retry": False,
        "paid_api_fallback": False,
    }
    if show_answer:
        result["answer_for_manual_review"] = response.structured
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="최신 운영 DB를 읽고 Codex 월정액을 실제 한 번 호출",
    )
    parser.add_argument("--case", choices=SMOKE_CASES, default="authority")
    parser.add_argument("--show-answer", action="store_true",
                        help="수동 품질 검토를 위해 실제 답변 표시 (기본은 비공개)")
    args = parser.parse_args()
    provider = CodexSubscriptionProvider()
    try:
        result = (_live(provider, case=args.case, show_answer=args.show_answer)
                  if args.live else _probe(provider))
    except AdvisorRuntimeError as exc:
        result = {"mode": "live", "ok": False, "error_code": exc.code.value,
                  "message": exc.user_message, "automatic_retry": False,
                  "paid_api_fallback": False}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
