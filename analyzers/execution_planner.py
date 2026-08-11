# ══════════════════════════════════════════════════════════════════════
# analyzers/execution_planner.py — Phase 36 가상주문·월 적립 계산기
#
# 자동 주문을 만들지 않는 순수 계산 계층. 방향 신호와 주문 가능성을 분리하고,
# 데이터/권위/판정 게이트가 닫히면 수량을 생성하지 않는다.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Any

from config import ORDER_PLANNER, PORTFOLIO_TICKERS
from numeric_utils import finite_or_none


BLOCKED_STATES = {
    "BLOCKED_DATA", "BLOCKED_NEW_BUY", "BLOCKED_SNAPSHOT", "BLOCKED_JUDGE",
    "BLOCKED_STRATEGY", "BLOCKED_CASH", "BLOCKED_POLICY_AUTHORITY",
    "BLOCKED_POLICY_ENGINE",
}


def parse_krw_amount(text: str) -> int | None:
    """'100만원', '1.5억', '1,000,000원'을 원 단위 정수로 변환."""
    compact = str(text or "").replace(",", "")
    patterns = (
        (r"(\d+(?:\.\d+)?)\s*억(?:원)?", 100_000_000),
        (r"(\d+(?:\.\d+)?)\s*만(?:원)?", 10_000),
        (r"(\d+(?:\.\d+)?)\s*천(?:원)", 1_000),
        (r"(\d+(?:\.\d+)?)\s*원", 1),
    )
    for pattern, multiplier in patterns:
        match = re.search(pattern, compact)
        if match:
            return int(float(match.group(1)) * multiplier)
    return None


def parse_trade_intent(text: str, known_tickers: list[str] | None = None) -> dict:
    """ASK의 대표적인 한국어 주문·적립 문장을 보수적으로 구조화한다."""
    raw = str(text or "")
    upper = raw.upper()
    tickers = known_tickers or [p["ticker"] for p in PORTFOLIO_TICKERS]
    ticker = next(
        (t for t in sorted(tickers, key=len, reverse=True)
         if re.search(rf"(?<![A-Z0-9]){re.escape(t.upper())}(?![A-Z0-9])", upper)),
        None,
    )
    amount = parse_krw_amount(raw)
    contribution = bool(re.search(r"월\s*적립|적립금|적립|입금|추가\s*납입", raw))
    buy = bool(re.search(r"매수|사려고|살까|살래|사면|사고\s*싶|구매", raw))
    sell = bool(re.search(r"매도|팔려고|팔까|팔면|정리", raw))
    if contribution:
        kind, action = "CONTRIBUTION", "BUY"
    elif ticker and (buy or sell):
        kind, action = "ORDER", ("SELL" if sell and not buy else "BUY")
    else:
        kind, action = None, None
    funding = (
        "NEW_CONTRIBUTION" if contribution or re.search(r"새\s*돈|신규\s*자금", raw)
        else "EXISTING_CASH" if re.search(r"현금으로|보유\s*현금", raw)
        else "PAIRED_SELL" if re.search(r"짝\s*매도|팔아서", raw)
        else "UNSPECIFIED"
    )
    limit_match = re.search(
        r"(?:지정가\s*)?\$?\s*(\d+(?:\.\d+)?)\s*(?:달러|USD)(?:\s*지정가)?",
        raw,
        re.IGNORECASE,
    )
    return {
        "kind": kind,
        "action": action,
        "ticker": ticker,
        "amount_krw": amount,
        "funding_source": funding,
        "limit_price_usd": float(limit_match.group(1)) if limit_match else None,
        "confidence": "high" if kind and amount and (ticker or contribution) else "low",
        "raw": raw,
    }


def _costs(overrides: dict | None = None) -> dict:
    cfg = dict(ORDER_PLANNER)
    if overrides is not None:
        cfg.update(overrides)
    return cfg


def _commission(notional_usd: float, cfg: dict) -> float:
    from analyzers.user_constraints import estimate_commission_usd

    return estimate_commission_usd(notional_usd, cfg)


