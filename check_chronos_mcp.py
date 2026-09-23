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
from chronos_mcp.catalog import TOOL_NAMES


ROOT = Path(__file__).resolve().parent
EXPECTED_TOOLS = list(TOOL_NAMES)
SCOPE_REQUEST = "크로노스: MCP 읽기 전용 라이브 점검"


async def _schema_check() -> dict:
    tools = await build_server().list_tools()
    names = [tool.name for tool in tools]
    if names != EXPECTED_TOOLS:
        raise RuntimeError(f"unexpected tool set: {names}")
    if not all(tool.annotations and tool.annotations.read_only_hint for tool in tools):
        raise RuntimeError("one or more tools are missing read-only annotations")
    return {"mode": "schema", "ok": True, "tools": names}


async def _connection_check() -> dict:
    """Installation handshake only: no financial tool call or model transmission."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-X", "utf8", str(ROOT / "chronos_mcp_server.py")],
        cwd=str(ROOT), env={**os.environ, "CHRONOS_FORCE_READ_ONLY": "1"},
    )
    async with stdio_client(params) as streams:
        async with ClientSession(*streams) as session:
            await session.initialize()
            result = await session.list_tools()
            names = [tool.name for tool in result.tools]
            if names != EXPECTED_TOOLS or not all(
                tool.annotations and tool.annotations.read_only_hint for tool in result.tools
            ):
                raise RuntimeError("Installation MCP tool contract mismatch")
    return {"mode": "connection-only", "ok": True, "tools": names,
            "financial_tools_called": False, "client_trust_verified": False}


async def _research_probes(session, common: dict) -> list[dict]:
    """Opt-in file reads; print coverage and hashes only, never source bodies."""
    summaries = []
    for filters in (
        {"kind": "MARKET_ANALYSIS", "count": 3},
        {"kind": "COMPANY_ANALYSIS", "ticker": "WMT", "count": 1},
        {"kind": "COMPANY_ANALYSIS", "ticker": "CRWD", "count": 1},
    ):
        result = await session.call_tool("chronos_query_records", {**common, **filters})
        body = dict(result.structured_content or {})
        if result.is_error or not body.get("ok"):
            raise RuntimeError(f"research query failed: {body.get('error')}")
        summaries.append({"filters": filters, "coverage": body["coverage"],
                          "total_records": body["total_records"], "read_parts": []})
        for record in body["records"]:
            if not record.get("readable"):
                continue
            read = await session.call_tool("chronos_read_record", {
                **common, "selection_id": body["selection_id"],
                "record_id": record["record_id"], "part": 0,
            })
            detail = dict(read.structured_content or {})
            if read.is_error or not detail.get("ok"):
                raise RuntimeError(f"research read failed: {detail.get('error')}")
            data = detail["record"]
            if data["sha256"] != record["sha256"] or data["authority"] != "RESEARCH_ONLY":
                raise RuntimeError("research identity/authority mismatch")
            summaries[-1]["read_parts"].append({
                "title": data["title"], "sha256": data["sha256"],
                "chars": len(data["content"]), "remaining_parts": data["part_count"] - 1,
            })
    return summaries


async def _record_probes(session, common: dict) -> dict:
    """Opt-in DB reads. Emit coverage/identity only, never notes or financial rows."""
    call = await session.call_tool("chronos_get_investor_profile", common)
    body = dict(call.structured_content or {})
    if call.is_error or not body.get("ok"):
        raise RuntimeError(f"profile probe failed: {body.get('error')}")
    profile = body["profile"]
    output = {"profile": {key: profile[key] for key in ("state", "as_of_date", "sha256", "trade_revision", "issues")}, "records": []}
    for kind in ("TRADE", "JOURNAL", "PERIOD_REVIEW"):
        call = await session.call_tool("chronos_query_records", {**common, "kind": kind, "cadence": "all", "page_size": 3})
        body = dict(call.structured_content or {})
        if call.is_error or not body.get("ok"):
            raise RuntimeError(f"record probe failed: {body.get('error')}")
        summary = {"kind": kind, "coverage": body["coverage"], "read_parts": []}
        for record in body["records"]:
            call = await session.call_tool("chronos_read_record", {**common, "selection_id": body["selection_id"], "record_id": record["record_id"]})
            detail = dict(call.structured_content or {})
            if call.is_error or not detail.get("ok"):
                raise RuntimeError(f"record body probe failed: {detail.get('error')}")
            content = detail["record"]
            if content["sha256"] != record["sha256"]:
                raise RuntimeError("record hash changed")
            summary["read_parts"].append({"record_id": record["record_id"], "sha256": content["sha256"],
                                          "chars": len(content["content"]), "remaining_parts": content["part_count"] - 1})
        output["records"].append(summary)
    return output


async def _stdio_check(*, research: bool = False, records: bool = False) -> dict:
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
                "chronos_get_advisor_context",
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
            context_call = await session.call_tool(
                "chronos_get_advisor_context", {"request_text": SCOPE_REQUEST})
            context_body = dict(context_call.structured_content or {})
            if context_call.is_error or not context_body.get("ok"):
                raise RuntimeError(
                    f"live advisor context failed: {context_body.get('error') or context_call.content}"
                )
            decision_session_id = str(
                (context_body.get("decision_session") or {}).get("decision_session_id") or "")
            if not decision_session_id:
                raise RuntimeError("advisor context did not return decision_session_id")
            common = {
                "request_text": SCOPE_REQUEST,
                "decision_session_id": decision_session_id,
            }
            called = await session.call_tool("chronos_get_current_status", common)
            structured = dict(called.structured_content or {})
            if called.is_error or not structured.get("ok"):
                raise RuntimeError(
                    f"live status failed: {structured.get('error') or called.content}")
            probes = {
                "advisor_context": (
                    None,
                    {},
                ),
                "authority": (
                    "chronos_get_strategy_authority",
                    dict(common),
                ),
                "packet": (
                    "chronos_get_decision_packet",
                    {
                        "question": "크로노스: 현재 실전 전략과 목적지 전략 차이를 알려줘",
                        "decision_session_id": decision_session_id,
                    },
                ),
                "tactics": (
                    "chronos_get_tactics",
                    {
                        "request_text": SCOPE_REQUEST,
                        "decision_session_id": decision_session_id,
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
                        "decision_session_id": decision_session_id,
                    },
                ),
                "contribution": (
                    "chronos_plan_contribution",
                    {
                        "amount_krw": 1_000_000,
                        "request_text": "크로노스: 월 적립금 100만원을 배분해줘",
                        "decision_session_id": decision_session_id,
                    },
                ),
                "paired": (
                    "chronos_plan_paired_rebalance",
                    {
                        "request_text": "크로노스: QLD를 25%로 줄이고 QQQM 확보",
                        "decision_session_id": decision_session_id,
                        "source_ticker": "QLD",
                        "source_target_weight_pct": 25,
                        "destination_ticker": "QQQM",
                    },
                ),
                "m1": (
                    "chronos_plan_m1_transition",
                    {
                        "request_text": "크로노스: 결제현금을 포함한 M1 검토",
                        "decision_session_id": decision_session_id,
                        "new_capital_krw": 0,
                        "include_settled_cash": True,
                    },
                ),
                "deep_buy": (
                    "chronos_plan_deep_buy_scenario",
                    {
                        "request_text": "크로노스: MDD -20% 딥바이 검토",
                        "decision_session_id": decision_session_id,
                        "qqq_mdd_pct": -20,
                        "available_capital_krw": 1_000_000,
                    },
                ),
                "evidence": (
                    "chronos_explain_evidence",
                    {**common, "ref": "data_quality"},
                ),
            }
            probe_results = {"advisor_context": context_body}
            for label, (tool_name, arguments) in probes.items():
                if tool_name is None:
                    continue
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
            selected_context = (
                (advisor_bundle.get("context_envelope") or {}).get("selected_context") or {})
            journal_sources = list(selected_context.get("journal_sources") or [])
            journal_counts = {
                kind: sum(1 for item in journal_sources if item.get("kind") == kind)
                for kind in ("주간", "월간", "분기", "사령관 메모")
            }
            if not (
                advisor_packet_id
                and advisor_packet_id == advisor_envelope_id == advisor_result_id
                and coverage
                and all(value is True for value in coverage.values())
            ):
                raise RuntimeError(
                    "advisor context packet/envelope parity contract failed"
                )
            research_results = await _research_probes(session, common) if research else None
            record_results = await _record_probes(session, common) if records else None
            return {
                "mode": "stdio-live",
                "research_probes": research_results,
                "record_probes": record_results,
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
                "decision_session_id": decision_session_id,
                "semantic_coverage_complete": True,
                "journal_profile": selected_context.get("journal_profile"),
                "journal_counts": journal_counts,
                "journal_profile_excluded_count": len(
                    selected_context.get("profile_excluded") or []),
                "journal_budget_dropped_count": len(
                    ((advisor_bundle.get("context_envelope") or {}).get("truncation") or {})
                    .get("dropped_sources") or []),
                "journal_budget_reduced_count": len(
                    ((advisor_bundle.get("context_envelope") or {}).get("truncation") or {})
                    .get("reduced_sources") or []),
                "journal_state": (
                    (selected_context.get("source_health") or {}).get("journals") or {}
                ).get("state"),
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
    parser.add_argument("--connection-only", action="store_true",
                        help="설치용 실제 stdio 연결/도구 목록 확인; 투자자료/AI 호출 없음")
    parser.add_argument(
        "--live",
        action="store_true",
        help="stdio subprocess로 실제 운영 DB 읽기까지 점검",
    )
    parser.add_argument("--research", action="store_true",
                        help="--live에서 지정 연구 폴더의 시장/WMT/CRWD 목록과 첫 본문 부분을 읽기 점검")
    parser.add_argument("--records", action="store_true",
                        help="--live에서 투자환경·거래·저장 메모·기간 회고를 읽기 점검 (본문 미출력)")
    args = parser.parse_args()
    if (args.research or args.records) and not args.live:
        parser.error("--research/--records requires --live")
    if args.connection_only and (args.live or args.research or args.records):
        parser.error("--connection-only cannot be combined with live probes")
    result = asyncio.run(_connection_check() if args.connection_only else
                         _stdio_check(research=args.research, records=args.records) if args.live else _schema_check())
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
