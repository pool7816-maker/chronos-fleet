# ══════════════════════════════════════════════════════════════════════
# analyzers/execution_feasibility.py — Phase 35 집행 가능성 게이트
#
# 방향 신호(action_items)와 실제 주문 가능성을 분리한다. DB 읽기 전용이며
# 자동 매매·짝매도·신규 입금을 만들지 않는다.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Any

from config import EXECUTION_FEASIBILITY
from numeric_utils import finite_or_none


READY_STATES = {"READY_CASH", "READY_SELL"}


def _blocked_state(action: str, data_quality: dict | None,
                   portfolio_status: dict | None) -> tuple[str, str] | None:
    if portfolio_status and not portfolio_status.get("usable_for_actions", False):
        return "BLOCKED_SNAPSHOT", (
            portfolio_status.get("reason") or "권위 보유 스냅샷 사용 불가"
        )

    level = (data_quality or {}).get("level")
    if level in EXECUTION_FEASIBILITY["block_all_levels"]:
        return "BLOCKED_DATA", (
            (data_quality or {}).get("label") or f"데이터 품질 {level}"
        )
    if action == "BUY" and level in EXECUTION_FEASIBILITY["block_buy_levels"]:
        return "BLOCKED_NEW_BUY", (
            (data_quality or {}).get("label") or f"신규 매수 보류({level})"
        )
    return None


def assess_action(
    item: dict,
    *,
    total_value_usd: float | None,
    market_values: dict[str, float] | None,
    cash_usd: float | None,
    data_quality: dict | None = None,
    portfolio_status: dict | None = None,
) -> dict:
    """action_item 하나의 집행 가능성을 순수 계산한다."""
    action = str(item.get("action") or "").upper()
    ticker = item.get("ticker")
    base = {
        "state": "INFO",
        "executable": False,
        "funding_source_required": False,
        "required_usd": None,
        "cash_available_usd": round(float(cash_usd or 0.0), 2),
        "cash_shortfall_usd": None,
        "paired_trade_usd": None,
        "new_cash_to_target_usd": None,
        "funding_options": [],
        "reason": "정보성 지시",
    }
    if action not in ("BUY", "SELL"):
        return base

    blocked = _blocked_state(action, data_quality, portfolio_status)
    if blocked:
        state, reason = blocked
        return {**base, "state": state, "reason": reason}

    total = finite_or_none(total_value_usd)
    if total is None or total <= 0:
        return {**base, "state": "REVIEW_REQUIRED",
                "reason": "포트폴리오 평가액을 계산할 수 없음"}

    if action == "SELL":
        held = finite_or_none((market_values or {}).get(str(ticker)))
        if held is None or held <= 0:
            return {**base, "state": "REVIEW_REQUIRED",
                    "reason": "보유 평가액 또는 실물 매도 대상 확인 필요"}
        return {**base, "state": "READY_SELL", "executable": True,
                "reason": "보유 확인 완료 — 수량·세금·결제일 최종 확인 필요"}

    funding_fraction = finite_or_none(item.get("funding_fraction"))
    if funding_fraction is not None and ticker:
        if funding_fraction <= 0 or funding_fraction > 1:
            return {**base, "state": "REVIEW_REQUIRED",
                    "reason": "유효하지 않은 자금 풀 투입 비율"}
        pool_ticker = str(item.get("funding_pool") or "SGOV")
        pool_value = max(0.0, float((market_values or {}).get(pool_ticker) or 0.0))
        available = max(0.0, float(cash_usd or 0.0))
        required = (pool_value + available) * funding_fraction
        if required <= float(EXECUTION_FEASIBILITY["cash_epsilon_usd"]):
            return {**base, "state": "NO_TRADE_NEEDED",
                    "reason": f"{pool_ticker} 통합 풀 잔액 없음"}
        paired = max(0.0, required - available)
        if paired <= float(EXECUTION_FEASIBILITY["cash_epsilon_usd"]):
            return {**base, "state": "READY_CASH", "executable": True,
                    "required_usd": round(required, 2),
                    "reason": "기존 달러현금으로 자금 풀 비율 집행 가능"}
        return {
            **base,
            "state": "NEEDS_FUNDING_SOURCE",
            "funding_source_required": True,
            "required_usd": round(required, 2),
            "cash_shortfall_usd": round(paired, 2),
            "paired_trade_usd": round(paired, 2),
            "funding_options": ["PAIRED_SELL", "NEXT_CONTRIBUTION_WAIT"],
            "reason": f"{pool_ticker} 통합 풀 매도 대상·수량 확인 필요",
        }

    target_pct = finite_or_none(item.get("target_pct"))
    current_mv = finite_or_none((market_values or {}).get(str(ticker)))
    if target_pct is None or current_mv is None or not ticker:
        return {**base, "state": "REVIEW_REQUIRED",
                "reason": "목표 비중 또는 실물 매수 대상 확인 필요"}

    target_frac = target_pct / 100.0
    if target_frac <= 0 or target_frac >= 1:
        return {**base, "state": "REVIEW_REQUIRED",
                "reason": "유효하지 않은 목표 비중"}

    required = max(0.0, total * target_frac - current_mv)
    available = max(0.0, float(cash_usd or 0.0))
    eps = float(EXECUTION_FEASIBILITY["cash_epsilon_usd"])
    if required <= eps:
        return {**base, "state": "NO_TRADE_NEEDED",
                "reason": "현재 평가액 기준 목표 도달"}
    if available + eps >= required:
        return {
            **base,
            "state": "READY_CASH",
            "executable": True,
            "required_usd": round(required, 2),
            "reason": "기존 달러현금으로 목표 비중까지 집행 가능",
        }

    shortfall = required - available
    # 신규 현금만으로 목표비중에 도달할 때 분모도 커지는 효과를 반영한다.
    new_cash = max(0.0, (target_frac * total - current_mv) / (1.0 - target_frac))
    return {
        **base,
        "state": "NEEDS_FUNDING_SOURCE",
        "funding_source_required": True,
        "required_usd": round(required, 2),
        "cash_shortfall_usd": round(shortfall, 2),
        "paired_trade_usd": round(required, 2),
        "new_cash_to_target_usd": round(new_cash, 2),
        "funding_options": ["NEW_CONTRIBUTION", "PAIRED_SELL", "NEXT_CONTRIBUTION_WAIT"],
        "reason": "현금 부족 — 신규 적립·짝매도·다음 적립 대기 중 사령관 지정 필요",
    }


