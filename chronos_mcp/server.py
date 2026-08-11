"""공식 MCP Python SDK를 사용하는 Chronos stdio 서버."""

from __future__ import annotations

from contextlib import redirect_stdout
import os
import sys
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations

from chronos_mcp.service import ChronosToolService, ExplicitScopeRequired


READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)


def _safe_call(callable_, *args, **kwargs) -> dict[str, Any]:
    try:
        # MCP stdio reserves stdout for JSON-RPC. Some legacy collectors still
        # print diagnostics, so keep those messages on stderr.
        with redirect_stdout(sys.stderr):
            return callable_(*args, **kwargs)
    except ExplicitScopeRequired as exc:
        return {
            "ok": False,
            "tool_schema_version": "chronos.readonly_tools.v1",
            "error": {
                "code": "CHRONOS_SCOPE_REQUIRED",
                "message": str(exc),
                "recovery": (
                    "Chronos 투자상담을 원하는 경우에만 현재 사용자 메시지를 "
                    "'크로노스:'로 시작해 다시 요청하세요. 일반 질문이면 이 도구를 "
                    "사용하지 말고 일반 문맥으로 답하세요."
                ),
            },
        }
    except (TypeError, ValueError) as exc:
        return {
            "ok": False,
            "tool_schema_version": "chronos.readonly_tools.v1",
            "error": {"code": "INVALID_INPUT", "message": str(exc)[:500]},
        }
    except Exception as exc:
        return {
            "ok": False,
            "tool_schema_version": "chronos.readonly_tools.v1",
            "error": {
                "code": "CHRONOS_UNAVAILABLE",
                "message": str(exc)[:500],
                "type": type(exc).__name__,
                "recovery": (
                    "Chronos DB 연결·데이터 상태를 확인하고 다시 호출하세요. "
                    "AI는 누락된 상태나 주문 결과를 추측하면 안 됩니다."
                ),
            },
        }


