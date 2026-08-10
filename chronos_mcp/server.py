"""공식 MCP Python SDK를 사용하는 Chronos stdio 서버."""

from __future__ import annotations

import os
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations

from chronos_mcp.service import ChronosToolService


READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)


def _safe_call(callable_, *args, **kwargs) -> dict[str, Any]:
    try:
        return callable_(*args, **kwargs)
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
            "DecisionPacket의 생산 전략과 실행 게이트가 최우선이다. 목적지 전략은 "
            "adaptive_live가 참이 되기 전까지 REVIEW_ONLY다. BLOCKED_* 상태에서는 "
            "신규 매수를 권하지 말고 원인과 복구 조건만 설명한다. 이 서버는 DB 쓰기, "
            "수집, 마이그레이션, 실제 주문을 수행하지 않는다."
        ),
        version="1.0.0",
        log_level="ERROR",
    )

    @server.tool(
        name="chronos_get_current_status",
        description="현재 시장·포트폴리오·현금·활성 전술·전환·실행 상태를 조회한다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def get_current_status() -> dict[str, Any]:
        return _safe_call(tools.get_current_status)

    @server.tool(
        name="chronos_get_strategy_authority",
        description="현재 생산 전략과 목적지 전략의 권위, 전환 단계와 승격 관문을 조회한다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def get_strategy_authority() -> dict[str, Any]:
        return _safe_call(tools.get_strategy_authority)

    @server.tool(
        name="chronos_get_decision_packet",
        description="질문에 맞는 최신 전체 DecisionPacket을 생성한다. 주문 문장은 결정론 계산을 먼저 적용한다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def get_decision_packet(question: str) -> dict[str, Any]:
        return _safe_call(tools.get_decision_packet, question)

    @server.tool(
        name="chronos_get_tactics",
        description="17개 전술의 활성 상태·발동·해제·영향을 조회한다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def get_tactics(
        active_only: bool = False,
        include_evidence: bool = False,
    ) -> dict[str, Any]:
        return _safe_call(
            tools.get_tactics,
            active_only=active_only,
            include_evidence=include_evidence,
        )

    @server.tool(
        name="chronos_plan_order",
        description="환율·정수 수량·비용·현금·한도·사후 비중 게이트를 적용한 단일 가상 주문을 계산한다. 실제 주문은 하지 않는다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def plan_order(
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
        description="월 적립금에 데이터·현금·전략·한도·정수 수량·비용 게이트를 적용한 가상 배분을 계산한다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def plan_contribution(
        amount_krw: int,
        commission_bps: float | None = None,
        minimum_commission_usd: float | None = None,
        fx_spread_bps: float | None = None,
    ) -> dict[str, Any]:
        return _safe_call(
            tools.plan_contribution,
            amount_krw,
            commission_bps=commission_bps,
            minimum_commission_usd=minimum_commission_usd,
            fx_spread_bps=fx_spread_bps,
        )

    @server.tool(
        name="chronos_explain_evidence",
        description="허용된 Chronos 근거 묶음을 조회한다. 임의 파일 경로나 SQL은 받지 않는다.",
        annotations=READ_ONLY,
        structured_output=True,
    )
    def explain_evidence(
        ref: Literal[
            "methodology", "thresholds", "data_quality",
            "strategy_authority", "tactics", "cash", "transition",
        ],
    ) -> dict[str, Any]:
        return _safe_call(tools.explain_evidence, ref)

    return server


def main() -> None:
    # 이 프로세스에서 만들어지는 모든 SQLite 연결을 query_only로 강제한다.
    os.environ["CHRONOS_FORCE_READ_ONLY"] = "1"
    build_server().run("stdio")


if __name__ == "__main__":
    main()
