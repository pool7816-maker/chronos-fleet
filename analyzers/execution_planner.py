# ══════════════════════════════════════════════════════════════════════
# analyzers/execution_planner.py — Phase 36 가상주문·월 적립 계산기
#
# 자동 주문을 만들지 않는 순수 계산 계층. 방향 신호와 주문 가능성을 분리하고,
# 데이터/권위/판정 게이트가 닫히면 수량을 생성하지 않는다.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import math
import re
import json
from datetime import date, datetime
from typing import Any, Mapping

from config import (
    ADAPTIVE_GROWTH_POLICY,
    LIVE_STRATEGY_POLICY,
    ORDER_PLANNER,
    PORTFOLIO_TICKERS,
)
from numeric_utils import finite_or_none
from strategy_registry import destination_asset_tickers, destination_strategic_tickers


BLOCKED_STATES = {
    "BLOCKED_DATA", "BLOCKED_NEW_BUY", "BLOCKED_SNAPSHOT", "BLOCKED_JUDGE",
    "BLOCKED_STRATEGY", "BLOCKED_CASH", "BLOCKED_POLICY_AUTHORITY",
    "BLOCKED_POLICY_ENGINE", "BLOCKED_POLICY_ACCOUNTING",
    "BLOCKED_COMPARISON_INCONSISTENT",
    "STALE_EXECUTION_INPUTS",
    "NEEDS_AMMO_SNAPSHOT",
}

QUANTITY_PLAN_INTENT_KINDS = {
    "ORDER",
    "CONTRIBUTION",
    "PAIRED_REBALANCE",
    "M1_TRANSITION",
    "FUNDING_SHORTFALL",
    "DEEP_BUY_SCENARIO",
}


def execution_state_blocks_quantity(state: object) -> bool:
    """정수 수량 권위를 발행할 수 없는 실행 상태인지 판정한다.

    ``BLOCKED_STATES``는 기존 소비자 호환용 목록으로 남기되, 새 ``BLOCKED_*``
    상태가 추가될 때 목록 누락으로 우회되지 않도록 접두어를 정본으로 사용한다.
    stale 가격과 승인 탄약 부재도 같은 수량 차단 의미다.
    """
    normalized = str(state or "").strip().upper()
    return (
        normalized.startswith("BLOCKED_")
        or normalized in {"STALE_EXECUTION_INPUTS", "NEEDS_AMMO_SNAPSHOT"}
    )


def execution_intent_requires_plan(intent: object) -> bool:
    """수량 계산을 요청한 확정 intent인지 판정한다."""
    body = dict(intent or {}) if isinstance(intent, Mapping) else {}
    return (
        str(body.get("confidence") or "").strip().lower() in {"high", "session"}
        and str(body.get("kind") or "").strip().upper() in QUANTITY_PLAN_INTENT_KINDS
    )


def execution_intent_requests_new_buy(intent: object) -> bool:
    """상위 HOLD_NEW_BUYS가 차단해야 하는 매수 포함 intent인지 판정한다."""
    body = dict(intent or {}) if isinstance(intent, Mapping) else {}
    kind = str(body.get("kind") or "").strip().upper()
    if kind == "ORDER":
        return str(body.get("action") or "BUY").strip().upper() != "SELL"
    return kind in {
        "CONTRIBUTION",
        "PAIRED_REBALANCE",
        "M1_TRANSITION",
        "FUNDING_SHORTFALL",
        "DEEP_BUY_SCENARIO",
    }


def _reason_list(value: object) -> list[str]:
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, (list, tuple, set, frozenset)):
        return [
            text for item in value
            if (text := str(item or "").strip())
        ]
    return []


def resolve_execution_block_reason(
    *,
    effective_state: object,
    production_gate: Mapping | None = None,
    execution: Mapping | None = None,
    plan: Mapping | None = None,
    fallback: str = "상위 실행 게이트가 수량 권위를 차단함",
) -> str:
    """차단 근거를 상위 게이트 우선순위로 안전하게 정규화한다.

    실제 operations 계약은 복수 ``reasons``를 사용한다. 상위 차단 중 먼저 계산된
    READY plan의 성공 사유가 노출되지 않도록, plan 사유는 plan 자체 상태가 최종
    차단 상태와 일치할 때만 사용한다.
    """
    gate = dict(production_gate or {})
    context = dict(execution or {})
    plan_body = dict(plan or {})
    state = str(effective_state or "").strip().upper()

    for source in (gate.get("reasons"), context.get("reasons")):
        reasons = _reason_list(source)
        if reasons:
            return "; ".join(reasons)
    for value in (
        gate.get("reason"),
        (gate.get("policy_accounting_overlay") or {}).get("error"),
        context.get("reason"),
        (context.get("plan_diagnostic") or {}).get("reason"),
    ):
        text = str(value or "").strip()
        if text:
            return text

    plan_state = str(plan_body.get("state") or "").strip().upper()
    if plan_state == state and execution_state_blocks_quantity(plan_state):
        text = str(plan_body.get("reason") or "").strip()
        if text:
            return text
    return fallback


