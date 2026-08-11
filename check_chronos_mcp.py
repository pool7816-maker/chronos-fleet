"""Chronos MCP schema 또는 실제 stdio 연결을 점검한다."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, stdio_client

from chronos_mcp.server import build_server


ROOT = Path(__file__).resolve().parent
EXPECTED_TOOLS = [
    "chronos_get_advisor_context",
    "chronos_get_current_status",
    "chronos_get_strategy_authority",
    "chronos_get_decision_packet",
    "chronos_get_tactics",
    "chronos_plan_order",
    "chronos_plan_contribution",
    "chronos_explain_evidence",
]
SCOPE_REQUEST = "크로노스: MCP 읽기 전용 라이브 점검"


async def _schema_check() -> dict:
    tools = await build_server().list_tools()
    names = [tool.name for tool in tools]
    if names != EXPECTED_TOOLS:
        raise RuntimeError(f"unexpected tool set: {names}")
    if not all(tool.annotations and tool.annotations.read_only_hint for tool in tools):
        raise RuntimeError("one or more tools are missing read-only annotations")
    return {"mode": "schema", "ok": True, "tools": names}


async def _stdio_check() -> dict:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-X", "utf8", str(ROOT / "chronos_mcp_server.py")],
        cwd=ROOT,
        env=dict(os.environ),
    )
    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            initialized = await session.initialize()
            listed = await session.list_tools()
            names = [tool.name for tool in listed.tools]
            if names != EXPECTED_TOOLS:
                raise RuntimeError(f"unexpected stdio tool set: {names}")
            ambiguous = await session.call_tool(
                "chronos_get_current_status",
                {"request_text": "현재 상태를 알려줘"},
            )
            ambiguous_body = dict(ambiguous.structured_content or {})
            if (
                ambiguous.is_error
                or ambiguous_body.get("ok") is not False
                or (ambiguous_body.get("error") or {}).get("code")
                != "CHRONOS_SCOPE_REQUIRED"
            ):
                raise RuntimeError(
                    "ambiguous non-Chronos request was not blocked before data access"
                )
            called = await session.call_tool(
                "chronos_get_current_status", {"request_text": SCOPE_REQUEST})
            structured = dict(called.structured_content or {})
            if called.is_error or not structured.get("ok"):
                raise RuntimeError(
                    f"live status failed: {structured.get('error') or called.content}"
                )
            probes = {
                "advisor_context": (
                    "chronos_get_advisor_context",
                    {"request_text": SCOPE_REQUEST},
                ),
                "authority": (
                    "chronos_get_strategy_authority",
                    {"request_text": SCOPE_REQUEST},
                ),
                "packet": (
                    "chronos_get_decision_packet",
                    {"question": "크로노스: 현재 실전 전략과 목적지 전략 차이를 알려줘"},
                ),
                "tactics": (
                    "chronos_get_tactics",
                    {
                        "request_text": SCOPE_REQUEST,
                        "active_only": True,
                        "include_evidence": False,
                    },
                ),
                "order": (
                    "chronos_plan_order",
                    {
                        "ticker": "QLD",
                        "amount_krw": 1_000_000,
                        "funding_source": "UNSPECIFIED",
                        "request_text": "크로노스: QLD 100만원 가상 주문을 계산해줘",
                    },
                ),
                "contribution": (
                    "chronos_plan_contribution",
                    {
                        "amount_krw": 1_000_000,
                        "request_text": "크로노스: 월 적립금 100만원을 배분해줘",
                    },
                ),
                "evidence": (
                    "chronos_explain_evidence",
                    {"ref": "data_quality", "request_text": SCOPE_REQUEST},
                ),
            }
            probe_results = {}
            for label, (tool_name, arguments) in probes.items():
                result = await session.call_tool(tool_name, arguments)
                body = dict(result.structured_content or {})
                if result.is_error or not body.get("ok"):
                    raise RuntimeError(
                        f"live {label} failed: {body.get('error') or result.content}"
                    )
                probe_results[label] = body
            advisor_body = probe_results["advisor_context"]
            advisor_bundle = advisor_body.get("advisor_context") or {}
            advisor_packet_id = (
                ((advisor_bundle.get("decision_packet") or {}).get("identity") or {})
                .get("packet_id")
            )
            advisor_envelope_id = (
                ((advisor_bundle.get("context_envelope") or {}).get("identity") or {})
                .get("packet_id")
            )
            advisor_result_id = (
                advisor_body.get("packet_identity") or {}
            ).get("packet_id")
            coverage = (advisor_bundle.get("parity") or {}).get(
                "semantic_coverage") or {}
            if not (
                advisor_packet_id
                and advisor_packet_id == advisor_envelope_id == advisor_result_id
                and coverage
                and all(value is True for value in coverage.values())
            ):
                raise RuntimeError(
                    "advisor context packet/envelope parity contract failed"
                )
            return {
                "mode": "stdio-live",
                "ok": True,
                "server": initialized.server_info.name,
                "version": initialized.server_info.version,
                "tools": names,
                "ambiguous_request_blocked": True,
                "packet_identity": structured.get("packet_identity"),
                "advisor_context_packet_identity": (
                    probe_results["advisor_context"].get("packet_identity")
                ),
                "context_profile": (
                    ((probe_results["advisor_context"].get("advisor_context") or {})
                     .get("parity") or {}).get("profile")
                ),
                "context_packet_bound": True,
                "semantic_coverage_complete": True,
                "production_policy": (
                    (structured.get("authority") or {}).get("production") or {}
                ).get("policy_version"),
                "destination_policy": (
                    (structured.get("authority") or {}).get("destination") or {}
                ).get("policy_version"),
                "migration_phase": (
                    structured.get("authority") or {}
                ).get("migration_phase"),
                "execution_state": (
                    structured.get("execution") or {}
                ).get("state"),
                "active_tactics": probe_results["tactics"].get("active_ids"),
                "order_state": (
                    probe_results["order"].get("execution") or {}
                ).get("state"),
                "contribution_state": (
                    probe_results["contribution"].get("execution") or {}
                ).get("state"),
                "evidence_level": (
                    probe_results["evidence"].get("evidence") or {}
                ).get("level"),
            }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="stdio subprocess로 실제 운영 DB 읽기까지 점검",
    )
    args = parser.parse_args()
    result = asyncio.run(_stdio_check() if args.live else _schema_check())
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