def _max_whole_shares(budget_usd: float, price_usd: float, cfg: dict,
                      notional_cap_usd: float | None = None) -> int:
    if budget_usd <= 0 or price_usd <= 0:
        return 0
    cap = budget_usd if notional_cap_usd is None else min(
        budget_usd, max(0.0, notional_cap_usd))
    qty = max(0, int(math.floor(cap / price_usd)))
    while qty > 0:
        notional = qty * price_usd
        if notional <= cap + 1e-9 and notional + _commission(notional, cfg) <= budget_usd + 1e-9:
            break
        qty -= 1
    return qty


def _gate(context: dict, action: str = "BUY", ticker: str | None = None) -> dict | None:
    status = context.get("portfolio_status") or {}
    if status and not status.get("usable_for_actions", False):
        return {"state": "BLOCKED_SNAPSHOT",
                "reason": status.get("reason") or "권위 보유 스냅샷 사용 불가"}
    if context.get("actions_usable") is False:
        return {"state": "BLOCKED_JUDGE",
                "reason": "행동 영향 판정 일부 실패 — fail-closed"}
    cash_status = context.get("cash_reconciliation") or {}
    if action == "BUY" and cash_status and not cash_status.get("settlement_ready", False):
        return {
            "state": "BLOCKED_CASH",
            "reason": cash_status.get("reason") or "브로커 현금·결제가능액 재확인 필요",
        }
    cash = finite_or_none(context.get("cash_usd"))
    if action == "BUY" and cash is not None and cash < -0.01:
        return {
            "state": "BLOCKED_CASH",
            "reason": (
                f"달러 현금 원장 ${cash:,.2f} — 미수·증거금 또는 대사 오류를 "
                "해소하기 전 신규 매수 보류"),
        }
    dq = context.get("data_quality") or {}
    level = dq.get("level")
    if level == "blocked":
        return {"state": "BLOCKED_DATA",
                "reason": dq.get("label") or "critical 데이터 신뢰도 차단"}
    if action == "BUY" and level == "hold_new_buys":
        return {"state": "BLOCKED_NEW_BUY",
                "reason": dq.get("label") or "신규 매수 보류"}
    if action == "BUY":
        controls = context.get("strategy_controls") or {}
        ticker = str(ticker or "").upper()
        parking = str(controls.get("parking_ticker") or "SGOV").upper()
        if ticker != parking:
            if controls.get("block_all_risk_buys"):
                return {
                    "state": "BLOCKED_STRATEGY",
                    "reason": "; ".join(controls.get("reasons") or [])
                              or "현행 전략이 위험자산 신규 매수를 보류",
                }
            if ticker in set(controls.get("blocked_buy_tickers") or []):
                return {
                    "state": "BLOCKED_STRATEGY",
                    "reason": "; ".join(controls.get("reasons") or [])
                              or f"현행 전략이 {ticker} 신규 매수를 보류",
                }
            # 평시가 아니면 현재 action_items에 명시된 전술 BUY만 계산한다.
            if context.get("priority") != 4:
                allowed = set(controls.get("explicit_buy_tickers") or [])
                if ticker not in allowed:
                    return {
                        "state": "BLOCKED_STRATEGY",
                        "reason": (
                            "전시/경보에서는 현재 action_items에 명시된 매수만 "
                            "계산 가능"),
                    }
    return None


def _exposure(market_values: dict[str, float], cash_usd: float) -> dict:
    total = sum(market_values.values()) + cash_usd
    if total <= 0:
        return {"available": False, "reason": "총 평가액 0"}
    weights = {t: mv / total * 100 for t, mv in market_values.items()}
    from analyzers.exposure import compute_exposure
    return compute_exposure(weights=weights, cash_pct=cash_usd / total * 100)


def _blocked_result(gate: dict, *, kind: str, amount_krw: int | None = None,
                    ticker: str | None = None) -> dict:
    return {
        "kind": kind,
        "state": gate["state"],
        "executable": False,
        "reason": gate["reason"],
        "ticker": ticker,
        "amount_krw": amount_krw,
        "orders": [],
        "conditional_only": True,
    }


