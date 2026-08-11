"""DecisionPacket 기반 읽기 전용 Chronos 도구 서비스.

이 모듈은 임의 SQL·파일 경로·수집·주문 실행을 노출하지 않는다. 실제 데이터 접근은
기존 DB-only 판정기와 결정론 실행 계산기를 재사용하며, 반환값은 크기 제한을 통과한
JSON 객체로만 제공한다.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Callable, Literal, Mapping, Protocol

from advisor.contracts import canonical_json, normalize_json_value
from advisor.native_context import (
    MAX_NATIVE_SELECTED_CONTEXT_CHARS,
    build_native_advisor_context_bundle,
)


TOOL_SCHEMA_VERSION = "chronos.readonly_tools.v1"
MAX_TOOL_OUTPUT_CHARS = 150_000
EvidenceRef = Literal[
    "methodology",
    "thresholds",
    "data_quality",
    "strategy_authority",
    "tactics",
    "cash",
    "transition",
]
FundingSource = Literal[
    "UNSPECIFIED",
    "NEW_CONTRIBUTION",
    "EXISTING_CASH",
    "PAIRED_SELL",
]
OrderAction = Literal["BUY", "SELL"]
_EXPLICIT_SCOPE = re.compile(
    r"^\s*(?:크로노스|chronos)\s*[:：]\s*\S",
    flags=re.IGNORECASE,
)


class ExplicitScopeRequired(ValueError):
    """현재 사용자 문장이 Chronos 상담을 명시하지 않은 경우."""


def require_explicit_scope(request_text: str) -> str:
    """`크로노스:`/`CHRONOS:`로 시작하는 사용자 원문만 허용한다."""
    text = str(request_text or "").strip()
    if not text or len(text) > 2_000:
        raise ExplicitScopeRequired(
            "현재 사용자 요청 원문은 1~2000자여야 하며 '크로노스:'로 시작해야 합니다."
        )
    if not _EXPLICIT_SCOPE.match(text):
        raise ExplicitScopeRequired(
            "Chronos 도구는 현재 사용자 메시지가 '크로노스:' 또는 "
            "'CHRONOS:'로 시작할 때만 사용할 수 있습니다."
        )
    return text


class ToolOutputTooLarge(RuntimeError):
    """도구 결과가 컨텍스트 안전 한도를 넘은 경우."""


class PacketLoader(Protocol):
    def __call__(
        self,
        question: str,
        execution_request: Mapping | None = None,
    ) -> dict: ...


def _cost_overrides(
    commission_bps: float | None,
    minimum_commission_usd: float | None,
    fx_spread_bps: float | None,
) -> dict | None:
    values = {
        "commission_bps": commission_bps,
        "minimum_commission_usd": minimum_commission_usd,
        "fx_spread_bps": fx_spread_bps,
    }
    limits = {
        "commission_bps": 1_000.0,
        "minimum_commission_usd": 100.0,
        "fx_spread_bps": 5_000.0,
    }
    result = {}
    for name, raw in values.items():
        if raw is None:
            continue
        value = float(raw)
        if value < 0 or value > limits[name]:
            raise ValueError(f"{name} must be between 0 and {limits[name]:g}")
        result[name] = value
    if result:
        result["costs_configured"] = len(result) == len(values)
    return result or None


@dataclass(frozen=True)
class LivePacketLoader:
    """운영 DB를 읽기만 하여 최신 DecisionPacket을 만드는 기본 로더."""

    def __call__(
        self,
        question: str,
        execution_request: Mapping | None = None,
    ) -> dict:
        from advisor.context_builder import build_live_decision_packet
        from analyzers.execution_planner import (
            build_planning_context,
            attach_paired_tax_preview,
            parse_trade_intent,
            plan_contribution,
            plan_deep_buy_scenario,
            plan_m1_transition,
            plan_order,
            plan_paired_rebalance,
        )
        from analyzers.regime import run_regime

        regime = run_regime(save=False, allow_network_fallback=False)
        planning = build_planning_context(regime)
        intent = parse_trade_intent(question, list((planning.get("prices") or {}).keys()))
        request = dict(execution_request or {})
        if request:
            intent = {
                **intent,
                **{key: value for key, value in request.items()
                   if key != "cost_overrides"},
                "confidence": "high",
                "raw": question,
            }
        execution_plan = None

        if not request and intent.get("confidence") == "high":
            request = dict(intent)

        if request.get("kind") == "ORDER":
            cost_overrides = request.get("cost_overrides")
            if cost_overrides is None:
                from analyzers.user_constraints import load_effective_user_constraints

                cost_overrides = load_effective_user_constraints()["execution_costs"]
            execution_plan = plan_order(
                planning,
                ticker=str(request.get("ticker") or "").upper(),
                amount_krw=int(request.get("amount_krw") or 0),
                action=str(request.get("action") or "BUY").upper(),
                funding_source=str(request.get("funding_source") or "UNSPECIFIED"),
                limit_price_usd=request.get("limit_price_usd"),
                cost_overrides=cost_overrides,
            )
        elif request.get("kind") == "CONTRIBUTION":
            cost_overrides = request.get("cost_overrides")
            if cost_overrides is None:
                from analyzers.user_constraints import load_effective_user_constraints

                cost_overrides = load_effective_user_constraints()["execution_costs"]
            execution_plan = plan_contribution(
                planning,
                amount_krw=int(request.get("amount_krw") or 0),
                cost_overrides=cost_overrides,
            )
        elif request.get("kind") == "PAIRED_REBALANCE":
            cost_overrides = request.get("cost_overrides")
            if cost_overrides is None:
                from analyzers.user_constraints import load_effective_user_constraints

                cost_overrides = load_effective_user_constraints()["execution_costs"]
            execution_plan = plan_paired_rebalance(
                planning,
                source_ticker=str(request.get("source_ticker") or "").upper(),
                source_target_weight_pct=float(request.get("target_weight_pct") or 0),
                destination_ticker=str(request.get("destination_ticker") or "").upper(),
                conditional_exit=bool(request.get("conditional_exit")),
                cost_overrides=cost_overrides,
            )
            execution_plan = attach_paired_tax_preview(execution_plan, planning)
        elif request.get("kind") in {"M1_TRANSITION", "FUNDING_SHORTFALL"}:
            cost_overrides = request.get("cost_overrides")
            if cost_overrides is None:
                from analyzers.user_constraints import load_effective_user_constraints

                cost_overrides = load_effective_user_constraints()["execution_costs"]
            execution_plan = plan_m1_transition(
                planning,
                new_capital_krw=int(request.get("new_capital_krw") or 0),
                cost_overrides=cost_overrides,
            )
        elif request.get("kind") == "DEEP_BUY_SCENARIO":
            cost_overrides = request.get("cost_overrides")
            if cost_overrides is None:
                from analyzers.user_constraints import load_effective_user_constraints

                cost_overrides = load_effective_user_constraints()["execution_costs"]
            execution_plan = plan_deep_buy_scenario(
                planning,
                qqq_mdd_pct=request.get("qqq_mdd_pct"),
                available_capital_krw=int(request.get("available_capital_krw") or 0),
                cost_overrides=cost_overrides,
            )

        return build_live_decision_packet(
            question,
            regime=regime,
            planning_context=planning,
            intent=intent,
            execution_plan=execution_plan,
        )


class ChronosToolService:
    """MCP 전송 계층과 분리된 allowlist 기반 도구 구현."""

    def __init__(
        self,
        packet_loader: PacketLoader | None = None,
        *,
        max_output_chars: int = MAX_TOOL_OUTPUT_CHARS,
    ) -> None:
        self._packet_loader = packet_loader or LivePacketLoader()
        self._max_output_chars = int(max_output_chars)

    def _load(
        self,
        question: str,
        execution_request: Mapping | None = None,
    ) -> dict:
        return dict(self._packet_loader(question, execution_request))

    def _result(self, tool: str, payload: Mapping) -> dict:
        result = normalize_json_value({
            "ok": True,
            "tool_schema_version": TOOL_SCHEMA_VERSION,
            "tool": tool,
            **dict(payload),
        })
        size = len(canonical_json(result))
        if size > self._max_output_chars:
            raise ToolOutputTooLarge(
                f"tool output {size} chars exceeds {self._max_output_chars} char limit"
            )
        return result

    @staticmethod
    def _identity(packet: Mapping) -> dict:
        return dict(packet.get("identity") or {})

    def get_current_status(self, request_text: str) -> dict:
        request_text = require_explicit_scope(request_text)
        packet = self._load(request_text)
        portfolio = dict(packet.get("portfolio") or {})
        tactics = dict(packet.get("tactics") or {})
        return self._result("chronos_get_current_status", {
            "packet_identity": self._identity(packet),
            "authority": packet.get("authority") or {},
            "data_quality": packet.get("data_quality") or {},
            "market": packet.get("market") or {},
            "portfolio": {
                "as_of": portfolio.get("as_of"),
                "revision": portfolio.get("revision"),
                "total_value_usd": portfolio.get("total_value_usd"),
                "cash": portfolio.get("cash") or {},
                "holdings": portfolio.get("holdings") or [],
                "bands": portfolio.get("bands") or {},
            },
            "tactics": {
                "active_ids": tactics.get("active_ids") or [],
                "active_count": tactics.get("active_count") or 0,
            },
            "transition": packet.get("transition") or {},
            "execution": packet.get("execution") or {},
        })

    def get_advisor_context(self, request_text: str) -> dict:
        """현재 메시지의 단일 패킷과 의미 동등 ContextEnvelope를 함께 반환한다."""
        request_text = require_explicit_scope(request_text)
        packet = self._load(request_text)
        identity = self._identity(packet)
        packet_chars = len(canonical_json(packet))
        selected_budget = min(
            MAX_NATIVE_SELECTED_CONTEXT_CHARS,
            max(45_000, self._max_output_chars - packet_chars - 20_000),
        )
        bundle = build_native_advisor_context_bundle(
            question=request_text,
            decision_packet=packet,
            built_at=str(identity.get("built_at") or "unknown"),
            max_selected_context_chars=selected_budget,
        )
        return self._result("chronos_get_advisor_context", {
            "packet_identity": identity,
            "advisor_context": bundle,
        })

    def get_strategy_authority(self, request_text: str) -> dict:
        request_text = require_explicit_scope(request_text)
        packet = self._load(request_text)
        return self._result("chronos_get_strategy_authority", {
            "packet_identity": self._identity(packet),
            "authority": packet.get("authority") or {},
            "transition": packet.get("transition") or {},
            "execution_gate": (packet.get("execution") or {}).get("production_gate") or {},
        })

    def get_decision_packet(self, question: str) -> dict:
        question = require_explicit_scope(question)
        packet = self._load(question)
        return self._result("chronos_get_decision_packet", {"decision_packet": packet})

    def get_tactics(
        self,
        request_text: str,
        active_only: bool = False,
        include_evidence: bool = False,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        packet = self._load(request_text)
        tactics = dict(packet.get("tactics") or {})
        catalog = []
        for raw in tactics.get("catalog") or []:
            item = dict(raw)
            if active_only and not item.get("active"):
                continue
            if not include_evidence:
                item.pop("evidence", None)
            catalog.append(item)
        return self._result("chronos_get_tactics", {
            "packet_identity": self._identity(packet),
            "active_only": bool(active_only),
            "include_evidence": bool(include_evidence),
            "expected_count": len(tactics.get("expected_ids") or []),
            "returned_count": len(catalog),
            "active_ids": tactics.get("active_ids") or [],
            "catalog": catalog,
        })

    def plan_order(
        self,
        request_text: str,
        ticker: str,
        amount_krw: int,
        action: OrderAction = "BUY",
        funding_source: FundingSource = "UNSPECIFIED",
        limit_price_usd: float | None = None,
        commission_bps: float | None = None,
        minimum_commission_usd: float | None = None,
        fx_spread_bps: float | None = None,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        ticker = str(ticker or "").strip().upper()
        if not ticker or len(ticker) > 12 or not ticker.replace("-", "").isalnum():
            raise ValueError("ticker must be a valid 1 to 12 character symbol")
        if int(amount_krw) <= 0 or int(amount_krw) > 10_000_000_000:
            raise ValueError("amount_krw must be between 1 and 10000000000")
        costs = _cost_overrides(
            commission_bps, minimum_commission_usd, fx_spread_bps)
        request = {
            "kind": "ORDER",
            "ticker": ticker,
            "amount_krw": int(amount_krw),
            "action": action,
            "funding_source": funding_source,
            "limit_price_usd": limit_price_usd,
            "cost_overrides": costs,
        }
        packet = self._load(request_text, request)
        return self._result("chronos_plan_order", {
            "packet_identity": self._identity(packet),
            "authority": packet.get("authority") or {},
            "data_quality": packet.get("data_quality") or {},
            "execution": packet.get("execution") or {},
        })

    def plan_contribution(
        self,
        request_text: str,
        amount_krw: int,
        commission_bps: float | None = None,
        minimum_commission_usd: float | None = None,
        fx_spread_bps: float | None = None,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        if int(amount_krw) <= 0 or int(amount_krw) > 10_000_000_000:
            raise ValueError("amount_krw must be between 1 and 10000000000")
        costs = _cost_overrides(
            commission_bps, minimum_commission_usd, fx_spread_bps)
        request = {
            "kind": "CONTRIBUTION",
            "amount_krw": int(amount_krw),
            "cost_overrides": costs,
        }
        packet = self._load(request_text, request)
        return self._result("chronos_plan_contribution", {
            "packet_identity": self._identity(packet),
            "authority": packet.get("authority") or {},
            "data_quality": packet.get("data_quality") or {},
            "execution": packet.get("execution") or {},
        })

    def plan_paired_rebalance(
        self, request_text: str, source_ticker: str,
        source_target_weight_pct: float, destination_ticker: str,
        conditional_exit: bool = False,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        source = str(source_ticker or "").strip().upper()
        destination = str(destination_ticker or "").strip().upper()
        if not source or not destination or source == destination:
            raise ValueError("different source_ticker and destination_ticker are required")
        if not 0 <= float(source_target_weight_pct) < 100:
            raise ValueError("source_target_weight_pct must be between 0 and 100")
        packet = self._load(request_text, {
            "kind": "PAIRED_REBALANCE", "source_ticker": source,
            "target_weight_pct": float(source_target_weight_pct),
            "destination_ticker": destination,
            "conditional_exit": bool(conditional_exit),
        })
        return self._result("chronos_plan_paired_rebalance", {
            "packet_identity": self._identity(packet),
            "execution": packet.get("execution") or {},
        })

    def plan_m1_transition(
        self, request_text: str, new_capital_krw: int = 0,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        if int(new_capital_krw) < 0 or int(new_capital_krw) > 10_000_000_000:
            raise ValueError("new_capital_krw must be between 0 and 10000000000")
        packet = self._load(request_text, {
            "kind": "M1_TRANSITION", "new_capital_krw": int(new_capital_krw),
        })
        return self._result("chronos_plan_m1_transition", {
            "packet_identity": self._identity(packet),
            "authority": packet.get("authority") or {},
            "transition": packet.get("transition") or {},
            "execution": packet.get("execution") or {},
        })

    def plan_deep_buy_scenario(
        self, request_text: str, qqq_mdd_pct: float,
        available_capital_krw: int = 0,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        if not 0 <= abs(float(qqq_mdd_pct)) <= 100:
            raise ValueError("qqq_mdd_pct must be between -100 and 100")
        if int(available_capital_krw) < 0 or int(available_capital_krw) > 10_000_000_000:
            raise ValueError("available_capital_krw must be between 0 and 10000000000")
        packet = self._load(request_text, {
            "kind": "DEEP_BUY_SCENARIO", "qqq_mdd_pct": float(qqq_mdd_pct),
            "available_capital_krw": int(available_capital_krw),
        })
        return self._result("chronos_plan_deep_buy_scenario", {
            "packet_identity": self._identity(packet),
            "authority": packet.get("authority") or {},
            "execution": packet.get("execution") or {},
        })

    def explain_evidence(self, request_text: str, ref: EvidenceRef) -> dict:
        request_text = require_explicit_scope(request_text)
        packet = self._load(request_text)
        selectors: dict[str, Callable[[Mapping], object]] = {
            "methodology": lambda p: p.get("methodology") or {},
            "thresholds": lambda p: {
                "methodology": p.get("methodology") or {},
                "bands": (p.get("portfolio") or {}).get("bands") or {},
                "strategy_controls": (p.get("market") or {}).get("strategy_controls") or {},
            },
            "data_quality": lambda p: p.get("data_quality") or {},
            "strategy_authority": lambda p: p.get("authority") or {},
            "tactics": lambda p: p.get("tactics") or {},
            "cash": lambda p: (p.get("portfolio") or {}).get("cash") or {},
            "transition": lambda p: p.get("transition") or {},
        }
        if ref not in selectors:
            raise ValueError("unsupported evidence ref")
        return self._result("chronos_explain_evidence", {
            "packet_identity": self._identity(packet),
            "ref": ref,
            "evidence": selectors[ref](packet),
            "source_index": packet.get("evidence") or [],
        })
