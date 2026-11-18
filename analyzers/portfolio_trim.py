"""Project the verified production trim judgment for current consumers."""

from datetime import date, timezone
import re
from zoneinfo import ZoneInfo

from config import ADAPTIVE_GROWTH_POLICY, ADAPTIVE_RUNTIME_POLICY
from numeric_utils import finite_or_none
from research_observations import digest


BASIS_LABEL = "정책 회계 비중 · 자산 평가액과 현금성 자산의 합계 기준"
TRIM_REVIEW = "REVIEW_TRIM_TO_SOFT_MAX"
WATCH_DILUTION = "WATCH_NATURAL_DILUTION"
RULE_LABELS = {
    "state": "시장 상태",
    "cutloss": "QQQ 추세 컷로스",
    "bubble": "거품 제한",
    "hourglass": "모래시계",
    "vix_move": "VIX·MOVE 방어",
    "wartime": "전시 상한",
    "deep_buy_engaged": "딥바이 교전",
}


def _day(value):
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return None


def _ticker(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,14}", value) is not None


def _row_reason(sale, rule_label):
    if sale["action"] == WATCH_DILUTION:
        reason = "상한 초과 · 자연 희석 관찰"
    elif sale.get("risk_or_crisis_override") is True:
        reason = "상한 초과 · 위험 우선 조건으로 즉시 축소 검토"
    elif (finite_or_none(sale.get("month_end_streak")) or 0) >= ADAPTIVE_RUNTIME_POLICY[
        "hard_cap_persistence"
    ]["month_end_streak"]:
        reason = "상한 초과 · 완료 월말에 연속 초과 확인"
    else:
        reason = "상한 초과폭이 즉시 축소 검토 기준에 도달"
    return f"{rule_label} 적용 · {reason}" if rule_label else reason


def portfolio_trim_judgment(console, *, now):
    """Project the production Hard Cap plan, treating missing evidence as unavailable."""
    if now.utcoffset() is None:
        raise ValueError("An aware observation time is required")
    authority = console.get("authority") or {}
    execution = console.get("execution") or {}
    portfolio = console.get("portfolio") or {}
    source = console.get("source_as_of") or {}
    policy_day = _day(source.get("policy"))
    portfolio_day = _day(source.get("portfolio"))
    regime = console.get("regime") or {}
    price = ((regime.get("data_quality") or {}).get("price_freshness") or {}).get("QQQ_PRICE") or {}
    observed_session = _day(price.get("observation_date"))
    cutloss = regime.get("adaptive_cutloss") or {}
    policy = console.get("policy_snapshot") or {}
    base = {
        "state": "UNAVAILABLE",
        "policy_as_of": policy_day,
        "portfolio_as_of": portfolio_day,
        "price_as_of": observed_session,
        "policy_version": authority.get("production_policy_version"),
        "policy_revision": policy.get("policy_revision"),
        "basis_label": BASIS_LABEL,
        "rows": [],
        "qld_limit_pct": None,
        "risk_buys_blocked": None,
        "blocked_buy_tickers": [],
        "control_reasons": [],
    }

    def result(**changes):
        data = {**base, **changes}
        return {**data, "observed_at": now.astimezone(timezone.utc).isoformat(),
                "judgment_sha256": digest(data)}

    if authority.get("adaptive_production") is not True:
        return result(reason="현재 생산 정책의 감축 판단을 확인해야 합니다.")
    if (execution.get("state") != "READY"
            or execution.get("actions_usable") is False
            or (portfolio.get("accounting") or {}).get("valid") is not True):
        return result(reason="정책 판단에 쓸 보유·현금·시장 자료를 확인해야 합니다.")
    if (policy_day is None or policy_day != portfolio_day
            or policy_day > now.astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()):
        return result(reason="정책과 포트폴리오의 기준일이 일치해야 합니다.")
    if (not observed_session or observed_session != price.get("latest_completed_session_date")
            or price.get("age_sessions") != 0
            or cutloss.get("evidence_status") != "CONFIRMED"
            or cutloss.get("price_asof") != observed_session
            or observed_session > policy_day):
        return result(reason="최신 완료 QQQ 세션과 추세 근거를 확인해야 합니다.")
    saved_cap = policy.get("qld_effective_cap") or {}
    qld_cap = finite_or_none(saved_cap.get("cap"))
    cutloss_caps = ADAPTIVE_GROWTH_POLICY["tactical_overrides"]["cutloss_qld_caps"]
    if (qld_cap is None or not 0 <= qld_cap <= 1
            or (saved_cap.get("candidates") or {}).get("cutloss") != cutloss_caps.get(cutloss.get("status"))):
        return result(reason="저장된 실효 상한과 최신 QQQ 추세 판정을 대조해야 합니다.")

    destination = (console.get("strategy_horizons") or {}).get("destination") or {}
    decision = destination.get("shadow_decision") or {}
    plan = decision.get("hard_cap_plan") or {}
    sales = plan.get("sales")
    if (decision.get("policy_authority") != "PRODUCTION"
            or plan.get("state") not in {"REVIEW_ONLY", "NO_HARD_CAP_ACTION"}
            or not isinstance(sales, list)
            or (plan["state"] == "NO_HARD_CAP_ACTION" and sales)):
        return result(reason="현재 생산 정책의 상한 검토 결과가 필요합니다.")

    rows, seen = [], set()
    for sale in sales:
        if not isinstance(sale, dict):
            return result(reason="상한 검토 결과의 형식과 범위를 확인해야 합니다.")
        ticker = sale.get("ticker")
        current = finite_or_none(sale.get("current_pct"))
        limit = finite_or_none(sale.get("hard_cap_pct"))
        action = sale.get("action")
        if (not _ticker(ticker) or current is None or limit is None or not 0 <= limit <= current <= 100
                or ticker in seen or action not in {TRIM_REVIEW, WATCH_DILUTION}):
            return result(reason="상한 검토 결과의 형식과 범위를 확인해야 합니다.")
        seen.add(ticker)
        if current == limit:
            continue  # The shared planner rounds displayed percentages to four places.
        rule = RULE_LABELS.get(saved_cap.get("controlling_rule")) if ticker == "QLD" else None
        rows.append({"ticker": ticker, "current_pct": current, "limit_pct": limit,
                     "action": action, "reason": _row_reason(sale, rule)})

    controls = console.get("strategy_controls") or {}
    risk_block = controls.get("block_all_risk_buys")
    return result(
        state="READY", reason=None, rows=rows,
        qld_limit_pct=next((row["limit_pct"] for row in rows if row["ticker"] == "QLD"), round(qld_cap * 100, 4)),
        risk_buys_blocked=risk_block if type(risk_block) is bool else None,
        blocked_buy_tickers=[ticker for ticker in controls.get("blocked_buy_tickers", ()) if _ticker(ticker)],
        control_reasons=[reason for reason in controls.get("reasons", ()) if isinstance(reason, str)],
    )