def build_server(service: ChronosToolService | None = None) -> MCPServer:
    tools = service or ChronosToolService()
    server = MCPServer(
        name="chronos-readonly",
        title="Chronos Read-only Investment Decision Tools",
        description=(
            "Chronos의 생산 전략, 목적지 전략, 전환 단계, 시장·포트폴리오 상태와 "
            "결정론 가상 주문을 읽기 전용으로 제공한다."
        ),
        instructions=(
            "현재 사용자 메시지가 정확히 '크로노스:' 또는 'CHRONOS:'로 시작할 때만 "
            "이 서버를 사용하고, 그 메시지마다 chronos_get_advisor_context를 먼저 한 번 "
            "호출한다. request_text에는 현재 사용자 메시지 원문을 그대로 전달하며 접두어를 "
            "만들어 넣지 않는다. 그 외 질문에는 이 서버를 사용하지 않는다. 반환된 "
            "DecisionPacket이 실행 권위이며 ContextEnvelope는 설명 근거다. 목적지 전략은 "
            "adaptive_live가 참이 되기 전까지 REVIEW_ONLY다. BLOCKED_* 상태에서는 "
            "신규 매수를 권하지 말고 원인과 복구 조건만 설명한다. 이 서버는 DB 쓰기, "
            "수집, 마이그레이션, 실제 주문을 수행하지 않는다. 별도 도구는 기준 컨텍스트에 "
            "없는 구조화 계산이 필요할 때만 추가 호출한다. 클라이언트가 별도로 웹을 "
            "검색했다면 외부 정보·RESEARCH_ONLY로 표시하고 이 번들의 판단을 덮지 않는다."
        ),
        version="1.3.0",
        log_level="ERROR",
    )

    @server.tool(
        name="chronos_get_advisor_context",
        description=(
            "명시적 '크로노스:' 메시지마다 가장 먼저 호출한다. 같은 시점의 전체 "
            "DecisionPacket과 ASK 의미 동등 ContextEnvelope를 한 번에 반환한다."
        ),
        annotations=READ_ONLY,
        structured_output=True,
    )
    def get_advisor_context(request_text: str) -> dict[str, Any]:
        return _safe_call(tools.get_advisor_context, request_text)

    @server.tool(
        name="chronos_get_current_status",
        description="현재 메시지가 '크로노스:'로 시작할 때만 시장·포트폴리오·현금·전술 상태를 조회한다. request_text는 사용자 원문 그대로여야 한다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def get_current_status(request_text: str) -> dict[str, Any]:
        return _safe_call(tools.get_current_status, request_text)

    @server.tool(
        name="chronos_get_strategy_authority",
        description="명시적 '크로노스:' 요청에서만 생산/목적지 전략 권위와 전환 관문을 조회한다. request_text는 사용자 원문 그대로여야 한다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def get_strategy_authority(request_text: str) -> dict[str, Any]:
        return _safe_call(tools.get_strategy_authority, request_text)

    @server.tool(
        name="chronos_get_decision_packet",
        description="'크로노스:'로 시작하는 질문에만 최신 DecisionPacket을 생성한다. question은 사용자 원문 그대로여야 한다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def get_decision_packet(question: str) -> dict[str, Any]:
        return _safe_call(tools.get_decision_packet, question)

    @server.tool(
        name="chronos_get_tactics",
        description="명시적 '크로노스:' 요청에서만 17개 전술 상태를 조회한다. request_text는 사용자 원문 그대로여야 한다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def get_tactics(
        request_text: str,
        active_only: bool = False,
        include_evidence: bool = False,
    ) -> dict[str, Any]:
        return _safe_call(
            tools.get_tactics,
            request_text,
            active_only=active_only,
            include_evidence=include_evidence,
        )

    @server.tool(
        name="chronos_plan_order",
        description="명시적 '크로노스:' 요청에서만 단일 가상 주문을 계산한다. request_text는 사용자 원문 그대로여야 하며 실제 주문은 하지 않는다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def plan_order(
        request_text: str,
        ticker: str,
        amount_krw: int,
        action: Literal["BUY", "SELL"] = "BUY",
        funding_source: Literal[
            "UNSPECIFIED", "NEW_CONTRIBUTION", "EXISTING_CASH",
            "PAIRED_SELL",
        ] = "UNSPECIFIED",
        limit_price_usd: float | None = None,
        commission_bps: float | None = None,
        minimum_commission_usd: float | None = None,
        fx_spread_bps: float | None = None,
    ) -> dict[str, Any]:
        return _safe_call(
            tools.plan_order,
            request_text,
            ticker,
            amount_krw,
            action=action,
            funding_source=funding_source,
            limit_price_usd=limit_price_usd,
            commission_bps=commission_bps,
            minimum_commission_usd=minimum_commission_usd,
            fx_spread_bps=fx_spread_bps,
        )

    @server.tool(
        name="chronos_plan_contribution",
        description="명시적 '크로노스:' 요청에서만 월 적립 가상 배분을 계산한다. request_text는 사용자 원문 그대로여야 한다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def plan_contribution(
        request_text: str,
        amount_krw: int,
        commission_bps: float | None = None,
        minimum_commission_usd: float | None = None,
        fx_spread_bps: float | None = None,
    ) -> dict[str, Any]:
        return _safe_call(
            tools.plan_contribution,
            request_text,
            amount_krw,
            commission_bps=commission_bps,
            minimum_commission_usd=minimum_commission_usd,
            fx_spread_bps=fx_spread_bps,
        )

    @server.tool(
        name="chronos_plan_paired_rebalance",
        description="'크로노스:' 요청의 전환 짝매도를 ASK와 같은 결정론 계산기로 검토한다. 실제 주문은 하지 않는다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def plan_paired_rebalance(
        request_text: str, source_ticker: str,
        source_target_weight_pct: float, destination_ticker: str,
        conditional_exit: bool = False,
    ) -> dict[str, Any]:
        return _safe_call(
            tools.plan_paired_rebalance, request_text, source_ticker,
            source_target_weight_pct, destination_ticker,
            conditional_exit=conditional_exit,
        )

    @server.tool(
        name="chronos_plan_m1_transition",
        description="'크로노스:' 요청에서 CTA 축소→QQQM 확보와 신규자금·부족액을 단계별 M1 검토안으로 계산한다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def plan_m1_transition(
        request_text: str, new_capital_krw: int = 0,
    ) -> dict[str, Any]:
        return _safe_call(tools.plan_m1_transition, request_text, new_capital_krw)

    @server.tool(
        name="chronos_plan_deep_buy_scenario",
        description="'크로노스:' 요청에서 MDD와 가용자금을 신전략 딥바이 그림자 시나리오로 계산한다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def plan_deep_buy_scenario(
        request_text: str, qqq_mdd_pct: float,
        available_capital_krw: int = 0,
    ) -> dict[str, Any]:
        return _safe_call(
            tools.plan_deep_buy_scenario, request_text, qqq_mdd_pct,
            available_capital_krw,
        )

    @server.tool(
        name="chronos_explain_evidence",
        description="명시적 '크로노스:' 요청에서만 허용된 근거 묶음을 조회한다. request_text는 사용자 원문 그대로이며 임의 경로·SQL은 받지 않는다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def explain_evidence(
        request_text: str,
        ref: Literal[
            "methodology", "thresholds", "data_quality",
            "strategy_authority", "tactics", "cash", "transition",
        ],
    ) -> dict[str, Any]:
        return _safe_call(tools.explain_evidence, request_text, ref)

    return server


def main() -> None:
    # 이 프로세스에서 만들어지는 모든 SQLite 연결을 query_only로 강제한다.
    os.environ["CHRONOS_FORCE_READ_ONLY"] = "1"
    build_server().run("stdio")


if __name__ == "__main__":
    main()
