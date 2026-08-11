"""Codex ChatGPT 로그인 ASK 경로를 로컬 상태 또는 실제 1회 호출로 점검한다."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from advisor.contracts import AdvisorRequest, normalize_json_value
from advisor.native_context import build_native_advisor_context_bundle
from advisor.providers.codex_subscription import CodexSubscriptionProvider
from chronos_mcp.service import LivePacketLoader


ROOT = Path(__file__).resolve().parent
SCHEMA = ROOT / "advisor" / "schemas" / "advisor_response_v2.json"
SMOKE_QUESTION = "현재 생산 전략, 목적지 전략, 전환 단계와 실행 제약을 구분해 요약해줘."


def _probe(provider: CodexSubscriptionProvider) -> dict:
    status = provider.probe()
    return {
        "mode": "probe",
        "ok": status.health.value == "READY",
        "status": normalize_json_value(asdict(status)),
    }


def _live(provider: CodexSubscriptionProvider) -> dict:
    packet = LivePacketLoader()(SMOKE_QUESTION)
    bundle = build_native_advisor_context_bundle(
        question=SMOKE_QUESTION,
        decision_packet=packet,
        built_at=packet["identity"]["built_at"],
    )
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    response = provider.invoke(AdvisorRequest(
        request_id=f"smoke_{packet['identity']['packet_id']}",
        packet=packet,
        user_prompt=SMOKE_QUESTION,
        response_schema=schema,
        timeout_seconds=300,
        context_envelope=bundle["context_envelope"],
    ))
    return {
        "mode": "live",
        "ok": True,
        "packet_id": packet["identity"]["packet_id"],
        "as_of": packet["identity"].get("as_of"),
        "production": packet["authority"]["production"]["policy_version"],
        "destination": packet["authority"]["destination"]["policy_version"],
        "migration_phase": packet["authority"]["migration_phase"],
        "provider": response.provider,
        "auth_mode": response.auth_mode.value,
        "model": response.model,
        "usage": response.usage,
        "evaluation": "PASS",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="최신 운영 DB를 읽고 Codex 월정액을 실제 한 번 호출",
    )
    args = parser.parse_args()
    provider = CodexSubscriptionProvider()
    result = _live(provider) if args.live else _probe(provider)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