def _effective_fx(amount_krw: int, fx_rate: float, cfg: dict) -> tuple[float, float]:
    effective = fx_rate * (1.0 + float(cfg.get("fx_spread_bps") or 0.0) / 10_000)
    return effective, amount_krw / effective


def plan_order(
    context: dict,
    *,
    ticker: str,
    amount_krw: int,
    action: str = "BUY",
    funding_source: str = "UNSPECIFIED",
    limit_price_usd: float | None = None,
    cost_overrides: dict | None = None,
) -> dict:
    """단일 가상 주문의 정수 수량·비용·사후 비중을 계산한다."""
    action = str(action or "BUY").upper()
    gate = _gate(context, action, ticker)
    if gate:
        return _blocked_result(
            gate, kind="ORDER", amount_krw=amount_krw, ticker=ticker)

    cfg = _costs(cost_overrides)
    fx = finite_or_none(context.get("fx_rate"))
    price = finite_or_none(limit_price_usd)
    if price is None:
        price = finite_or_none((context.get("prices") or {}).get(ticker))
    if not amount_krw or amount_krw <= 0:
        return _blocked_result(
            {"state": "NEEDS_INPUT", "reason": "원화 주문 금액 필요"},
            kind="ORDER", amount_krw=amount_krw, ticker=ticker)
    if fx is None or fx <= 0 or price is None or price <= 0:
        return _blocked_result(
            {"state": "NEEDS_INPUT", "reason": "유효한 환율·가격 필요"},
            kind="ORDER", amount_krw=amount_krw, ticker=ticker)
    if action != "BUY":
        return _blocked_result(
            {"state": "REVIEW_REQUIRED", "reason": "SELL 가상주문은 보유 수량·세금 로트 지정 필요"},
            kind="ORDER", amount_krw=amount_krw, ticker=ticker)

    effective_fx, requested_usd = _effective_fx(amount_krw, fx, cfg)
    cash = float(context.get("cash_usd") or 0.0)
    mvs = {str(k): float(v) for k, v in (context.get("market_values") or {}).items()}
    total_before = float(context.get("total_value_usd") or (sum(mvs.values()) + cash))
    contribution = funding_source == "NEW_CONTRIBUTION"
    budget_usd = requested_usd
    if funding_source == "EXISTING_CASH":
        budget_usd = min(requested_usd, max(0.0, cash))

    post_total_for_cap = total_before + (requested_usd if contribution else 0.0)
    band = (context.get("bands") or {}).get(ticker) or {}
    max_pct = finite_or_none(band.get("max_pct"))
    current_mv = float(mvs.get(ticker, 0.0))
    cap_room = None
    if max_pct is not None:
        cap_room = max(0.0, post_total_for_cap * max_pct / 100.0 - current_mv)
    qty = _max_whole_shares(budget_usd, price, cfg, cap_room)
    notional = qty * price
    fee = _commission(notional, cfg)
    cost = notional + fee

    post_mvs = dict(mvs)
    post_mvs[ticker] = current_mv + notional
    if contribution:
        post_cash = cash + requested_usd - cost
        post_total = sum(post_mvs.values()) + post_cash
        post_exposure = _exposure(post_mvs, post_cash)
    elif funding_source == "PAIRED_SELL":
        # 매도 대상이 정해지기 전에는 팩터 노출을 계산할 수 없다. 다만 동일
        # 금액의 다른 자산을 팔아 조달한다는 조건에서 총자산과 매수 후 비중은
        # 계산할 수 있다(수수료만 순자산에서 차감).
        post_cash = cash
        post_total = max(0.0, total_before - fee)
        post_exposure = {
            "available": False,
            "reason": "짝매도 대상 미지정 — 사후 팩터 노출 계산 불가",
        }
    else:
        post_cash = cash - cost
        post_total = sum(post_mvs.values()) + post_cash
        post_exposure = (
            _exposure(post_mvs, post_cash)
            if funding_source == "EXISTING_CASH"
            else {"available": False, "reason": "자금 출처 미지정"}
        )
    post_weight = post_mvs[ticker] / post_total * 100 if post_total > 0 else None

    if qty <= 0:
        state = "CAP_BLOCKED" if cap_room is not None and cap_room < price else "NO_WHOLE_SHARE"
        reason = ("실효 상한까지 1주 매수 여력 없음" if state == "CAP_BLOCKED"
                  else "예산으로 정수 1주를 매수할 수 없음")
    elif funding_source == "UNSPECIFIED":
        state, reason = "NEEDS_FUNDING_SOURCE", "신규 적립·기존 현금·짝매도 중 자금 출처 지정 필요"
    elif funding_source == "EXISTING_CASH" and requested_usd > cash + 1e-9:
        state, reason = "NEEDS_FUNDING_SOURCE", "보유 달러현금이 요청 금액보다 부족"
    elif funding_source == "PAIRED_SELL":
        state, reason = "NEEDS_FUNDING_SOURCE", "짝매도 대상·금액·세금 로트 지정 필요"
    elif not cfg.get("costs_configured"):
        state, reason = "REVIEW_REQUIRED_COSTS", "증권사 수수료·환전 스프레드 미설정 — 추정 계산"
    else:
        state, reason = "READY_PLAN", "데이터·보유·자금·한도·비용 확인 완료"

    return {
        "kind": "ORDER",
        "state": state,
        "executable": state == "READY_PLAN",
        "reason": reason,
        "ticker": ticker,
        "action": action,
        "funding_source": funding_source,
        "weight_assumption": (
            "NEW_CONTRIBUTION" if contribution
            else "PAIRED_SELL_SAME_VALUE" if funding_source == "PAIRED_SELL"
            else "NO_NEW_CAPITAL"
        ),
        "funding_options": [
            "NEW_CONTRIBUTION", "EXISTING_CASH",
            "PAIRED_SELL", "NEXT_CONTRIBUTION_WAIT",
        ],
        "amount_krw": int(amount_krw),
        "fx_rate": round(fx, 4),
        "effective_fx_rate": round(effective_fx, 4),
        "fx_asof": context.get("fx_asof"),
        "required_usd": round(requested_usd, 2),
        "cash_available_usd": round(cash, 2),
        "cash_shortfall_usd": round(max(0.0, requested_usd - cash), 2),
        "paired_trade_usd": round(cost, 2),
        "price_usd": round(price, 4),
        "price_asof": (context.get("price_asof") or {}).get(ticker),
        "quantity": qty,
        "notional_usd": round(notional, 2),
        "commission_usd": round(fee, 2),
        "total_cost_usd": round(cost, 2),
        "cash_before_usd": round(cash, 2),
        "cash_after_usd": round(post_cash, 2),
        "weight_before_pct": round(current_mv / total_before * 100, 2) if total_before else None,
        "weight_after_pct": round(post_weight, 2) if post_weight is not None else None,
        "effective_max_pct": round(max_pct, 2) if max_pct is not None else None,
        "cap_room_usd": round(cap_room, 2) if cap_room is not None else None,
        "post_exposure": post_exposure,
        "costs_configured": bool(cfg.get("costs_configured")),
        "conditional_only": state != "READY_PLAN",
    }