def resolve_effective_execution_state(
    *,
    plan_state: object = None,
    execution_state: object = None,
    production_gate: dict | None = None,
    intent: dict | None = None,
    plan_present: bool | None = None,
) -> tuple[str, bool]:
    """계획보다 우선하는 생산 게이트를 반영한 상태와 수량 차단 여부를 반환한다."""
    gate = dict(production_gate or {})
    gate_state = str(gate.get("state") or "").strip().upper()
    explicit_state = str(execution_state or "").strip().upper()
    local_plan_state = str(plan_state or "").strip().upper()

    if gate.get("actions_usable", True) is False:
        # READY와 actions_usable=False가 함께 들어오는 비정상 조합도 READY로
        # 노출하지 않는다.
        state = (
            gate_state
            if execution_state_blocks_quantity(gate_state)
            else "BLOCKED_PRODUCTION_GATE"
        )
        return state, True
    if execution_state_blocks_quantity(gate_state):
        return gate_state, True
    if (
        gate_state == "HOLD_NEW_BUYS"
        and execution_intent_requests_new_buy(intent)
        and (bool(plan_present) or execution_intent_requires_plan(intent))
    ):
        return "BLOCKED_NEW_BUY", True
    if execution_state_blocks_quantity(explicit_state):
        return explicit_state, True
    if execution_state_blocks_quantity(local_plan_state):
        return local_plan_state, True
    if plan_present is False and execution_intent_requires_plan(intent):
        return "BLOCKED_PLAN_UNAVAILABLE", True

    return (
        explicit_state or local_plan_state or gate_state or "NOT_REQUESTED",
        False,
    )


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
    from analyzers.intent_conditions import confirmed_condition

    raw = str(text or "")
    upper = raw.upper()
    if known_tickers is None:
        adaptive = ADAPTIVE_GROWTH_POLICY
        adaptive_tickers = set((adaptive.get("permanent_core") or {}).keys())
        for state_bands in (adaptive.get("growth_by_state") or {}).values():
            adaptive_tickers.update((state_bands or {}).keys())
        adaptive_tickers.update((adaptive.get("legacy_sleeve") or {}).keys())
        tickers = [p["ticker"] for p in PORTFOLIO_TICKERS]
        tickers.extend(sorted(adaptive_tickers - set(tickers)))
    else:
        tickers = list(known_tickers)
    ticker_hits: list[tuple[int, str]] = []
    for item in sorted(set(tickers), key=len, reverse=True):
        match = re.search(
            rf"(?<![A-Z0-9]){re.escape(item.upper())}(?![A-Z0-9])", upper)
        if match:
            ticker_hits.append((match.start(), item.upper()))
    ticker_mentions = [item for _start, item in sorted(ticker_hits)]
    ticker = ticker_mentions[0] if ticker_mentions else None
    amount = parse_krw_amount(raw)
    contribution = bool(re.search(r"월\s*적립|적립금|적립|입금|추가\s*납입", raw))
    buy = bool(re.search(r"매수|사려고|살까|살래|사면|사고\s*싶|구매", raw))
    sell = bool(re.search(r"매도|팔려고|팔까|팔면|정리", raw))
    target_match = re.search(
        r"비중(?:을|은)?\s*(\d+(?:\.\d+)?)\s*(?:%|퍼센트|프로|퍼)\s*까지\s*"
        r"(?:줄|낮|축소|매도)", raw)
    if target_match is None:
        target_match = re.search(
            r"(\d+(?:\.\d+)?)\s*(?:%|퍼센트|프로|퍼)\s*까지\s*"
            r"(?:줄|낮|축소|매도)", raw)
    target_weight_pct = float(target_match.group(1)) if target_match else None
    sell = bool(sell or target_match)
    paired_funding = bool(re.search(
        r"매도\s*금|매도대금|판\s*돈|팔아서|팔고\s*(?:남은\s*)?(?:돈|금액)", raw))
    alternative_comparison = bool(
        len(ticker_mentions) >= 3
        and target_weight_pct is not None
        and sell
        and re.search(r"비교|대신|차이|어느\s*(?:쪽|것)", raw)
    )
    paired_rebalance = bool(
        alternative_comparison
        or (len(ticker_mentions) >= 2
            and target_weight_pct is not None
            and sell and buy and paired_funding)
    )
    m1_transition = bool(re.search(r"(?:M1|전환)", raw, re.IGNORECASE)) and bool(
        re.search(r"신규\s*자금|새\s*돈|추가\s*납입|CTA|QQQM|부족액", raw, re.IGNORECASE))
    m1_bridge_comparison = bool(
        m1_transition
        and re.search(r"비교|대신|차이|어느\s*(?:쪽|것)", raw)
    )
    m1_bridge_source_tickers = (
        [item for item in ticker_mentions if item != "QQQM"]
        if m1_bridge_comparison else []
    )
    include_settled_cash = confirmed_condition(raw, "cash", r"포함|사용|써|투입")
    deep_buy = bool(re.search(r"딥\s*바이|급락\s*매수|MDD\s*-?\d|하락\s*시나리오", raw, re.IGNORECASE))
    mdd_match = re.search(
        r"(?:QQQ\s*)?(?:MDD|낙폭|하락)\s*(?:이|가|률)?\s*(-?\d+(?:\.\d+)?)\s*(?:%|퍼센트|프로|퍼)",
        raw, re.IGNORECASE)
    qqq_mdd_pct = float(mdd_match.group(1)) if mdd_match else None
    scout_executed = confirmed_condition(raw, "scout", r"집행|체결|매수|완료")
    sma20_confirmed = confirmed_condition(raw, "sma20", r"안착|확인|돌파")
    sma60_confirmed = confirmed_condition(raw, "sma60", r"안착|확인|돌파")
    shortfall = bool(re.search(r"부족액|얼마나\s*(?:더\s*)?필요|자금\s*부족", raw))
    if deep_buy:
        kind, action = "DEEP_BUY_SCENARIO", "REVIEW"
    elif m1_transition:
        kind, action = "M1_TRANSITION", "REVIEW"
    elif shortfall:
        kind, action = "FUNDING_SHORTFALL", "REVIEW"
    elif paired_rebalance:
        kind, action = "PAIRED_REBALANCE", "SELL_BUY"
    elif contribution:
        kind, action = "CONTRIBUTION", "BUY"
    elif ticker and (buy or sell):
        kind, action = "ORDER", ("SELL" if sell and not buy else "BUY")
    else:
        kind, action = None, None
    funding = (
        "NEW_CONTRIBUTION" if contribution or re.search(r"새\s*돈|신규\s*자금", raw)
        else "EXISTING_CASH" if re.search(r"현금으로|보유\s*현금", raw)
        else "PAIRED_SELL" if paired_funding or re.search(r"짝\s*매도|팔아서", raw)
        else "UNSPECIFIED"
    )
    limit_match = re.search(
        r"(?:지정가\s*)?\$?\s*(\d+(?:\.\d+)?)\s*(?:달러|USD)(?:\s*지정가)?",
        raw,
        re.IGNORECASE,
    )
    source_ticker = ticker_mentions[0] if paired_rebalance else None
    destination_ticker = ticker_mentions[1] if paired_rebalance else None
    comparison_destination_ticker = (
        ticker_mentions[2] if alternative_comparison else None)
    conditional_exit = bool(
        destination_ticker
        and re.search(r"(?:반등|오르|회복).{0,20}(?:정리|매도|팔)", raw)
    )
    return {
        "kind": kind,
        "action": action,
        "ticker": ticker,
        "ticker_mentions": ticker_mentions,
        "source_ticker": source_ticker,
        "destination_ticker": destination_ticker,
        "comparison_destination_ticker": comparison_destination_ticker,
        "target_weight_pct": target_weight_pct,
        "conditional_exit": conditional_exit,
        "amount_krw": amount,
        "new_capital_krw": amount if m1_transition else None,
        "include_settled_cash": include_settled_cash if m1_transition else None,
        "bridge_source_tickers": m1_bridge_source_tickers,
        "qqq_mdd_pct": qqq_mdd_pct,
        "available_capital_krw": amount if deep_buy else None,
        "scout_executed": scout_executed,
        "sma20_confirmed": sma20_confirmed,
        "sma60_confirmed": sma60_confirmed,
        "funding_source": funding,
        "limit_price_usd": float(limit_match.group(1)) if limit_match else None,
        "confidence": (
            "high" if paired_rebalance or m1_transition or deep_buy or shortfall
            else "high" if kind and amount and (ticker or contribution)
            else "low"
        ),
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


def _gate(
    context: dict, action: str = "BUY", ticker: str | None = None,
    *, check_freshness: bool = True, requires_settled_cash: bool = False,
) -> dict | None:
    authority = context.get("strategy_authority") or {}
    if authority and not authority.get("adaptive_production"):
        return {
            "state": "BLOCKED_POLICY_AUTHORITY",
            "reason": authority.get("fallback_reason")
            or "adaptive 생산 판단 권한을 확인할 수 없음",
        }
    # 구형 단위 테스트/설명 문맥에는 matrix가 없을 수 있다. 운영 계산은 항상
    # matrix를 넣고, 그 경우에만 정수 수량 생성 전 거래일 신선도를 강제한다.
    if check_freshness and context.get("as_of_matrix"):
        from analyzers.execution_lineage import assess_execution_freshness

        freshness = assess_execution_freshness(
            context, tickers=[ticker] if ticker else list(context.get("prices") or {}))
        if freshness["state"] == "STALE_EXECUTION_INPUTS":
            return {
                "state": "STALE_EXECUTION_INPUTS",
                "reason": "가격 또는 포트폴리오 기준일이 거래 계산 허용 범위를 초과",
                "execution_freshness": freshness,
            }
    status = context.get("portfolio_status") or {}
    if status and not status.get("usable_for_actions", False):
        return {"state": "BLOCKED_SNAPSHOT",
                "reason": status.get("reason") or "권위 보유 스냅샷 사용 불가"}
    if context.get("actions_usable") is False:
        return {"state": "BLOCKED_JUDGE",
                "reason": "행동 영향 판정 일부 실패 — fail-closed"}
    cash_status = context.get("cash_reconciliation") or {}
    if (action == "BUY" and requires_settled_cash and cash_status
            and not cash_status.get("settlement_ready", False)):
        return {
            "state": "BLOCKED_CASH",
            "reason": cash_status.get("reason") or "CASH 원장 금액 확인 필요",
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


def _execution_freshness_evidence(
    context: dict, *, tickers: list[str],
) -> dict | None:
    """계산에 실제 사용한 종목의 FRESH/STALE 근거를 canonical 본문에 남긴다."""
    if not context.get("as_of_matrix"):
        return None
    from analyzers.execution_lineage import assess_execution_freshness

    selected = []
    for raw in tickers:
        ticker = str(raw or "").upper()
        if ticker and ticker not in selected:
            selected.append(ticker)
    return assess_execution_freshness(context, tickers=selected)


def _exposure(market_values: dict[str, float], cash_usd: float) -> dict:
    total = sum(market_values.values()) + cash_usd
    if total <= 0:
        return {"available": False, "reason": "총 평가액 0"}
    weights = {t: mv / total * 100 for t, mv in market_values.items()}
    from analyzers.exposure import compute_exposure
    return compute_exposure(weights=weights, cash_pct=cash_usd / total * 100)


def _blocked_result(gate: dict, *, kind: str, amount_krw: int | None = None,
                    ticker: str | None = None) -> dict:
    result = {
        "kind": kind,
        "state": gate["state"],
        "executable": False,
        "reason": gate["reason"],
        "ticker": ticker,
        "amount_krw": amount_krw,
        "orders": [],
        "conditional_only": True,
    }
    if gate.get("execution_freshness") is not None:
        result["execution_freshness"] = gate["execution_freshness"]
    return result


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
    gate = _gate(
        context, action, ticker,
        requires_settled_cash=(funding_source == "EXISTING_CASH"),
    )
    if gate:
        return _blocked_result(
            gate, kind="ORDER", amount_krw=amount_krw, ticker=ticker)
    execution_freshness = _execution_freshness_evidence(
        context, tickers=[ticker])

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

    result = {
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
    if execution_freshness is not None:
        result["execution_freshness"] = execution_freshness
    return result


def _distance_alignment(before_pct: float, after_pct: float,
                        target_pct: float | None) -> str:
    if target_pct is None:
        return "UNASSESSED"
    before_gap = abs(float(before_pct) - float(target_pct))
    after_gap = abs(float(after_pct) - float(target_pct))
    if after_gap + 1e-9 < before_gap:
        return "ALIGNED"
    if after_gap > before_gap + 1e-9:
        return "DIVERGENT"
    return "NEUTRAL"


def _adaptive_band_for_ticker(ticker: str, market_state: str) -> dict:
    """목적지 전략의 코어·상태별 성장 밴드를 같은 방식으로 조회한다."""
    key = str(ticker or "").upper()
    core = ADAPTIVE_GROWTH_POLICY.get("permanent_core") or {}
    if key in core:
        return dict(core[key])
    state_bands = (ADAPTIVE_GROWTH_POLICY.get("growth_by_state") or {}).get(
        str(market_state or "Green"), {})
    return dict((state_bands or {}).get(key) or {})


def _adaptive_leg_alignment(
    *, ticker: str, before_pct: float, after_pct: float,
    market_state: str,
) -> tuple[str, dict]:
    """목표 거리뿐 아니라 Hard Floor/Cap 위반을 우선해 정렬을 판정한다."""
    band = _adaptive_band_for_ticker(ticker, market_state)
    target = finite_or_none(band.get("target"))
    floor = finite_or_none(band.get("hard_floor"))
    cap = finite_or_none(band.get("hard_cap"))
    target_pct = target * 100.0 if target is not None else None
    floor_pct = floor * 100.0 if floor is not None else None
    cap_pct = cap * 100.0 if cap is not None else None
    if cap_pct is not None and after_pct > cap_pct + 1e-9:
        alignment = "DIVERGENT_HARD_CAP"
    elif floor_pct is not None and after_pct < floor_pct - 1e-9:
        alignment = "DIVERGENT_HARD_FLOOR"
    else:
        alignment = _distance_alignment(before_pct, after_pct, target_pct)
    return alignment, {
        "target_pct": round(target_pct, 4) if target_pct is not None else None,
        "hard_floor_pct": round(floor_pct, 4) if floor_pct is not None else None,
        "hard_cap_pct": round(cap_pct, 4) if cap_pct is not None else None,
    }


def plan_paired_rebalance(
    context: dict,
    *,
    source_ticker: str,
    source_target_weight_pct: float,
    destination_ticker: str,
    conditional_exit: bool = False,
    cost_overrides: dict | None = None,
) -> dict:
    """목표비중 매도금으로 다른 자산을 사는 두 다리 가상 주문을 계산한다.

    정수 수량, 두 번의 수수료, 매매 후 비중과 생산/목적지 정렬을 같은 스냅샷에서
    계산한다. 향후 반등 매도는 가격·시점이 없으므로 주문으로 만들지 않고 현재가
    기준 추가 회전비용만 별도 표시한다.
    """
    source = str(source_ticker or "").upper()
    destination = str(destination_ticker or "").upper()
    target = finite_or_none(source_target_weight_pct)
    base = {
        "kind": "PAIRED_REBALANCE",
        "source_ticker": source,
        "destination_ticker": destination,
        "funding_source": "PAIRED_SELL",
        "conditional_exit": bool(conditional_exit),
        "orders": [],
        "executable": False,
        "conditional_only": True,
    }
    if not source or not destination or source == destination:
        return {**base, "state": "NEEDS_INPUT",
                "reason": "서로 다른 매도·매수 종목이 필요"}
    if target is None or target < 0 or target >= 100:
        return {**base, "state": "NEEDS_INPUT",
                "reason": "0% 이상 100% 미만의 매도 후 목표비중 필요"}

    sell_gate = _gate(context, "SELL", source)
    if sell_gate:
        return _blocked_result(sell_gate, kind="PAIRED_REBALANCE", ticker=source) | base
    buy_gate = _gate(context, "BUY", destination)
    if buy_gate:
        return _blocked_result(
            buy_gate, kind="PAIRED_REBALANCE", ticker=destination) | base
    execution_freshness = _execution_freshness_evidence(
        context, tickers=[source, destination])

    cfg = _costs(cost_overrides)
    mvs = {str(k).upper(): float(v) for k, v in
           (context.get("market_values") or {}).items()}
    cash = float(context.get("cash_usd") or 0.0)
    total_before = float(context.get("total_value_usd") or
                         (sum(mvs.values()) + cash))
    source_price = finite_or_none((context.get("prices") or {}).get(source))
    destination_price = finite_or_none(
        (context.get("prices") or {}).get(destination))
    source_mv = float(mvs.get(source, 0.0))
    destination_mv = float(mvs.get(destination, 0.0))
    if total_before <= 0 or source_price is None or source_price <= 0:
        return {**base, "state": "NEEDS_INPUT",
                "reason": "유효한 총자산과 매도 종목 가격 필요"}
    if destination_price is None or destination_price <= 0:
        return {**base, "state": "NEEDS_INPUT",
                "reason": "유효한 매수 종목 가격 필요"}

    source_before_pct = source_mv / total_before * 100.0
    destination_before_pct = destination_mv / total_before * 100.0
    sell_gap_usd = source_mv - total_before * target / 100.0
    if sell_gap_usd <= 1e-9:
        return {
            **base, "state": "NO_SELL_REQUIRED",
            "reason": f"{source} 현재 비중이 이미 목표 {target:.2f}% 이하",
            "source_weight_before_pct": round(source_before_pct, 4),
            "source_target_weight_pct": round(target, 4),
        }

    authoritative_quantity = finite_or_none(
        (context.get("quantities") or {}).get(source))
    max_whole_holding = max(0, int(math.floor(
        authoritative_quantity + 1e-9
        if authoritative_quantity is not None
        else source_mv / source_price + 1e-9)))
    sell_qty = min(max_whole_holding,
                   max(0, int(math.ceil(sell_gap_usd / source_price - 1e-12))))

    def _simulate(quantity: int) -> dict:
        sell_notional_value = quantity * source_price
        sell_fee_value = _commission(sell_notional_value, cfg)
        net_proceeds_value = max(0.0, sell_notional_value - sell_fee_value)
        buy_quantity = _max_whole_shares(
            net_proceeds_value, destination_price, cfg)
        buy_notional_value = buy_quantity * destination_price
        buy_fee_value = _commission(buy_notional_value, cfg)
        residual_value = max(
            0.0, net_proceeds_value - buy_notional_value - buy_fee_value)
        simulated_mvs = dict(mvs)
        simulated_mvs[source] = max(
            0.0, source_mv - sell_notional_value)
        simulated_mvs[destination] = destination_mv + buy_notional_value
        simulated_cash = cash + residual_value
        simulated_total = sum(simulated_mvs.values()) + simulated_cash
        return {
            "sell_notional": sell_notional_value,
            "sell_fee": sell_fee_value,
            "net_proceeds": net_proceeds_value,
            "buy_qty": buy_quantity,
            "buy_notional": buy_notional_value,
            "buy_fee": buy_fee_value,
            "residual": residual_value,
            "post_mvs": simulated_mvs,
            "post_cash": simulated_cash,
            "post_total": simulated_total,
            "source_after_pct": (
                simulated_mvs[source] / simulated_total * 100.0
                if simulated_total else 0.0),
            "destination_after_pct": (
                simulated_mvs[destination] / simulated_total * 100.0
                if simulated_total else 0.0),
        }

    simulated = _simulate(sell_qty)
    # 수수료로 총자산 분모가 줄면 단순 명목 계산은 지정 상한을 소폭 넘을 수 있다.
    # 정수 주식 제약 안에서 목표비중 이하가 될 때까지 매도 수량을 보수적으로 올린다.
    while (sell_qty < max_whole_holding
           and simulated["source_after_pct"] > target + 1e-9):
        sell_qty += 1
        simulated = _simulate(sell_qty)

    sell_notional = simulated["sell_notional"]
    sell_fee = simulated["sell_fee"]
    net_proceeds = simulated["net_proceeds"]
    buy_qty = simulated["buy_qty"]
    buy_notional = simulated["buy_notional"]
    buy_fee = simulated["buy_fee"]
    residual = simulated["residual"]
    post_mvs = simulated["post_mvs"]
    post_cash = simulated["post_cash"]
    post_total = simulated["post_total"]
    source_after_pct = simulated["source_after_pct"]
    destination_after_pct = simulated["destination_after_pct"]

    bands = context.get("bands") or {}
    source_band = bands.get(source) or {}
    destination_band = bands.get(destination) or {}
    production_source_target = finite_or_none(source_band.get("target_pct"))
    production_destination_target = finite_or_none(
        destination_band.get("target_pct"))
    production_destination_max = finite_or_none(destination_band.get("max_pct"))
    production_alignment = {
        "policy_version": ((context.get("strategy_authority") or {}).get(
            "production_policy_version")
            or LIVE_STRATEGY_POLICY["policy_version"]),
        "source_leg": _distance_alignment(
            source_before_pct, source_after_pct, production_source_target),
        "destination_leg": _distance_alignment(
            destination_before_pct, destination_after_pct,
            production_destination_target),
        "destination_max_pct": production_destination_max,
    }
    if (production_destination_max is not None
            and destination_after_pct > production_destination_max + 1e-9):
        production_alignment["destination_leg"] = "DIVERGENT_HARD_CAP"

    from analyzers.policy_adapter import normalize_market_state

    adaptive = ADAPTIVE_GROWTH_POLICY
    market_state = normalize_market_state(context.get("market_state") or "Green")
    strategic_tickers = destination_strategic_tickers()
    source_is_satellite = source not in strategic_tickers
    destination_is_satellite = destination not in strategic_tickers
    legacy_sleeve = adaptive.get("legacy_sleeve") or {}
    destination_new_buys = not (
        destination in legacy_sleeve
        and (legacy_sleeve.get(destination) or {}).get("new_buys") is False
    )
    if destination_is_satellite:
        destination_new_buys = destination_new_buys and bool(
            (adaptive.get("satellite") or {}).get("new_buys_by_state", {}).get(
                market_state, False))
    source_assessed_pct_before = source_before_pct
    source_assessed_pct_after = source_after_pct
    destination_assessed_pct_before = destination_before_pct
    destination_assessed_pct_after = destination_after_pct
    growth_bucket = None
    satellite_before = None
    satellite_after = None
    if (source == "QQQM" or destination == "QQQM"
            or source_is_satellite or destination_is_satellite):
        from analyzers.adaptive_engine import satellite_envelope

        weights_before = {
            ticker: value / total_before * 100.0
            for ticker, value in mvs.items() if total_before > 0
        }
        weights_after = {
            ticker: value / post_total * 100.0
            for ticker, value in post_mvs.items() if post_total > 0
        }
        themes = {
            str(ticker).upper(): str(group)
            for ticker, group in (context.get("satellite_theme_by_ticker") or {}).items()
            if str(group or "").strip()
        }
        satellite_before = satellite_envelope(
            weights_before, market_state=market_state,
            theme_by_ticker=themes)
        satellite_after = satellite_envelope(
            weights_after, market_state=market_state,
            theme_by_ticker=themes)
        bucket_before = float(satellite_before["growth_bucket_weight_pct"])
        bucket_after = float(satellite_after["growth_bucket_weight_pct"])
        growth_bucket = {
            "before_pct": round(bucket_before, 4),
            "after_pct": round(bucket_after, 4),
            "satellite_before_pct": satellite_before["total_weight_pct"],
            "satellite_after_pct": satellite_after["total_weight_pct"],
            "satellite_theme_evidence_before": satellite_before["theme_evidence"],
            "satellite_theme_evidence_after": satellite_after["theme_evidence"],
            "unclassified_satellite_tickers_after": list(
                satellite_after.get("unclassified_tickers") or []),
            "satellite_theme_weights_after_pct": dict(
                satellite_after.get("theme_weights_pct") or {}),
            "satellite_limit_violations_after": list(
                satellite_after.get("violations") or []),
        }
        if source == "QQQM" or source_is_satellite:
            source_assessed_pct_before = bucket_before
            source_assessed_pct_after = bucket_after
        if destination == "QQQM" or destination_is_satellite:
            destination_assessed_pct_before = bucket_before
            destination_assessed_pct_after = bucket_after
    source_alignment, source_limits = _adaptive_leg_alignment(
        ticker="QQQM" if source_is_satellite else source,
        before_pct=source_assessed_pct_before,
        after_pct=source_assessed_pct_after,
        market_state=market_state,
    )
    destination_alignment, destination_limits = _adaptive_leg_alignment(
        ticker="QQQM" if destination_is_satellite else destination,
        before_pct=destination_assessed_pct_before,
        after_pct=destination_assessed_pct_after,
        market_state=market_state,
    )
    if destination_is_satellite and satellite_after is not None:
        name_cap_pct = float(satellite_after["default_name_cap_pct"])
        theme_cap_pct = float(satellite_after["same_theme_cap_pct"])
        destination_theme = str(
            (context.get("satellite_theme_by_ticker") or {}).get(destination)
            or "").strip()
        theme_after_pct = (
            float(satellite_after["theme_weights_pct"].get(destination_theme, 0.0))
            if destination_theme else None
        )
        destination_limits = {
            **destination_limits,
            "individual_hard_cap_pct": round(name_cap_pct, 4),
            "concentration_group": destination_theme or None,
            "same_theme_hard_cap_pct": round(theme_cap_pct, 4),
            "same_theme_weight_after_pct": (
                round(theme_after_pct, 4) if theme_after_pct is not None else None),
            "theme_evidence": (
                "AVAILABLE" if destination_theme else "INCOMPLETE"),
            "integrated_growth_bucket": growth_bucket,
        }
        bucket_hard_cap = float(
            satellite_after["growth_bucket_band_pct"]["hard_cap"])
        if destination_after_pct > name_cap_pct + 1e-9:
            destination_alignment = "DIVERGENT_SATELLITE_NAME_CAP"
        elif not destination_theme:
            destination_alignment = "REVIEW_SATELLITE_THEME_UNCLASSIFIED"
        elif theme_after_pct is not None and theme_after_pct > theme_cap_pct + 1e-9:
            destination_alignment = "DIVERGENT_SATELLITE_THEME_CAP"
        elif satellite_after["growth_bucket_weight_pct"] > bucket_hard_cap + 1e-9:
            destination_alignment = "DIVERGENT_GROWTH_BUCKET_HARD_CAP"
    if not destination_new_buys:
        destination_alignment = "DIVERGENT_BLOCKED_NEW_BUY"
    if destination_alignment.startswith("DIVERGENT") and "CAP" in destination_alignment:
        destination_rule = "BLOCKED_HARD_CAP"
    elif not destination_new_buys:
        destination_rule = "BLOCKED_NEW_BUY"
    elif destination in (adaptive.get("permanent_core") or {}):
        destination_rule = "REVIEW_PERMANENT_CORE_BAND"
    elif destination == "QQQM":
        destination_rule = "REVIEW_INTEGRATED_GROWTH_BUCKET_BAND"
    elif destination_is_satellite:
        destination_rule = "REVIEW_SATELLITE_INTEGRATED_GROWTH_BUCKET"
    else:
        destination_rule = "REVIEW_BAND"
    divergent = (
        str(source_alignment).startswith("DIVERGENT")
        or str(destination_alignment).startswith("DIVERGENT")
    )
    aligned = source_alignment == "ALIGNED" and destination_alignment == "ALIGNED"
    overall_transition_alignment = (
        "DIVERGENT" if divergent else "ALIGNED" if aligned else "REVIEW")
    destination_assessment = {
        "policy_version": adaptive.get("policy_version"),
        "authority": "REVIEW_ONLY",
        "source_leg": source_alignment,
        "source_limits": source_limits,
        "destination_leg": destination_alignment,
        "destination_limits": destination_limits,
        "destination_rule": destination_rule,
        "growth_bucket": growth_bucket,
        "orders_enabled": False,
    }

    future_sell_fee = _commission(buy_notional, cfg) if conditional_exit else 0.0
    immediate_fees = sell_fee + buy_fee
    if sell_qty <= 0:
        state, reason = "NO_WHOLE_SHARE", "목표비중까지 줄일 정수 매도 수량이 없음"
    elif buy_qty <= 0:
        state, reason = "NO_WHOLE_SHARE", "매도 순대금으로 매수 종목 1주를 살 수 없음"
    elif not cfg.get("costs_configured"):
        state, reason = "REVIEW_REQUIRED_COSTS", "증권사 비용 미확정 — 조건부 계산"
    elif str(destination_alignment).startswith("DIVERGENT"):
        state = "REVIEW_REQUIRED_TRANSITION_CONFLICT"
        reason = (
            f"현행 생산 밴드상 검토 가능해도 {destination} 목적지 다리는 "
            f"adaptive 목적지와 비정렬({destination_alignment})")
    else:
        state = "REVIEW_REQUIRED"
        reason = "두 다리 주문의 세금 로트·결제 가능 시점·사용자 승인을 재확인해야 함"

    result = {
        **base,
        "state": state,
        "reason": reason,
        "source_target_weight_pct": round(target, 4),
        "source_weight_before_pct": round(source_before_pct, 4),
        "source_weight_after_pct": round(source_after_pct, 4),
        "destination_weight_before_pct": round(destination_before_pct, 4),
        "destination_weight_after_pct": round(destination_after_pct, 4),
        "sell_quantity": sell_qty,
        "sell_price_usd": round(source_price, 4),
        "sell_notional_usd": round(sell_notional, 2),
        "sell_commission_usd": round(sell_fee, 2),
        "net_sell_proceeds_usd": round(net_proceeds, 2),
        "buy_quantity": buy_qty,
        "buy_price_usd": round(destination_price, 4),
        "buy_notional_usd": round(buy_notional, 2),
        "buy_commission_usd": round(buy_fee, 2),
        "residual_cash_usd": round(residual, 2),
        "cash_before_usd": round(cash, 2),
        "cash_after_usd": round(post_cash, 2),
        "total_value_before_usd": round(total_before, 2),
        "total_value_after_usd": round(post_total, 2),
        "integrated_growth_bucket": growth_bucket,
        "portfolio_asof": context.get("portfolio_asof"),
        "source_price_asof": (context.get("price_asof") or {}).get(source),
        "destination_price_asof": (
            (context.get("price_asof") or {}).get(destination)),
        "fx_asof": context.get("fx_asof"),
        "immediate_commission_usd": round(immediate_fees, 2),
        "conditional_exit_commission_at_current_price_usd": round(
            future_sell_fee, 2),
        "estimated_three_leg_commission_usd": round(
            immediate_fees + future_sell_fee, 2),
        "fx_conversion_required": False,
        "settlement_confirmation_required": True,
        "tax_preview": None,
        "orders": [
            {
                "leg": 1, "action": "SELL", "ticker": source,
                "quantity": sell_qty, "price_usd": round(source_price, 4),
                "notional_usd": round(sell_notional, 2),
                "commission_usd": round(sell_fee, 2),
            },
            {
                "leg": 2, "action": "BUY", "ticker": destination,
                "quantity": buy_qty, "price_usd": round(destination_price, 4),
                "notional_usd": round(buy_notional, 2),
                "commission_usd": round(buy_fee, 2),
            },
        ],
        "policy_assessment": {
            "production": production_alignment,
            "destination": destination_assessment,
            "overall_transition_alignment": overall_transition_alignment,
        },
        "costs_configured": bool(cfg.get("costs_configured")),
    }
    if execution_freshness is not None:
        result["execution_freshness"] = execution_freshness
    return result


def compare_paired_rebalance(
    context: dict,
    *,
    source_ticker: str,
    source_target_weight_pct: float,
    destination_tickers: list[str],
    conditional_exit: bool = False,
    cost_overrides: dict | None = None,
) -> dict:
    """같은 매도 조건의 목적지 대안을 단일 canonical plan으로 비교한다.

    하위안은 모두 같은 context에서 계산하며 상위 plan만 최종 식별자를 갖는다.
    하나라도 완전한 두 다리 계산이 아니면 부분 수량을 노출하지 않는다.
    """
    from analyzers.execution_lineage import finalize_execution_plan

    source = str(source_ticker or "").upper()
    destinations = []
    for raw in destination_tickers or []:
        ticker = str(raw or "").upper()
        if ticker and ticker not in destinations:
            destinations.append(ticker)
    base = {
        "kind": "PAIRED_REBALANCE_COMPARISON",
        "state": "REVIEW_REQUIRED_INCOMPLETE_COMPARISON",
        "reason": "비교 가능한 서로 다른 목적지 두 개 이상이 필요",
        "source_ticker": source,
        "source_target_weight_pct": source_target_weight_pct,
        "destination_tickers": destinations,
        "alternatives": [],
        "deltas_vs_first": [],
        "orders": [],
        "selected_alternative": None,
        "review_only": True,
        "orders_enabled": False,
        "executable": False,
        "conditional_only": True,
        "comparison_basis": {
            "same_frozen_inputs": True,
            "same_source_sale_rule": True,
            "model_arithmetic_allowed": False,
        },
    }
    if len(destinations) < 2 or source in destinations:
        return finalize_execution_plan(base, context)

    comparison_freshness = _execution_freshness_evidence(
        context, tickers=[source, *destinations])
    if (comparison_freshness is not None
            and comparison_freshness["state"] == "STALE_EXECUTION_INPUTS"):
        return finalize_execution_plan({
            **base,
            "state": "STALE_EXECUTION_INPUTS",
            "reason": "공통 매도 또는 비교 목적지 가격이 거래 계산 허용 범위를 초과",
            "execution_freshness": comparison_freshness,
            "alternatives": [
                {
                    "destination_ticker": ticker,
                    "state": "STALE_EXECUTION_INPUTS",
                    "reason": "단일 비교 계획의 신선도 관문 미충족",
                }
                for ticker in destinations
            ],
        }, context)

    alternatives = [
        plan_paired_rebalance(
            context,
            source_ticker=source,
            source_target_weight_pct=source_target_weight_pct,
            destination_ticker=ticker,
            conditional_exit=conditional_exit,
            cost_overrides=cost_overrides,
        )
        for ticker in destinations
    ]
    complete = all(
        int(plan.get("sell_quantity") or 0) > 0
        and int(plan.get("buy_quantity") or 0) > 0
        and len(plan.get("orders") or []) == 2
        for plan in alternatives
    )
    if not complete:
        stale_plan = next(
            (plan for plan in alternatives
             if plan.get("state") == "STALE_EXECUTION_INPUTS"), None)
        blocked_plan = next(
            (plan for plan in alternatives
             if str(plan.get("state") or "").startswith("BLOCKED_")), None)
        cause = stale_plan or blocked_plan
        state = str((cause or {}).get("state") or
                    "REVIEW_REQUIRED_INCOMPLETE_COMPARISON")
        reason = str((cause or {}).get("reason") or
                     "대안 중 완전한 두 다리 계산이 불가능해 비교 수량을 보류")
        result = {
            **base,
            "state": state,
            "reason": reason,
            "alternatives": [
                {
                    "destination_ticker": plan.get("destination_ticker"),
                    "state": plan.get("state"),
                    "reason": plan.get("reason"),
                    "execution_freshness": plan.get("execution_freshness"),
                }
                for plan in alternatives
            ],
        }
        if (cause or {}).get("execution_freshness") is not None:
            result["execution_freshness"] = cause["execution_freshness"]
        elif comparison_freshness is not None:
            result["execution_freshness"] = comparison_freshness
        return finalize_execution_plan(result, context)

    sell_quantities = {int(plan["sell_quantity"]) for plan in alternatives}
    sell_notionals = {float(plan["sell_notional_usd"]) for plan in alternatives}
    if len(sell_quantities) != 1 or len(sell_notionals) != 1:
        return finalize_execution_plan({
            **base,
            "state": "BLOCKED_COMPARISON_INCONSISTENT",
            "reason": "같은 매도 조건에서 대안별 매도 수량·대금이 달라 비교 차단",
            "alternatives": [
                {"destination_ticker": plan.get("destination_ticker"),
                 "state": plan.get("state")}
                for plan in alternatives
            ],
        }, context)

    shared_tax = None
    normalized = []
    for plan in alternatives:
        item = dict(plan)
        item["tax_preview"] = shared_tax
        item["destination_weight_change_pct"] = round(
            float(item["destination_weight_after_pct"])
            - float(item["destination_weight_before_pct"]), 4)
        normalized.append(item)

    first = normalized[0]
    deltas = []
    for item in normalized[1:]:
        deltas.append({
            "baseline_destination_ticker": first["destination_ticker"],
            "alternative_destination_ticker": item["destination_ticker"],
            "immediate_commission_delta_usd": round(
                float(item["immediate_commission_usd"])
                - float(first["immediate_commission_usd"]), 2),
            "residual_cash_delta_usd": round(
                float(item["residual_cash_usd"])
                - float(first["residual_cash_usd"]), 2),
            "destination_weight_change_delta_pct": round(
                float(item["destination_weight_change_pct"])
                - float(first["destination_weight_change_pct"]), 4),
            "buy_notional_delta_usd": round(
                float(item["buy_notional_usd"])
                - float(first["buy_notional_usd"]), 2),
        })

    result = {
        **base,
        "state": "REVIEW_REQUIRED_ALTERNATIVE_COMPARISON",
        "reason": "동일 동결 입력의 대안 비교이며 선택·실제 주문 권한 없음",
        "alternatives": normalized,
        "deltas_vs_first": deltas,
        "shared_source_sale": {
            "ticker": source,
            "target_weight_pct": round(float(source_target_weight_pct), 4),
            "quantity": alternatives[0]["sell_quantity"],
            "price_usd": alternatives[0]["sell_price_usd"],
            "notional_usd": alternatives[0]["sell_notional_usd"],
            "commission_usd": alternatives[0]["sell_commission_usd"],
            "tax_preview": shared_tax,
        },
    }
    if comparison_freshness is not None:
        result["execution_freshness"] = comparison_freshness
    return finalize_execution_plan(result, context)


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
    gate = _gate(
        context, "BUY", parking_ticker,
        check_freshness=False, requires_settled_cash=False,
    )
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

    # 수량이 실제로 생긴 종목만 거래일 신선도를 검사한다. 파킹 비중이 0인데
    # SGOV 기준일이 없다는 이유로 RSSB/EDV 적립 전체를 막지 않는다.
    allocated_tickers = sorted({str(order.get("ticker") or "").upper()
                                for order in orders if order.get("quantity")})
    execution_freshness = _execution_freshness_evidence(
        context, tickers=allocated_tickers)
    if execution_freshness is not None:
        freshness = execution_freshness
        if freshness["state"] == "STALE_EXECUTION_INPUTS":
            return _blocked_result({
                "state": "STALE_EXECUTION_INPUTS",
                "reason": "실제 배정 종목 또는 포트폴리오 기준일이 거래 계산 허용 범위를 초과",
                "execution_freshness": freshness,
            }, kind="CONTRIBUTION", amount_krw=amount_krw)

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
    result = {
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
    if execution_freshness is not None:
        result["execution_freshness"] = execution_freshness
    return result


def _load_latest_tracked_price_rows(
    con,
    tracked: set[str],
    *,
    cutoff_date: str | None = None,
) -> list[tuple]:
    """Return latest tracked prices with their real observation dates.

    ``portfolio_etf.date`` is the materialization date.  A carried-forward
    price can therefore have an older ``price_asof`` and must not inherit the
    materialization date for execution-freshness checks.
    """
    tickers = sorted({str(value).strip().upper() for value in tracked if value})
    if not tickers:
        return []
    if cutoff_date is None:
        from database import kst_today

        cutoff_date = kst_today().isoformat()
    placeholders = ",".join("?" for _ in tickers)
    return con.execute("""
        SELECT p.ticker, p.price,
               COALESCE(NULLIF(p.price_asof, ''), p.date) AS price_asof
        FROM portfolio_etf p
        JOIN (
            SELECT ticker, MAX(date) AS max_date
            FROM portfolio_etf
            WHERE ticker IN ({}) AND price IS NOT NULL
              AND date<=?
              AND (price_asof IS NULL OR price_asof='' OR price_asof<=?)
            GROUP BY ticker
        ) latest ON latest.ticker=p.ticker AND latest.max_date=p.date
        WHERE p.price IS NOT NULL
    """.format(placeholders), (*tickers, cutoff_date, cutoff_date)).fetchall()


def market_time_basis(source_dates: dict, materialization_date: str | None) -> dict:
    """A mixed-frequency data set has no invented single observation date."""
    dates = {key: value for key, value in source_dates.items() if key != "market"}
    values = set(dates.values())
    common = next(iter(values)) if len(values) == 1 and None not in values else None
    return {
        "market_observation_date": source_dates.get("market") or common,
        "market_materialization_date": materialization_date,
        "market_indicator_observation_dates": dates,
    }


def build_planning_context(regime_result: dict) -> dict:
    """운영 DB를 읽어 순수 계산기에 전달할 권위 스냅샷을 만든다."""
    from analyzers.cash_accounting import build_cash_accounting_for_market_values
    from database import (
        get_connection,
        load_adaptive_hard_cap_streaks,
        load_active_deep_buy_ammo_cycle,
        load_authoritative_portfolio_snapshot,
        load_satellite_asset_metadata,
        kst_today,
        load_latest_strategy_policy_snapshot,
        load_strategy_migration_state,
        satellite_theme_map,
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
    quantities = {
        str(r["ticker"]): float(r["shares"])
        for r in rows
        if r.get("ticker") and finite_or_none(r.get("shares")) is not None
    }
    # Recorded weighted-average cost is not proof of complete FIFO or broker tax basis.
    average_costs = {
        str(r["ticker"]): finite_or_none(r.get("avg_cost_usd"))
        for r in rows if r.get("ticker")
    }
    classifications = {
        row["ticker"]: {
            key: row.get(key) for key in (
                "concentration_group", "risk_exposure_tags", "classification_status")
        }
        for row in load_satellite_asset_metadata()
        if row["ticker"] in quantities
    }
    price_asof = {
        str(r["ticker"]): auth.get("price_asof") or auth.get("date")
        for r in rows if r.get("ticker")
    }
    cash_view = build_cash_accounting_for_market_values(
        mvs, portfolio_date=auth.get("date"))
    cash_status = cash_view["status"]
    cash_evidence = cash_view["evidence"]
    broker_cash = cash_view["reconciliation"]
    available_cash = finite_or_none(cash_status.get("available_cash_usd"))
    accounting_cash = (
        float(available_cash)
        if cash_status.get("accounting_ready") and available_cash is not None else 0.0
    )
    cash = (
        float(available_cash)
        if cash_status.get("settlement_ready") and available_cash is not None else 0.0
    )
    total = sum(mvs.values()) + accounting_cash

    fx_rate = fx_asof = None
    last_successful_collection_at = None
    collection_source_asof = {}
    momentum_rows = []
    today_iso = kst_today().isoformat()
    with get_connection() as con:
        row = con.execute("""
            SELECT mi.value, COALESCE(im.observation_date, mi.date)
            FROM market_indicators mi
            LEFT JOIN indicator_meta im
              ON im.date=mi.date AND im.keyword=mi.keyword
            WHERE mi.keyword='USD/KRW' AND mi.value IS NOT NULL
              AND mi.date<=?
              AND (im.observation_date IS NULL OR im.observation_date<=?)
            ORDER BY mi.date DESC LIMIT 1
        """, (today_iso, today_iso)).fetchone()
        if row:
            fx_rate, fx_asof = finite_or_none(row[0]), row[1]
        core = destination_asset_tickers()
        if core:
            momentum_rows = con.execute("""
                SELECT ticker, ret_1m FROM portfolio_etf
                WHERE date=(SELECT MAX(date) FROM portfolio_etf WHERE date<=?)
                  AND ticker IN ({}) AND ret_1m IS NOT NULL
                  AND (price_asof IS NULL OR price_asof<=?)
                ORDER BY ret_1m DESC
            """.format(",".join("?" for _ in core)),
                (today_iso, *core, today_iso)).fetchall()
        # 0주 목적지 자산(예: QQQM)도 계산에 가격이 필요하다. 보유 스냅샷의
        # 평가가격을 우선하고, 없는 종목만 종목별 최신 ETF 관측으로 보완한다.
        tracked = set(core)
        tracked.update((ADAPTIVE_GROWTH_POLICY.get("permanent_core") or {}).keys())
        for state_bands in (ADAPTIVE_GROWTH_POLICY.get("growth_by_state") or {}).values():
            tracked.update((state_bands or {}).keys())
        tracked.update((ADAPTIVE_GROWTH_POLICY.get("legacy_sleeve") or {}).keys())
        if tracked:
            price_rows = _load_latest_tracked_price_rows(
                con, tracked, cutoff_date=today_iso)
            for ticker_value, price_value, asof_value in price_rows:
                ticker_key = str(ticker_value).upper()
                if ticker_key not in prices and finite_or_none(price_value) is not None:
                    prices[ticker_key] = float(price_value)
                    price_asof[ticker_key] = asof_value
        collection_row = con.execute("""
            SELECT finished_at, source_asof_json
            FROM collection_run
            WHERE status IN ('ok', 'degraded') AND exit_code=0
            ORDER BY finished_at DESC LIMIT 1
        """).fetchone()
        if collection_row:
            last_successful_collection_at = collection_row[0]
            try:
                collection_source_asof = json.loads(collection_row[1] or "{}")
            except (TypeError, json.JSONDecodeError):
                collection_source_asof = {}

    # 실행 계산기의 밴드도 현재 생산 adaptive 정책에서 파생한다. QQQM 경계는
    # 위성이 이미 차지한 성장 버킷 비중을 자동 차감한다.
    from analyzers.adaptive_engine import effective_bands
    from analyzers.policy_adapter import normalize_market_state, effective_qld_cap, legacy_qld_caps

    market_state = normalize_market_state(
        (regime_result.get("annex_d_4tier") or {}).get("tier"))
    latest_policy_snapshot = load_latest_strategy_policy_snapshot() or {}
    current_weights = {
        ticker: value / total * 100.0 for ticker, value in mvs.items()
    } if total > 0 else {}
    qld_caps = legacy_qld_caps(regime_result, current_weights)
    cap_args = {f"{name}_cap": value for name, value in qld_caps.items()}
    qld_effective = effective_qld_cap(market_state, **cap_args)["cap"]
    deep_buy_qld_cap = effective_qld_cap(
        market_state, deep_buy_engaged=True, **cap_args)["cap"]
    deep_buy_engaged = str(regime_result.get("gear_state") or "standby") != "standby"
    adaptive_bands = effective_bands(
        market_state,
        economic_quadrant=(
            regime_result.get("quadrant_label")
            or regime_result.get("quadrant")),
        qld_effective_cap_pct=(
            (deep_buy_qld_cap if deep_buy_engaged else qld_effective) * 100.0),
        weights_pct=current_weights,
        deep_buy_engaged=deep_buy_engaged,
    )
    bands = {
        ticker: {
            "min_pct": finite_or_none(band.get("hard_floor")) * 100.0
            if finite_or_none(band.get("hard_floor")) is not None else None,
            "target_pct": finite_or_none(band.get("target")) * 100.0
            if finite_or_none(band.get("target")) is not None else None,
            "max_pct": finite_or_none(band.get("hard_cap")) * 100.0
            if finite_or_none(band.get("hard_cap")) is not None else None,
            "max_label": band.get("dynamic_cap_source") or "adaptive hard cap",
        }
        for ticker, band in adaptive_bands.items()
        if ticker != "CASH_EQUIV"
    }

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
            latest_policy_snapshot,
            load_strategy_migration_state(),
        )
        policy_runtime = adaptive_runtime_contract(strategy_authority)
    except Exception as exc:
        strategy_authority = {
            "production_policy_version": LIVE_STRATEGY_POLICY["policy_version"],
            "adaptive_live": False,
            "orders_enabled": False,
        }
        policy_runtime = {
            "state": "BLOCKED_POLICY_AUTHORITY",
            "reason": f"전략 권한 조회 실패: {type(exc).__name__}",
            "legacy_fallback_allowed": False,
        }
    try:
        from analyzers.user_constraints import load_effective_user_constraints

        execution_costs = dict(
            load_effective_user_constraints().get("execution_costs") or {})
    except Exception:
        # 비용 설정 조회 실패는 데이터 신선도와 별개다. 그림자 계산이 기본값을
        # 사용했음을 REVIEW_REQUIRED_COSTS로 드러낼 수 있도록 빈 값으로 둔다.
        execution_costs = {}
    try:
        hard_cap_streaks = load_adaptive_hard_cap_streaks()
    except Exception:
        hard_cap_streaks = {}
    try:
        deep_buy_ammo = load_active_deep_buy_ammo_cycle()
    except Exception:
        deep_buy_ammo = None
    built_at = datetime.now().astimezone().isoformat(timespec="seconds")
    policy_asof = (
        (strategy_authority or {}).get("as_of_date")
        or (load_latest_strategy_policy_snapshot() or {}).get("as_of_date")
        or auth.get("date")
    )
    cash_asof = (
        cash_status.get("latest_cash_event_date")
        or (broker_cash or {}).get("date")
        or auth.get("date")
    )
    as_of_matrix = {
        "decision_generated_at": built_at,
        "last_successful_collection_at": last_successful_collection_at,
        **market_time_basis(collection_source_asof, regime_result.get("date")),
        "portfolio_snapshot_date": auth.get("date"),
        "portfolio_revision": auth.get("source_revision"),
        "price_observation_dates": price_asof,
        "cash_reconciliation_date": cash_asof,
        "policy_as_of_date": policy_asof,
    }
    planning_market_state = (
        (regime_result.get("annex_d_4tier") or {}).get("state")
        or regime_result.get("market_state")
        or "Green"
    )
    try:
        from analyzers.policy_adapter import effective_qld_cap, legacy_qld_caps

        planning_weights_pct = {
            ticker: value / total * 100.0 for ticker, value in mvs.items()
            if total > 0
        }
        qld_caps = legacy_qld_caps(regime_result, planning_weights_pct)
        qld_effective_cap_pct = effective_qld_cap(
            planning_market_state,
            bubble_cap=qld_caps.get("bubble"),
            cutloss_cap=qld_caps.get("cutloss"),
            hourglass_cap=qld_caps.get("hourglass"),
            vix_move_cap=qld_caps.get("vix_move"),
            wartime_cap=qld_caps.get("wartime"),
        )["cap"] * 100.0
    except Exception:
        qld_effective_cap_pct = None
    planning = {
        "built_at": built_at,
        "as_of_matrix": as_of_matrix,
        "market_state": planning_market_state,
        "economic_quadrant": regime_result.get("economic_quadrant"),
        "qld_effective_cap_pct": qld_effective_cap_pct,
        "deep_buy_qld_cap_pct": deep_buy_qld_cap * 100.0,
        "hard_cap_month_end_streaks": hard_cap_streaks,
        "deep_buy_ammo": deep_buy_ammo,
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
        "quantities": quantities,
        "average_costs": average_costs,
        "holding_classifications": classifications,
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
        "execution_costs": execution_costs,
        "satellite_theme_by_ticker": satellite_theme_map(),
    }
    from annex_binding import attach_available_to_planning
    return attach_available_to_planning(planning)



def _policy_engine_gate(context: dict) -> dict | None:
    """adaptive 생산 권위와 승인형 계산기 계약이 맞을 때만 수량 계산을 허용한다."""
    runtime = context.get("policy_runtime") or {}
    runtime_state = str(runtime.get("state") or "")
    if runtime_state.startswith("BLOCKED_"):
        return {
            "state": runtime_state,
            "reason": runtime.get("reason") or "전략 권한 또는 실행 엔진 상태를 확인할 수 없음",
        }
    authority = context.get("strategy_authority") or {}
    selected = str(
        authority.get("production_policy_version")
        or LIVE_STRATEGY_POLICY["policy_version"]
    )
    if (
        selected == ADAPTIVE_GROWTH_POLICY["policy_version"]
        and authority.get("adaptive_production")
        and authority.get("manual_gated_execution_enabled")
        and runtime_state in {"ADAPTIVE_TRANSITION_READY", "ADAPTIVE_LIVE_READY"}
    ):
        return None
    return {
        "state": "BLOCKED_POLICY_ENGINE",
        "reason": runtime.get("reason") or (
            f"{selected} 승인형 주문 계산기 권한을 확인하지 못해 수량 계산을 중단"),
    }


def plan_order_for_policy(context: dict, **kwargs) -> dict:
    """선택된 생산 정책에 맞는 주문 계산기로 라우팅한다.

    adaptive 생산 밴드만 사용하며 legacy로의 silent fallback은 하지 않는다.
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


def _m1_structure_without_execution_prices(
    context: dict, *, growth_bucket_transition_floor_pct: float | None = None,
) -> dict:
    """가격이 막혀도 보유 비중만으로 확정 가능한 M1 구조 판단을 보존한다."""
    from analyzers.adaptive_engine import (
        plan_hard_cap_sales_shadow,
        satellite_envelope,
    )
    from analyzers.policy_adapter import normalize_market_state

    total = float(context.get("total_value_usd") or 0.0)
    mvs = {
        str(ticker).upper(): max(0.0, float(value or 0.0))
        for ticker, value in (context.get("market_values") or {}).items()
    }
    market_state = normalize_market_state(context.get("market_state"))
    satellite_themes = {
        str(ticker).upper(): str(group)
        for ticker, group in (context.get("satellite_theme_by_ticker") or {}).items()
        if str(group or "").strip()
    }
    if total <= 0:
        return {
            "portfolio_transition_priorities": {
                "state": "UNAVAILABLE",
                "reason": "총자산이 없어 가격 독립 구조 우선순위를 계산할 수 없음",
            },
            "integrated_growth_bucket": {
                "market_state": market_state,
                "quantity_status": "UNAVAILABLE",
                "reason": "총자산 필요",
            },
        }

    weights_before = {
        ticker: value / total * 100.0 for ticker, value in mvs.items()
    }
    satellite = satellite_envelope(
        weights_before,
        total_value_usd=total,
        market_state=market_state,
        theme_by_ticker=satellite_themes,
    )
    satellite_pct = float(satellite.get("total_weight_pct") or 0.0)
    qqqm_pct = float(mvs.get("QQQM") or 0.0) / total * 100.0
    configured_floor = min(
        0.08,
        float(ADAPTIVE_GROWTH_POLICY["growth_by_state"][market_state]["QQQM"]["target"]),
    ) * 100.0
    transition_floor_pct = (
        configured_floor if growth_bucket_transition_floor_pct is None
        else max(0.0, float(growth_bucket_transition_floor_pct))
    )
    controls = context.get("strategy_controls") or {}
    hard_cap_plan = plan_hard_cap_sales_shadow(
        market_state=market_state,
        market_values_usd=mvs,
        cash_equiv_value_usd=float(
            context.get("cash_accounting_usd") or context.get("cash_usd") or 0.0),
        month_end_streaks=context.get("hard_cap_month_end_streaks") or {},
        economic_quadrant=context.get("economic_quadrant"),
        qld_effective_cap_pct=context.get("qld_effective_cap_pct"),
        satellite_theme_by_ticker=satellite_themes,
        risk_buys_blocked=bool(controls.get("block_all_risk_buys")),
        blocked_buy_tickers=controls.get("blocked_buy_tickers"),
    )
    hard_cap_actions = list(hard_cap_plan.get("sales") or [])
    immediate_hard_cap_actions = [
        row for row in hard_cap_actions
        if row.get("action") == "REVIEW_TRIM_TO_SOFT_MAX"
    ]
    watched_hard_caps = [
        row for row in hard_cap_actions
        if row.get("action") == "WATCH_NATURAL_DILUTION"
    ]
    selected_bridge_source = str(
        (immediate_hard_cap_actions[0] if immediate_hard_cap_actions else {}).get(
            "ticker") or "CTA").upper()
    selected_bridge = f"{selected_bridge_source}_TO_INTEGRATED_GROWTH_BUCKET"
    selected_bridge_is_highest_priority = bool(
        not immediate_hard_cap_actions
        or selected_bridge_source == str(immediate_hard_cap_actions[0].get("ticker") or "").upper()
    )
    core_status = []
    for ticker, band in ADAPTIVE_GROWTH_POLICY["permanent_core"].items():
        current_pct = mvs.get(ticker, 0.0) / total * 100.0
        if current_pct > float(band["hard_cap"]) * 100.0 + 1e-9:
            band_state = "HARD_CAP_BREACH"
        elif current_pct > float(band["soft_max"]) * 100.0 + 1e-9:
            band_state = "SOFT_MAX_EXCESS"
        elif current_pct < float(band["hard_floor"]) * 100.0 - 1e-9:
            band_state = "HARD_FLOOR_BREACH"
        elif current_pct < float(band["soft_min"]) * 100.0 - 1e-9:
            band_state = "SOFT_MIN_SHORTFALL"
        else:
            band_state = "WITHIN_SOFT_BAND"
        core_status.append({
            "ticker": ticker,
            "current_pct": round(current_pct, 4),
            "target_pct": round(float(band["target"]) * 100.0, 4),
            "hard_floor_pct": round(float(band["hard_floor"]) * 100.0, 4),
            "soft_min_pct": round(float(band["soft_min"]) * 100.0, 4),
            "soft_max_pct": round(float(band["soft_max"]) * 100.0, 4),
            "hard_cap_pct": round(float(band["hard_cap"]) * 100.0, 4),
            "band_state": band_state,
        })
    return {
        "portfolio_transition_priorities": {
            "ordering_rule": (
                "IMMEDIATE_HARD_CAP_REVIEW_THEN_GROWTH_FLOOR_THEN_CASH_"
                "THEN_SOFT_MAX_NATURAL_DILUTION"),
            "classification_contract": {
                "structural_hard_cap_breaches": "현재 비중이 Hard Cap을 넘은 모든 자산",
                "immediate_hard_cap_actions": (
                    "위반 중 지속성·초과폭·위기 규칙을 충족해 지금 축소 검토할 자산"),
                "watched_hard_cap_breaches": (
                    "구조 위반은 맞지만 즉시 매도 관문 전이라 신규 매수 중지와 자연 희석을 관찰할 자산"),
            },
            "structural_hard_cap_breaches": hard_cap_actions,
            "immediate_hard_cap_actions": immediate_hard_cap_actions,
            "watched_hard_cap_breaches": watched_hard_caps,
            "core_band_status": core_status,
            "selected_bridge": selected_bridge,
            "selected_bridge_ticker": selected_bridge_source,
            "selected_bridge_is_highest_priority": selected_bridge_is_highest_priority,
            "selected_CTA_bridge_is_highest_priority": bool(
                selected_bridge_source == "CTA" and selected_bridge_is_highest_priority),
            "hard_cap_plan": hard_cap_plan,
            "execution_price_independent": True,
        },
        "integrated_growth_bucket": {
            "market_state": market_state,
            "transition_floor_pct": round(transition_floor_pct, 4),
            "before_pct": round(qqqm_pct + satellite_pct, 4),
            "after_pct": None,
            "QQQM_before_pct": round(qqqm_pct, 4),
            "QQQM_after_pct": None,
            "satellite_before_pct": round(satellite_pct, 4),
            "satellite_after_pct": None,
            "satellite_theme_evidence_before": satellite.get("theme_evidence"),
            "unclassified_satellite_tickers_before": list(
                satellite.get("unclassified_tickers") or []),
            "satellite_theme_weights_before_pct": dict(
                satellite.get("theme_weights_pct") or {}),
            "satellite_limit_violations_before": list(
                satellite.get("violations") or []),
            "floor_met_before_plan": bool(
                qqqm_pct + satellite_pct >= transition_floor_pct - 1e-9),
            "floor_met_after_plan": None,
            "quantity_status": "UNAVAILABLE",
            "reason": "실행 가격 신선도 복구 전 사후 수량·비중 미산출",
        },
    }


def plan_m1_transition(
    context: dict, *, new_capital_krw: int = 0,
    include_settled_cash: bool = False,
    cta_target_weight_pct: float = 5.0,
    growth_bucket_transition_floor_pct: float | None = None,
    bridge_source_tickers: list[str] | None = None,
    cost_overrides: dict | None = None,
) -> dict:
    """M1 정책 우선 재원과 QQQM+위성 전환선을 한 canonical plan으로 계산한다.

    즉시 Hard Cap 축소 검토가 있으면 그 첫 분할 재원을 CTA보다 먼저 선택한다.
    명시적인 ``bridge_source_tickers``가 있으면 허용된 재원 대안을 같은 동결 입력과
    신선도 관문으로 비교하되, 하나라도 불완전하면 부분 수량을 노출하지 않는다.
    """
    from analyzers.execution_lineage import finalize_execution_plan
    from analyzers.adaptive_engine import (
        satellite_envelope,
    )
    from analyzers.policy_adapter import normalize_market_state

    structure = _m1_structure_without_execution_prices(
        context,
        growth_bucket_transition_floor_pct=growth_bucket_transition_floor_pct,
    )
    transition_priorities = dict(
        structure.get("portfolio_transition_priorities") or {})
    immediate_hard_cap_actions = list(
        transition_priorities.get("immediate_hard_cap_actions") or [])
    selected_source = str(
        (immediate_hard_cap_actions[0] if immediate_hard_cap_actions else {}).get(
            "ticker") or "CTA").upper()
    selected_bridge = f"{selected_source}_TO_INTEGRATED_GROWTH_BUCKET"
    highest_priority = bool(
        not immediate_hard_cap_actions
        or selected_source == str(
            immediate_hard_cap_actions[0].get("ticker") or "").upper())
    valid_sources = []
    for raw in [*(row.get("ticker") for row in immediate_hard_cap_actions), "CTA"]:
        ticker = str(raw or "").upper()
        if ticker and ticker not in valid_sources:
            valid_sources.append(ticker)
    requested_sources = []
    for raw in bridge_source_tickers or []:
        ticker = str(raw or "").upper()
        if ticker and ticker not in requested_sources:
            requested_sources.append(ticker)
    rejected_sources = [ticker for ticker in requested_sources
                        if ticker not in valid_sources]
    comparison_requested = bool(requested_sources)
    evaluated_sources = [ticker for ticker in requested_sources
                         if ticker in valid_sources]
    if selected_source not in evaluated_sources:
        evaluated_sources.insert(0, selected_source)
    if not evaluated_sources:
        evaluated_sources = [selected_source]

    transition_priorities.update({
        "selected_bridge": selected_bridge,
        "selected_bridge_ticker": selected_source,
        "selected_bridge_is_highest_priority": highest_priority,
        "selected_CTA_bridge_is_highest_priority": bool(
            selected_source == "CTA" and highest_priority),
        "available_bridge_source_tickers": valid_sources,
    })
    base = {
        "kind": "M1_TRANSITION",
        "review_only": True,
        "scope": "PORTFOLIO_TRANSITION_WITH_POLICY_PRIORITY_BRIDGE",
        "selected_bridge": selected_bridge,
        "selected_bridge_ticker": selected_source,
        "bridge_comparison_requested": comparison_requested,
        "evaluated_bridge_source_tickers": evaluated_sources,
        "rejected_bridge_source_tickers": rejected_sources,
        "global_optimizer": False,
        "orders_enabled": False,
        "orders": [],
        "executable": False,
    }

    gate = (
        _gate(context, "SELL", selected_source, check_freshness=False)
        or _gate(context, "BUY", "QQQM", check_freshness=False)
    )
    if gate:
        return finalize_execution_plan({
            **base,
            **gate,
            **structure,
            "portfolio_transition_priorities": transition_priorities,
        }, context)

    execution_freshness = _execution_freshness_evidence(
        context, tickers=[*evaluated_sources, "QQQM"])
    if (execution_freshness is not None
            and execution_freshness["state"] == "STALE_EXECUTION_INPUTS"):
        return finalize_execution_plan({
            **base,
            "state": "STALE_EXECUTION_INPUTS",
            "reason": "선택 또는 비교한 M1 재원 가격이 거래 계산 허용 범위를 초과",
            "execution_freshness": execution_freshness,
            **structure,
            "portfolio_transition_priorities": transition_priorities,
            "quantity_evidence": {
                "status": "UNAVAILABLE",
                "reason": "실행 가격 신선도 기준 미충족",
                "price_independent_structure_preserved": True,
            },
        }, context)

    total = float(context.get("total_value_usd") or 0.0)
    fx = finite_or_none(context.get("fx_rate"))
    prices = {str(ticker).upper(): value for ticker, value in
              (context.get("prices") or {}).items()}
    qqqm_px = finite_or_none(prices.get("QQQM"))
    missing_prices = [ticker for ticker in evaluated_sources
                      if not finite_or_none(prices.get(ticker))]
    if total <= 0 or not fx or not qqqm_px or missing_prices:
        return finalize_execution_plan({**base, "state": "NEEDS_INPUT",
            "reason": "총자산·환율·QQQM 및 선택 재원 가격 필요",
            "missing_price_tickers": missing_prices,
            "execution_freshness": execution_freshness,
            **structure,
            "portfolio_transition_priorities": transition_priorities,
        }, context)
    cfg = _costs(cost_overrides)
    mvs = {
        str(ticker).upper(): max(0.0, float(value or 0.0))
        for ticker, value in (context.get("market_values") or {}).items()
    }
    qqqm_mv = float(mvs.get("QQQM") or 0.0)
    market_state = normalize_market_state(context.get("market_state"))
    weights_before = {
        ticker: value / total * 100.0 for ticker, value in mvs.items()
    }
    satellite_themes = {
        str(ticker).upper(): str(group)
        for ticker, group in (context.get("satellite_theme_by_ticker") or {}).items()
        if str(group or "").strip()
    }
    satellite = satellite_envelope(
        weights_before,
        total_value_usd=total,
        market_state=market_state,
        theme_by_ticker=satellite_themes,
    )
    satellite_pct = float(satellite.get("total_weight_pct") or 0.0)
    satellite_mv = satellite_pct / 100.0 * total
    configured_floor = min(
        0.08,
        float(ADAPTIVE_GROWTH_POLICY["growth_by_state"][market_state]["QQQM"]["target"]),
    ) * 100.0
    transition_floor_pct = (
        configured_floor if growth_bucket_transition_floor_pct is None
        else max(0.0, float(growth_bucket_transition_floor_pct))
    )
    settled_cash = max(0.0, float(context.get("cash_usd") or 0.0))
    effective_fx, new_usd = _effective_fx(
        max(0, int(new_capital_krw or 0)), float(fx), cfg)
    cash_reconciliation = dict(context.get("cash_reconciliation") or {})
    settlement_ready = bool(cash_reconciliation.get("settlement_ready"))
    if include_settled_cash and not settlement_ready:
        cash_evidence = {
            "status": str(cash_reconciliation.get("status") or "MISSING"),
            "label": str(cash_reconciliation.get("label") or "현금 증거 확인 필요"),
            "reason": str(cash_reconciliation.get("reason") or "CASH 원장 금액이 유효하지 않음"),
            "reconciliation_date": cash_reconciliation.get("reconciliation_date"),
            "observed_at": cash_reconciliation.get("observed_at"),
            "confirmation_source": cash_reconciliation.get("confirmation_source"),
            "human_confirmed": bool(cash_reconciliation.get("human_confirmed")),
            "accounting_ready": bool(cash_reconciliation.get("accounting_ready")),
            "settlement_ready": False,
            "known_ledger_cash_usd": cash_reconciliation.get("ledger_cash_usd"),
            "known_broker_cash_usd": cash_reconciliation.get("broker_cash_usd"),
            "recovery": {
                "required_only_when_using_existing_cash": True,
                "primary_action": "CORRECT_AVAILABLE_CASH_LEDGER",
                "primary_action_label": "거래·현금 기록에서 실제 사용 가능 USD 확인·수정",
                "alternative_action": "RECALCULATE_WITHOUT_SETTLED_CASH",
                "alternative_action_label": "기존 현금을 쓰지 않으면 원장 현금 제외로 다시 계산",
                "repeat_rule": "유효한 CASH 원장은 시간 경과만으로 만료되지 않음",
            },
        }
        return finalize_execution_plan({
            **base,
            "state": "BLOCKED_CASH",
            "reason": "CASH 원장 금액이 유효하지 않아 M1 재원으로 사용할 수 없음",
            "include_settled_cash": True,
            "settled_cash_requested_for_funding": True,
            "settled_cash_selected_for_funding": False,
            "settled_cash_available_usd": round(settled_cash, 2),
            "settled_cash_usable_usd": 0.0,
            "post_trade_cash_usd": None,
            "cash_evidence": cash_evidence,
            "portfolio_transition_priorities": transition_priorities,
            "execution_freshness": execution_freshness,
            "quantity_evidence": {
                "status": "UNAVAILABLE",
                "reason": "CASH 원장 금액이 유효하지 않음",
            },
            "tax_basis_evidence": {
                "status": "UNAVAILABLE",
                "current_profit_claim_allowed": False,
                "average_cost_claim_allowed": False,
                "reason": "세금원가 증거는 주문수량 증거와 별도임",
            },
        }, context)
    selected_settled_cash_usd = settled_cash if include_settled_cash else 0.0
    growth_bucket_before_pct = (
        (qqqm_mv + satellite_mv) / total * 100.0 if total else 0.0)
    immediate_by_ticker = {
        str(row.get("ticker") or "").upper(): row
        for row in immediate_hard_cap_actions
    }

    def _simulate_bridge(source_ticker: str) -> dict:
        source_price = float(finite_or_none(prices.get(source_ticker)) or 0.0)
        source_mv = float(mvs.get(source_ticker) or 0.0)
        source_row = dict(immediate_by_ticker.get(source_ticker) or {})
        if source_row:
            sell_budget = max(0.0, float(
                source_row.get("indicative_proceeds_usd") or 0.0))
            source_target_pct = float(source_row["review_target_pct"])
            sell_scope = (
                "FIRST_INSTALLMENT_TO_SOFT_MAX"
                if int(source_row.get("installment_count") or 1) > 1
                else "TRIM_TO_SOFT_MAX"
            )
            priority_class = "IMMEDIATE_HARD_CAP_ACTION"
        else:
            sell_budget = max(
                0.0, source_mv - total * cta_target_weight_pct / 100.0)
            source_target_pct = float(cta_target_weight_pct)
            sell_scope = "CTA_TRANSITION_TARGET"
            priority_class = "CTA_TRANSITION_BRIDGE"
        authoritative_quantity = finite_or_none(
            (context.get("quantities") or {}).get(source_ticker))
        max_holding = max(0, int(math.floor(
            authoritative_quantity + 1e-9
            if authoritative_quantity is not None
            else source_mv / source_price + 1e-9)))
        sell_qty = min(
            max_holding,
            max(0, int(math.floor(sell_budget / source_price + 1e-9))),
        )
        sell_notional = sell_qty * source_price
        sell_fee = _commission(sell_notional, cfg)
        sell_proceeds = max(0.0, sell_notional - sell_fee)
        available = sell_proceeds + selected_settled_cash_usd + new_usd

        max_required_qty = max(0, int(math.ceil(
            max(0.0, (total + new_usd) * transition_floor_pct / 100.0
                - qqqm_mv - satellite_mv) / float(qqqm_px) + 2.0)))
        required_buy_qty = 0
        for quantity in range(max_required_qty + 1):
            notional = quantity * float(qqqm_px)
            fee = _commission(notional, cfg)
            total_after_candidate = total + new_usd - sell_fee - fee
            bucket_after_candidate = (
                (qqqm_mv + satellite_mv + notional)
                / total_after_candidate * 100.0
                if total_after_candidate > 0 else 0.0)
            if bucket_after_candidate >= transition_floor_pct - 1e-9:
                required_buy_qty = quantity
                break
        required_buy_notional = required_buy_qty * float(qqqm_px)
        required_buy_fee = _commission(required_buy_notional, cfg)
        funding_required = required_buy_notional + required_buy_fee
        buy_qty = min(
            required_buy_qty,
            _max_whole_shares(available, float(qqqm_px), cfg),
        )
        buy_notional = buy_qty * float(qqqm_px)
        buy_fee = _commission(buy_notional, cfg)
        buy_total = buy_notional + buy_fee
        shortfall = max(0.0, funding_required - available)
        funding_residual = max(0.0, available - buy_total)

        remaining_use = buy_total
        used_sell = min(sell_proceeds, remaining_use)
        remaining_use -= used_sell
        used_new = min(new_usd, remaining_use)
        remaining_use -= used_new
        used_settled_cash = min(selected_settled_cash_usd, remaining_use)
        post_trade_cash = max(
            0.0, settled_cash + sell_proceeds + new_usd - buy_total)
        total_after = max(0.0, total + new_usd - sell_fee - buy_fee)
        post_mvs = dict(mvs)
        post_mvs[source_ticker] = max(0.0, source_mv - sell_notional)
        post_mvs["QQQM"] = qqqm_mv + buy_notional
        weights_after = {
            ticker: value / total_after * 100.0
            for ticker, value in post_mvs.items() if total_after > 0
        }
        satellite_after = satellite_envelope(
            weights_after,
            total_value_usd=total_after,
            market_state=market_state,
            theme_by_ticker=satellite_themes,
        )
        source_after_pct = (
            post_mvs[source_ticker] / total_after * 100.0
            if total_after else 0.0)
        qqqm_after_pct = (
            post_mvs["QQQM"] / total_after * 100.0 if total_after else 0.0)
        satellite_after_pct = float(
            satellite_after.get("total_weight_pct") or 0.0)
        growth_bucket_after_pct = qqqm_after_pct + satellite_after_pct
        orders = []
        if sell_qty:
            orders.append({
                "stage": "M1_1_POLICY_PRIORITY_TRIM",
                "action": "SELL",
                "ticker": source_ticker,
                "quantity": sell_qty,
                "price_usd": round(source_price, 4),
                "notional_usd": round(sell_notional, 2),
                "commission_usd": round(sell_fee, 2),
            })
        if buy_qty:
            orders.append({
                "stage": "M1_2_QQQM_STRUCTURE",
                "action": "BUY",
                "ticker": "QQQM",
                "quantity": buy_qty,
                "price_usd": round(float(qqqm_px), 4),
                "notional_usd": round(buy_notional, 2),
                "commission_usd": round(buy_fee, 2),
            })
        return {
            "source_ticker": source_ticker,
            "selected": source_ticker == selected_source,
            "priority_class": priority_class,
            "sell_scope": sell_scope,
            "source_target_weight_pct": round(source_target_pct, 4),
            "source_weight_before_pct": round(source_mv / total * 100.0, 4),
            "source_weight_after_pct": round(source_after_pct, 4),
            "sell_quantity": sell_qty,
            "sellable_quantity_source": (
                "authoritative_portfolio_snapshot"
                if authoritative_quantity is not None
                else "market_value_divided_by_snapshot_price"),
            "sell_price_usd": round(source_price, 4),
            "sell_notional_usd": round(sell_notional, 2),
            "sell_commission_usd": round(sell_fee, 2),
            "net_sell_proceeds_usd": round(sell_proceeds, 2),
            "required_QQQM_quantity": required_buy_qty,
            "planned_QQQM_quantity": buy_qty,
            "QQQM_buy_price_usd": round(float(qqqm_px), 4),
            "QQQM_buy_notional_usd": round(buy_notional, 2),
            "QQQM_buy_commission_usd": round(buy_fee, 2),
            "funding_required_usd": round(funding_required, 2),
            "funding_available_usd": round(available, 2),
            "cash_shortfall_usd": round(shortfall, 2),
            "funding_residual_usd": round(funding_residual, 2),
            "used_source_proceeds_usd": round(used_sell, 2),
            "used_new_capital_usd": round(used_new, 2),
            "used_settled_cash_usd": round(used_settled_cash, 2),
            "post_trade_cash_usd": round(post_trade_cash, 2),
            "post_total_value_usd": round(total_after, 2),
            "post_trade_weights": {
                "selected_source_pct": round(source_after_pct, 4),
                "CTA_pct": round(
                    post_mvs.get("CTA", 0.0) / total_after * 100.0, 4)
                    if total_after else 0.0,
                "QQQM_pct": round(qqqm_after_pct, 4),
                "satellite_pct": round(satellite_after_pct, 4),
                "QQQM_plus_satellite_pct": round(
                    growth_bucket_after_pct, 4),
            },
            "integrated_growth_bucket": {
                "market_state": market_state,
                "transition_floor_pct": round(transition_floor_pct, 4),
                "before_pct": round(growth_bucket_before_pct, 4),
                "after_pct": round(growth_bucket_after_pct, 4),
                "QQQM_before_pct": round(qqqm_mv / total * 100.0, 4),
                "QQQM_after_pct": round(qqqm_after_pct, 4),
                "satellite_before_pct": round(satellite_pct, 4),
                "satellite_after_pct": round(satellite_after_pct, 4),
                "satellite_theme_evidence_before": satellite.get("theme_evidence"),
                "satellite_theme_evidence_after": satellite_after.get("theme_evidence"),
                "unclassified_satellite_tickers_before": list(
                    satellite.get("unclassified_tickers") or []),
                "unclassified_satellite_tickers_after": list(
                    satellite_after.get("unclassified_tickers") or []),
                "satellite_theme_weights_before_pct": dict(
                    satellite.get("theme_weights_pct") or {}),
                "satellite_theme_weights_after_pct": dict(
                    satellite_after.get("theme_weights_pct") or {}),
                "satellite_limit_violations_before": list(
                    satellite.get("violations") or []),
                "satellite_limit_violations_after": list(
                    satellite_after.get("violations") or []),
                "required_QQQM_quantity": required_buy_qty,
                "planned_QQQM_quantity": buy_qty,
                "floor_met_after_plan": bool(
                    growth_bucket_after_pct >= transition_floor_pct - 1e-9),
            },
            "orders": orders,
        }

    bridge_alternatives = [
        _simulate_bridge(ticker) for ticker in evaluated_sources]
    selected = next(
        row for row in bridge_alternatives
        if row["source_ticker"] == selected_source)
    shortfall = float(selected["cash_shortfall_usd"])
    state = "REVIEW_ONLY" if shortfall <= 0.01 else "NEEDS_FUNDING_SOURCE"
    source_funding_name = f"{selected_source}_NET_PROCEEDS"
    plan = {
        **base, "state": state,
        "reason": "정책 우선순위와 통합 성장 전환선을 결속한 M1 검토안이며 사용자 승인 전 주문이 아님",
        "new_capital_krw": int(new_capital_krw or 0),
        "new_capital_usd": round(new_usd, 2),
        "spot_fx_rate": round(float(fx), 4),
        "effective_fx_rate": round(effective_fx, 4),
        "fx_spread_bps": round(float(cfg.get("fx_spread_bps") or 0.0), 4),
        "include_settled_cash": bool(include_settled_cash),
        "settled_cash_selected_for_funding": bool(include_settled_cash),
        "existing_settled_cash_usd": round(selected_settled_cash_usd, 2),
        "settled_cash_available_usd": round(settled_cash, 2),
        "settled_cash_used_usd": selected["used_settled_cash_usd"],
        "settled_cash_used": bool(
            float(selected["used_settled_cash_usd"]) > 0.005),
        "funding_application_order": [
            source_funding_name, "NEW_CAPITAL", "EXISTING_SETTLED_CASH"],
        "post_trade_cash_usd": selected["post_trade_cash_usd"],
        "selected_funding_residual_usd": selected["funding_residual_usd"],
        "funding_sources": [
            {
                "source": source_funding_name,
                "amount_usd": selected["net_sell_proceeds_usd"],
                "selected": bool(selected["net_sell_proceeds_usd"] > 0),
                "used_usd": selected["used_source_proceeds_usd"],
            },
            {
                "source": "EXISTING_SETTLED_CASH",
                "amount_usd": round(selected_settled_cash_usd, 2),
                "selected": bool(include_settled_cash),
                "used_usd": selected["used_settled_cash_usd"],
                "settlement_ready": settlement_ready,
            },
            {
                "source": "NEW_CAPITAL",
                "amount_usd": round(new_usd, 2),
                "amount_krw": int(new_capital_krw or 0),
                "selected": bool(new_usd > 0),
                "used_usd": selected["used_new_capital_usd"],
            },
        ],
        "funding_required_usd": selected["funding_required_usd"],
        "funding_available_usd": selected["funding_available_usd"],
        "cash_shortfall_usd": selected["cash_shortfall_usd"],
        "funding_options": (["NEW_CASH", "ADDITIONAL_APPROVED_SELL", "DEFER_TRANSITION"]
                            if shortfall > 0.01 else []),
        "orders": selected["orders"],
        "post_trade_weights": selected["post_trade_weights"],
        "integrated_growth_bucket": selected["integrated_growth_bucket"],
        "bridge_alternatives": bridge_alternatives,
        "portfolio_transition_priorities": transition_priorities,
        "execution_freshness": execution_freshness,
        "stages": [
            "M1_1_POLICY_PRIORITY_TRIM",
            "M1_2_QQQM_STRUCTURE",
            "M1_3_RECONCILE",
        ],
        "quantity_evidence": {
            "status": "COMPLETE",
            "holdings_source": "authoritative_portfolio_snapshot",
            "price_source": "fresh_execution_prices",
            "sellable_quantity_known": True,
            "tax_basis_required_for_quantity": False,
        },
        "tax_basis_evidence": {
            "status": "UNAVAILABLE", "current_profit_claim_allowed": False,
            "average_cost_claim_allowed": False,
            "reason": "브로커 평단과 완전한 FIFO 로트가 결속되지 않은 M1 구조 계산",
        },
    }
    return finalize_execution_plan(plan, context)


def _deep_buy_cap_quantity(context: dict, ticker: str, quantity: int,
                           price: float, costs: dict) -> dict:
    """고정 탄약은 계좌 내부 재배치다. 수수료 차감 후 성장 상한을 검사한다."""
    from config import ADAPTIVE_RUNTIME_POLICY

    total = finite_or_none(context.get("total_value_usd"))
    raw_values = context.get("market_values")
    if total is None or total <= 0 or not isinstance(raw_values, Mapping):
        return {"state": "BLOCKED_CAP_EVIDENCE", "quantity": 0,
                "reason": "딥바이 사후 상한 검증에 유효한 총자산·보유 평가액 필요"}
    values = {str(k).upper(): finite_or_none(v) for k, v in raw_values.items()}
    if any(v is None or v < 0 for v in values.values()):
        return {"state": "BLOCKED_CAP_EVIDENCE", "quantity": 0,
                "reason": "보유 평가액 누락·비수치·음수로 사후 상한 검증 불가"}
    caps = dict(ADAPTIVE_RUNTIME_POLICY["deep_buy"]["engaged_wartime_caps"])
    # 운영 로더는 상태 사전배치를 교전 상한으로 바꾼 뒤 전술 제한을 합성한다.
    # 구 호출자는 기존 실효 상한을 보수적으로 유지하며 임의로 상향하지 않는다.
    cap_input = context.get("deep_buy_qld_cap_pct", context.get("qld_effective_cap_pct"))
    if cap_input is not None:
        cap = finite_or_none(cap_input)
        if cap is None or cap < 0:
            return {"state": "BLOCKED_CAP_EVIDENCE", "quantity": 0,
                    "reason": "QLD 실효 상한이 유효하지 않음"}
        caps["QLD"] = min(caps["QLD"], cap / 100.0)
    strategic = destination_strategic_tickers()
    satellite_value = sum(v for t, v in values.items() if t not in strategic)
    before = {"QLD": values.get("QLD", 0.0),
              "QQQM": values.get("QQQM", 0.0) + satellite_value}

    def after(qty):
        denominator = total - _commission(qty * price, costs) if qty else total
        return {t: ((mv + (qty * price if t == ticker else 0.0)) / denominator
                    if denominator > 0 else math.inf) for t, mv in before.items()}

    low, high = 0, quantity
    while low < high:
        middle = (low + high + 1) // 2
        if all(value <= caps[t] + 1e-12 for t, value in after(middle).items()):
            low = middle
        else:
            high = middle - 1
    return {
        "state": "WITHIN_CAPS" if low else "BLOCKED_HARD_CAP",
        "quantity": low,
        "requested_quantity": quantity,
        "quantity_reduced": low < quantity,
        "reason": "교전·전술 상한과 수수료 차감 후 QLD 및 QQQM+위성 비중 검증",
        "denominator_basis": "CURRENT_PORTFOLIO_VALUE_MINUS_COMMISSION",
        "caps_pct": {t: cap * 100.0 for t, cap in caps.items()},
        "before_pct": {t: mv / total * 100.0 for t, mv in before.items()},
        "after_pct": {t: value * 100.0 for t, value in after(low).items()},
        "qqqm_includes_satellites": True,
    }


def plan_deep_buy_scenario(
    context: dict, *, qqq_mdd_pct: float | None = None,
    available_capital_krw: int = 0, scout_executed: bool = False,
    sma20_confirmed: bool = False, sma60_confirmed: bool = False,
    cost_overrides: dict | None = None,
) -> dict:
    """신전략 딥바이 지시를 정수 수량으로 투영하는 REVIEW_ONLY 시나리오."""
    from analyzers.adaptive_engine import adaptive_mdd_directive
    from analyzers.execution_lineage import finalize_execution_plan

    mdd = finite_or_none(qqq_mdd_pct)
    if mdd is not None and mdd > 0:
        mdd = -mdd
    # Explicit *_pct inputs are percentage points even below 1%; the observed
    # context fallback below is already a fractional drawdown.
    if mdd is not None:
        mdd /= 100.0
    actual_gear = (context.get("crisis_scenario") or {}).get("gear_state")
    scenario_gear = actual_gear
    if scout_executed and str(actual_gear or "standby") == "standby":
        scenario_gear = "scout_qqq"
    directive = adaptive_mdd_directive(
        qqq_mdd=mdd if mdd is not None else finite_or_none(context.get("qqq_mdd")),
        market_state=str(context.get("market_state") or "Green"),
        gear_state=scenario_gear,
        sma20_confirmed=bool(sma20_confirmed),
        sma60_confirmed=bool(sma60_confirmed),
        risk_buys_blocked=bool((context.get("strategy_controls") or {}).get("block_all_risk_buys")),
        qld_buys_blocked="QLD" in {
            str(ticker).upper()
            for ticker in ((context.get("strategy_controls") or {}).get(
                "blocked_buy_tickers") or ())
        },
        data_ready=(context.get("data_quality") or {}).get("level") not in {"blocked", "unknown"},
    )
    base = {"kind": "DEEP_BUY_SCENARIO", "state": directive.get("state"),
            "directive": directive, "review_only": True, "orders_enabled": False,
            "orders": [], "executable": False,
            "scenario_assumptions": {
                "qqq_mdd_pct": round(mdd * 100.0, 4) if mdd is not None else None,
                "scout_executed": bool(scout_executed),
                "gear_state_used": scenario_gear,
                "sma20_confirmed": bool(sma20_confirmed),
                "sma60_confirmed": bool(sma60_confirmed),
            },
            "capital_basis": "FIXED_APPROVED_AMMO_SNAPSHOT",
            "requested_supplemental_capital_krw": int(available_capital_krw or 0),
            "supplemental_capital_included_in_denominator": False}
    review_action = next((a for a in directive.get("actions") or []
                          if a.get("action") == "REVIEW_BUY"), None)
    if not review_action:
        return finalize_execution_plan(base, context)
    ticker = str(review_action.get("ticker") or "").upper()
    ammo_snapshot = context.get("deep_buy_ammo") or {}
    from analyzers.deep_buy_ammo import tranche_budget, verify_ammo_snapshot

    ammo_verification = verify_ammo_snapshot(ammo_snapshot)
    base["ammo_snapshot"] = {
        "cycle_id": ammo_snapshot.get("cycle_id"),
        "snapshot_hash": ammo_snapshot.get("snapshot_hash"),
        "status": ammo_verification["status"],
        "initial_ammo_usd": finite_or_none(
            ammo_snapshot.get("initial_ammo_usd")),
        "supplemental_ammo_usd": finite_or_none(
            ammo_snapshot.get("supplemental_ammo_usd")) or 0.0,
        "verification_reasons": ammo_verification["reasons"],
    }
    if not ammo_verification["valid"]:
        base.update({
            "state": "NEEDS_AMMO_SNAPSHOT",
            "reason": (
                "사용자 승인으로 고정된 v2 딥바이 탄약 스냅샷이 없어 "
                "40/30/30 수량을 계산하지 않습니다."
            ),
            "quantity_evidence": {
                "status": "UNAVAILABLE",
                "reason": "NEEDS_AMMO_SNAPSHOT",
                "model_arithmetic_allowed": False,
            },
        })
        return finalize_execution_plan(base, context)
    gate = _gate(context, "BUY", ticker, requires_settled_cash=False)
    if gate:
        return finalize_execution_plan({**base, **gate}, context)
    execution_freshness = _execution_freshness_evidence(
        context, tickers=[ticker])
    price = finite_or_none((context.get("prices") or {}).get(ticker))
    if not price or price <= 0:
        return finalize_execution_plan({**base, "state": "NEEDS_INPUT",
            "reason": "딥바이 수량에는 유효한 종목 가격이 필요"}, context)
    cfg = _costs(cost_overrides)
    tranche = str(review_action.get("tranche") or "").upper()
    budget = tranche_budget(ammo_snapshot, tranche)
    qty = _max_whole_shares(budget, price, cfg)
    if qty <= 0:
        base.update({
            "state": "NO_WHOLE_SHARE",
            "reason": (
                f"고정 탄약의 {tranche} 예산 ${budget:,.2f}로 "
                f"{ticker} 정수 1주와 수수료를 충당할 수 없습니다."
            ),
            "initial_ammo_usd": round(
                float(ammo_snapshot["initial_ammo_usd"]), 2),
            "tranche_budget_usd": round(budget, 2),
            "cycle_id": ammo_snapshot["cycle_id"],
            "ammo_snapshot_hash": ammo_snapshot["snapshot_hash"],
        })
        if execution_freshness is not None:
            base["execution_freshness"] = execution_freshness
        return finalize_execution_plan(base, context)
    cap_check = _deep_buy_cap_quantity(context, ticker, qty, price, cfg)
    base["cap_check"] = cap_check
    if cap_check["state"].startswith("BLOCKED_"):
        base.update(state=cap_check["state"], reason=cap_check["reason"])
        return finalize_execution_plan(base, context)
    qty = cap_check["quantity"]
    notional = qty * price
    fee = _commission(notional, cfg)
    base["orders"] = [{"stage": directive.get("level"), "action": "REVIEW_BUY",
                       "tranche": review_action.get("tranche"),
                       "ticker": ticker, "quantity": qty, "price_usd": round(price, 4),
                       "notional_usd": round(notional, 2), "commission_usd": round(fee, 2)}]
    base["state"] = "REVIEW_ONLY"
    base["reason"] = (
        "동일 cycle_id/hash의 고정 탄약 분모로 계산한 승인 전 검토값이며 "
        "사용 가능 CASH 원장과 사용자 주문 승인을 별도로 확인해야 함"
    )
    base["initial_ammo_usd"] = round(float(ammo_snapshot["initial_ammo_usd"]), 2)
    base["tranche_budget_usd"] = round(budget, 2)
    base["cycle_id"] = ammo_snapshot["cycle_id"]
    base["ammo_snapshot_hash"] = ammo_snapshot["snapshot_hash"]
    base["funding_fraction"] = float(review_action.get("funding_fraction") or 0.0)
    base["settlement_execution_required"] = True
    base["quantity_evidence"] = {
        "status": "COMPLETE",
        "ammo_snapshot_verified": True,
        "cycle_id": ammo_snapshot["cycle_id"],
        "snapshot_hash": ammo_snapshot["snapshot_hash"],
        "model_arithmetic_allowed": False,
    }
    base["engaged_wartime_caps_pct"] = directive.get("engaged_wartime_caps_pct")
    if execution_freshness is not None:
        base["execution_freshness"] = execution_freshness
    return finalize_execution_plan(base, context)


def attach_paired_tax_preview(plan: dict, context: dict, *, trade_date: str | None = None) -> dict:
    """ASK와 MCP가 같은 FIFO 가상매도 근거 상태를 붙이도록 하는 공통 후처리."""
    if str(plan.get("kind")) != "PAIRED_REBALANCE" or not plan.get("sell_quantity"):
        return plan
    try:
        from analyzers.tax_estimator import preview_hypothetical_sale

        plan["tax_preview"] = preview_hypothetical_sale(
            ticker=str(plan.get("source_ticker") or ""),
            quantity=plan["sell_quantity"],
            price_usd=plan["sell_price_usd"],
            fx_rate=context.get("fx_rate"),
            trade_date=trade_date or date.today().isoformat(),
        )
    except Exception as exc:
        plan["tax_preview"] = {
            "status": "UNAVAILABLE",
            "reason": f"가상 세금 계산 실패: {type(exc).__name__}",
        }
    return plan


def attach_paired_comparison_tax_preview(
    plan: dict, context: dict, *, trade_date: str | None = None,
) -> dict:
    """대안 비교의 공통 매도 한 번에 FIFO 가상세금 근거를 결속한다."""
    if str(plan.get("kind")) != "PAIRED_REBALANCE_COMPARISON":
        return plan
    sale = dict(plan.get("shared_source_sale") or {})
    if not sale.get("quantity"):
        return plan
    try:
        from analyzers.tax_estimator import preview_hypothetical_sale

        preview = preview_hypothetical_sale(
            ticker=str(sale.get("ticker") or ""),
            quantity=sale["quantity"],
            price_usd=sale["price_usd"],
            fx_rate=context.get("fx_rate"),
            trade_date=trade_date or date.today().isoformat(),
        )
    except Exception as exc:
        preview = {
            "status": "UNAVAILABLE",
            "reason": f"가상 세금 계산 실패: {type(exc).__name__}",
        }
    sale["tax_preview"] = preview
    plan["shared_source_sale"] = sale
    alternatives = []
    for raw in plan.get("alternatives") or []:
        item = dict(raw)
        item["tax_preview"] = preview
        alternatives.append(item)
    plan["alternatives"] = alternatives
    return plan