def _load_context() -> dict:
    from analyzers.exposure import _load_cash_usd
    from database import load_authoritative_portfolio_snapshot

    auth = load_authoritative_portfolio_snapshot()
    rows = auth.get("daily_rows", []) if auth.get("found") else []
    market_values = {
        str(r["ticker"]): float(r["market_value_usd"])
        for r in rows
        if r.get("ticker") and finite_or_none(r.get("market_value_usd")) is not None
    }
    cash_usd = float(_load_cash_usd())
    total = sum(market_values.values()) + cash_usd
    return {
        "market_values": market_values,
        "cash_usd": cash_usd,
        "total_value_usd": total,
    }


def evaluate_action_items(
    action_items: list[dict],
    *,
    data_quality: dict | None = None,
    portfolio_status: dict | None = None,
    context: dict | None = None,
) -> dict:
    """지시 목록을 평가하고 각 item에 ``execution`` 메타데이터를 붙인다."""
    context = context or _load_context()
    states: dict[str, int] = {}
    evaluated = []
    for item in action_items:
        if not isinstance(item, dict):
            continue
        result = assess_action(
            item,
            total_value_usd=context.get("total_value_usd"),
            market_values=context.get("market_values"),
            cash_usd=context.get("cash_usd"),
            data_quality=data_quality,
            portfolio_status=portfolio_status,
        )
        item["execution"] = result
        evaluated.append(result)
        states[result["state"]] = states.get(result["state"], 0) + 1
    return {
        "observation_only": True,
        "trade_linked": False,
        "total_value_usd": round(float(context.get("total_value_usd") or 0.0), 2),
        "cash_usd": round(float(context.get("cash_usd") or 0.0), 2),
        "states": states,
        "items": evaluated,
    }