def _allocate(
    ticker: str,
    *,
    budget_usd: float,
    notional_cap_usd: float,
    prices: dict,
    cfg: dict,
    stage: str,
) -> dict:
    price = finite_or_none(prices.get(ticker))
    if price is None or price <= 0:
        return {"ticker": ticker, "stage": stage, "quantity": 0,
                "notional_usd": 0.0, "commission_usd": 0.0,
                "total_cost_usd": 0.0, "reason": "가격 없음"}
    qty = _max_whole_shares(budget_usd, price, cfg, notional_cap_usd)
    notional = qty * price
    fee = _commission(notional, cfg)
    return {
        "ticker": ticker,
        "stage": stage,
        "quantity": qty,
        "price_usd": round(price, 4),
        "notional_usd": round(notional, 2),
        "commission_usd": round(fee, 2),
        "total_cost_usd": round(notional + fee, 2),
    }


def plan_contribution(
    context: dict,
    *,
    amount_krw: int,
    cost_overrides: dict | None = None,
) -> dict:
    """§2-A Step 0 밴드 충전 → Step 1 70/30 월 적립을 정수 수량화."""
    controls = context.get("strategy_controls") or {}
    parking_ticker = str(controls.get("parking_ticker") or "SGOV").upper()
    # 전략이 위험자산을 막아도 SGOV 파킹 계산은 허용한다. 데이터·보유·판정
    # 게이트는 동일하게 유지한다.
    gate = _gate(context, "BUY", parking_ticker)
    if gate:
        return _blocked_result(gate, kind="CONTRIBUTION", amount_krw=amount_krw)
    cfg = _costs(cost_overrides)
    fx = finite_or_none(context.get("fx_rate"))
    if not amount_krw or amount_krw <= 0 or fx is None or fx <= 0:
        return _blocked_result(
            {"state": "NEEDS_INPUT", "reason": "적립 원화 금액과 유효 환율 필요"},
            kind="CONTRIBUTION", amount_krw=amount_krw)

    effective_fx, contribution_usd = _effective_fx(amount_krw, fx, cfg)
    mvs = {str(k): float(v) for k, v in (context.get("market_values") or {}).items()}
    prices = context.get("prices") or {}
    cash_before = float(context.get("cash_usd") or 0.0)
    total_before = float(context.get("total_value_usd") or (sum(mvs.values()) + cash_before))
    total_for_targets = total_before + contribution_usd
    parsed_park_pct = finite_or_none(controls.get("contribution_park_pct"))
    park_pct = min(1.0, max(0.0, parsed_park_pct or 0.0))
    if controls.get("block_all_risk_buys"):
        park_pct = 1.0
    park_budget = contribution_usd * park_pct
    remaining = contribution_usd - park_budget
    blocked_tickers = set(controls.get("blocked_buy_tickers") or [])
    orders: list[dict] = []

    # Step 0: 평시 밴드 미달 자산을 목표 비중까지, 상대 부족률 큰 순서로 충전.
    deficits = []
    if context.get("priority") == 4:
        for ticker, band in (context.get("bands") or {}).items():
            if ticker in blocked_tickers:
                continue
            min_pct = finite_or_none(band.get("min_pct"))
            target_pct = finite_or_none(band.get("target_pct"))
            cur_mv = float(mvs.get(ticker, 0.0))
            cur_pct = cur_mv / total_before * 100 if total_before > 0 else 0.0
            if min_pct is not None and target_pct is not None and cur_pct < min_pct:
                gap = max(0.0, total_for_targets * target_pct / 100.0 - cur_mv)
                deficits.append((
                    (target_pct - cur_pct) / max(target_pct, 1e-9),
                    ticker, gap,
                ))
    for _relative_gap, ticker, gap in sorted(deficits, reverse=True):
        if remaining <= 0:
            break
        order = _allocate(
            ticker, budget_usd=remaining, notional_cap_usd=gap,
            prices=prices, cfg=cfg, stage="STEP0_BAND",
        )
        if order["quantity"] > 0:
            orders.append(order)
            remaining -= order["total_cost_usd"]
            mvs[ticker] = mvs.get(ticker, 0.0) + order["notional_usd"]

    # Step 1: 남은 금액 70/30. rank1 미사용분은 rank2, 이후 후보로 순환.
    if remaining > 0:
        ranks = list(context.get("momentum_rank") or [])
        if not ranks:
            split = context.get("accumulation_split") or {}
            ranks = [x.get("ticker") for x in (split.get("rank1") or {},
                                                split.get("rank2") or {})
                     if isinstance(x, dict) and x.get("ticker")]
        ranks = [ticker for ticker in ranks if ticker not in blocked_tickers]
        stage_budget = remaining
        carry = 0.0
        for idx, ticker in enumerate(ranks):
            if not ticker or remaining <= 0:
                continue
            requested = (
                stage_budget * 0.70 if idx == 0
                else stage_budget * 0.30 + carry if idx == 1
                else remaining
            )
            requested = min(requested, remaining)
            band = (context.get("bands") or {}).get(ticker) or {}
            max_pct = finite_or_none(band.get("max_pct"))
            cap_room = remaining
            if max_pct is not None:
                cap_room = max(
                    0.0,
                    total_for_targets * max_pct / 100.0 - float(mvs.get(ticker, 0.0)),
                )
            order = _allocate(
                ticker, budget_usd=remaining,
                notional_cap_usd=min(requested, cap_room),
                prices=prices, cfg=cfg, stage="STEP1_70_30",
            )
            spent = order["total_cost_usd"]
            if order["quantity"] > 0:
                orders.append(order)
                remaining -= spent
                mvs[ticker] = mvs.get(ticker, 0.0) + order["notional_usd"]
            carry = max(0.0, requested - spent)

    # 전략 파킹분은 위험자산 잔여와 섞지 않는다. 1주 미만/가격 누락이면
    # 현금으로 남겨 파킹 미완료를 명시한다.
    park_remaining = park_budget
    if park_budget > 0:
        park_order = _allocate(
            parking_ticker,
            budget_usd=park_budget,
            notional_cap_usd=park_budget,
            prices=prices,
            cfg=cfg,
            stage="STRATEGY_PARK",
        )
        if park_order["quantity"] > 0:
            orders.append(park_order)
            park_remaining -= park_order["total_cost_usd"]
            mvs[parking_ticker] = (
                mvs.get(parking_ticker, 0.0) + park_order["notional_usd"])

    unallocated = max(0.0, remaining) + max(0.0, park_remaining)
    cash_after = cash_before + unallocated
    post_total = sum(mvs.values()) + cash_after
    for order in orders:
        order["weight_after_pct"] = round(
            mvs[order["ticker"]] / post_total * 100, 2) if post_total > 0 else None

    if park_budget > 0 and not any(
            order.get("stage") == "STRATEGY_PARK" for order in orders):
        state, reason = "REVIEW_REQUIRED_PARKING", (
            f"전략상 {parking_ticker} 파킹 필요하나 가격/정수 수량 확인 불가")
    elif not orders:
        state, reason = "NO_WHOLE_SHARE", "적립금으로 유효 후보 정수 1주를 매수할 수 없음"
    elif not cfg.get("costs_configured"):
        state, reason = "REVIEW_REQUIRED_COSTS", "증권사 수수료·환전 스프레드 미설정 — 추정 계산"
    else:
        state, reason = (
            "READY_PLAN",
            "전략 게이트→Step 0→Step 1·파킹·정수 수량·한도·비용 확인 완료",
        )
    return {
        "kind": "CONTRIBUTION",
        "state": state,
        "executable": state == "READY_PLAN",
        "reason": reason,
        "funding_source": "NEW_CONTRIBUTION",
        "funding_options": ["NEW_CONTRIBUTION", "NEXT_CONTRIBUTION_WAIT"],
        "amount_krw": int(amount_krw),
        "fx_rate": round(fx, 4),
        "effective_fx_rate": round(effective_fx, 4),
        "fx_asof": context.get("fx_asof"),
        "contribution_usd": round(contribution_usd, 2),
        "required_usd": round(contribution_usd, 2),
        "cash_available_usd": round(contribution_usd, 2),
        "cash_shortfall_usd": 0.0,
        "cash_before_usd": round(cash_before, 2),
        "orders": orders,
        "unallocated_usd": round(unallocated, 2),
        "strategy_controls": controls,
        "strategy_park_pct": round(park_pct, 4),
        "strategy_park_usd": round(park_budget, 2),
        "strategy_park_ticker": parking_ticker,
        "cash_after_usd": round(cash_after, 2),
        "post_exposure": _exposure(mvs, cash_after),
        "costs_configured": bool(cfg.get("costs_configured")),
        "conditional_only": state != "READY_PLAN",
    }


def build_planning_context(regime_result: dict) -> dict:
    """운영 DB를 읽어 순수 계산기에 전달할 권위 스냅샷을 만든다."""
    from analyzers.exposure import _load_cash_usd
    from analyzers.regime import _get_asset_band
    from analyzers.cash_reconciliation import evaluate_cash_reconciliation
    from database import (
        get_connection,
        load_authoritative_portfolio_snapshot,
        load_cash_ledger_evidence,
        load_latest_strategy_policy_snapshot,
        load_latest_strategy_cash_reconciliation,
        load_strategy_migration_state,
    )

    auth = load_authoritative_portfolio_snapshot()
    rows = auth.get("daily_rows", []) if auth.get("found") else []
    mvs = {
        str(r["ticker"]): float(r["market_value_usd"])
        for r in rows
        if r.get("ticker") and finite_or_none(r.get("market_value_usd")) is not None
    }
    prices = {
        str(r["ticker"]): float(r["current_price"])
        for r in rows
        if r.get("ticker") and finite_or_none(r.get("current_price")) is not None
    }
    price_asof = {
        str(r["ticker"]): auth.get("price_asof") or auth.get("date")
        for r in rows if r.get("ticker")
    }
    ledger_cash = float(_load_cash_usd())
    broker_cash = load_latest_strategy_cash_reconciliation()
    cash_evidence = load_cash_ledger_evidence()
    cash_status = evaluate_cash_reconciliation(
        broker_cash,
        portfolio_date=auth.get("date"),
        ledger_cash_usd=ledger_cash,
        latest_cash_event=cash_evidence.get("latest_cash_event"),
    )
    accounting_cash = (
        float(broker_cash["cash_usd"])
        if cash_status.get("accounting_ready") else ledger_cash
    )
    cash = (
        float(broker_cash["settled_cash_available_usd"])
        if cash_status.get("settlement_ready") else accounting_cash
    )
    total = sum(mvs.values()) + accounting_cash

    fx_rate = fx_asof = None
    momentum_rows = []
    with get_connection() as con:
        row = con.execute("""
            SELECT mi.value, COALESCE(im.observation_date, mi.date)
            FROM market_indicators mi
            LEFT JOIN indicator_meta im
              ON im.date=mi.date AND im.keyword=mi.keyword
            WHERE mi.keyword='USD/KRW' AND mi.value IS NOT NULL
            ORDER BY mi.date DESC LIMIT 1
        """).fetchone()
        if row:
            fx_rate, fx_asof = finite_or_none(row[0]), row[1]
        core = [p["ticker"] for p in PORTFOLIO_TICKERS if p.get("weight", 0) > 0]
        if core:
            momentum_rows = con.execute("""
                SELECT ticker, ret_1m FROM portfolio_etf
                WHERE date=(SELECT MAX(date) FROM portfolio_etf)
                  AND ticker IN ({}) AND ret_1m IS NOT NULL
                ORDER BY ret_1m DESC
            """.format(",".join("?" for _ in core)), core).fetchall()

    hg_active = bool((regime_result.get("hourglass") or {}).get("active"))
    infl_state = (regime_result.get("inflation_special") or {}).get("stage", "off")
    bubble_max = (regime_result.get("bubble_layer1") or {}).get("qld_max")
    bands = {}
    for asset in PORTFOLIO_TICKERS:
        if asset.get("weight", 0) <= 0:
            continue
        ticker = asset["ticker"]
        min_dec, max_dec, label = _get_asset_band(
            ticker, asset, infl_state, hg_active, bubble_qld_max=bubble_max)
        bands[ticker] = {
            "min_pct": min_dec * 100,
            "target_pct": asset["weight"] * 100,
            "max_pct": max_dec * 100,
            "max_label": label,
        }
    # §2-E 조건부 컷로스의 실제 30/20↔25/15 목표를 ASK 사후비중 상한과
    # 동일하게 유지한다.
    cutloss = regime_result.get("cutloss") or {}
    if "QLD" in bands and cutloss.get("status") in ("cutloss_1", "cutloss_2"):
        target_key = (
            "tier2_target" if cutloss.get("status") == "cutloss_2"
            else "tier1_target")
        cut_cap = finite_or_none(cutloss.get(target_key))
        if cut_cap is not None and cut_cap < bands["QLD"]["max_pct"]:
            bands["QLD"]["max_pct"] = cut_cap
            bands["QLD"]["max_label"] = (
                f"§2-E {cutloss.get('mode', 'peacetime')} 컷로스")

    momentum_rank = [
        ticker for ticker, _ret in momentum_rows
        if (mvs.get(ticker, 0.0) / total * 100 if total > 0 else 0.0)
        < (bands.get(ticker) or {}).get("max_pct", 100.0)
    ]

    from analyzers.strategy_controls import build_strategy_controls
    controls = build_strategy_controls(regime_result)
    try:
        from analyzers.strategy_transition import resolve_strategy_authority
        from analyzers.adaptive_engine import adaptive_runtime_contract

        strategy_authority = resolve_strategy_authority(
            load_latest_strategy_policy_snapshot(),
            load_strategy_migration_state(),
        )
        policy_runtime = adaptive_runtime_contract(strategy_authority)
    except Exception as exc:
        strategy_authority = {
            "production_policy_version": "legacy_v5",
            "adaptive_live": False,
            "orders_enabled": False,
        }
        policy_runtime = {
            "state": "BLOCKED_POLICY_AUTHORITY",
            "reason": f"전략 권한 조회 실패: {type(exc).__name__}",
            "legacy_fallback_allowed": False,
        }
    return {
        "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "portfolio_asof": auth.get("date"),
        "portfolio_revision": auth.get("source_revision"),
        "portfolio_status": regime_result.get("portfolio_status"),
        "actions_usable": regime_result.get("actions_usable", True),
        "data_quality": regime_result.get("data_quality"),
        "priority": regime_result.get("priority"),
        "qqq_mdd": regime_result.get("qqq_mdd"),
        "action_items": regime_result.get("action_items") or [],
        "crisis_scenario": regime_result.get("crisis_scenario") or {},
        "annex_d_4tier": regime_result.get("annex_d_4tier") or {},
        "skew_divergence": regime_result.get("skew_divergence") or {},
        "vix_move_joint": regime_result.get("vix_move_joint") or {},
        "cash_usd": round(cash, 2),
        "cash_accounting_usd": round(accounting_cash, 2),
        "cash_reconciliation": cash_status,
        "total_value_usd": round(total, 2),
        "market_values": mvs,
        "prices": prices,
        "price_asof": price_asof,
        "fx_rate": fx_rate,
        "fx_asof": fx_asof,
        "bands": bands,
        "accumulation_split": regime_result.get("accumulation_split"),
        "momentum_rank": momentum_rank,
        "strategy_controls": controls,
        "strategy_authority": strategy_authority,
        "policy_runtime": policy_runtime,
    }


def _policy_engine_gate(context: dict) -> dict | None:
    """adaptive가 선택됐는데 전용 live planner가 없으면 legacy 혼용을 차단한다."""
    runtime = context.get("policy_runtime") or {}
    runtime_state = str(runtime.get("state") or "")
    if runtime_state.startswith("BLOCKED_"):
        return {
            "state": runtime_state,
            "reason": runtime.get("reason") or "전략 권한 또는 실행 엔진 상태를 확인할 수 없음",
        }
    authority = context.get("strategy_authority") or {}
    selected = str(authority.get("production_policy_version") or "legacy_v5")
    if selected == "legacy_v5":
        return None
    return {
        "state": "BLOCKED_POLICY_ENGINE",
        "reason": runtime.get("reason") or (
            f"{selected} 전용 live 주문 계산기가 승격되지 않아 legacy 계산을 사용하지 않음"),
    }


def plan_order_for_policy(context: dict, **kwargs) -> dict:
    """선택된 생산 정책에 맞는 주문 계산기로 라우팅한다.

    현재 adaptive는 그림자 전용이므로 정책 플래그가 잘못 켜지면 주문 계산을
    차단한다. legacy로의 silent fallback은 하지 않는다.
    """
    gate = _policy_engine_gate(context)
    if gate:
        return _blocked_result(
            gate,
            kind="ORDER",
            amount_krw=kwargs.get("amount_krw"),
            ticker=kwargs.get("ticker"),
        )
    return plan_order(context, **kwargs)


def plan_contribution_for_policy(context: dict, **kwargs) -> dict:
    """선택된 생산 정책에 맞는 월 적립 계산기로 라우팅한다."""
    gate = _policy_engine_gate(context)
    if gate:
        return _blocked_result(
            gate,
            kind="CONTRIBUTION",
            amount_krw=kwargs.get("amount_krw"),
        )
    return plan_contribution(context, **kwargs)
