"""거래 계산 입력의 기준일·신선도·계획 식별자를 한 곳에서 관리한다."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta
from typing import Any, Mapping

from advisor.contracts import canonical_json, normalize_json_value
from config import ORDER_PLANNER


MAX_PORTFOLIO_AGE_SESSIONS = int(
    ORDER_PLANNER.get("max_portfolio_age_trading_sessions", 1))
MAX_PRICE_AGE_SESSIONS = int(
    ORDER_PLANNER.get("max_price_age_trading_sessions", 1))


def _day(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except (TypeError, ValueError):
        return None


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    next_month = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    current = next_month - timedelta(days=1)
    return current - timedelta(days=(current.weekday() - weekday) % 7)


def _easter(year: int) -> date:
    # Gregorian computus (Anonymous Gregorian algorithm).
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def _observed(day: date) -> date:
    if day.weekday() == 5:
        return day - timedelta(days=1)
    if day.weekday() == 6:
        return day + timedelta(days=1)
    return day


def nyse_holidays(year: int) -> set[date]:
    days = {
        _observed(date(year, 1, 1)),
        _nth_weekday(year, 1, 0, 3),       # MLK
        _nth_weekday(year, 2, 0, 3),       # Presidents
        _easter(year) - timedelta(days=2), # Good Friday
        _last_weekday(year, 5, 0),         # Memorial
        _observed(date(year, 7, 4)),
        _nth_weekday(year, 9, 0, 1),       # Labor
        _nth_weekday(year, 11, 3, 4),      # Thanksgiving
        _observed(date(year, 12, 25)),
    }
    if year >= 2022:
        days.add(_observed(date(year, 6, 19)))
    return days


def trading_sessions_after(observed: object, reference: object) -> int | None:
    """관측일 다음 날부터 기준일까지 열린 XNYS 정규 세션 수."""
    start, end = _day(observed), _day(reference)
    if start is None or end is None or end < start:
        return None
    holidays: set[date] = set()
    for year in range(start.year, end.year + 1):
        holidays.update(nyse_holidays(year))
    current = start + timedelta(days=1)
    count = 0
    while current <= end:
        if current.weekday() < 5 and current not in holidays:
            count += 1
        current += timedelta(days=1)
    return count


def assess_execution_freshness(
    context: Mapping[str, Any], *, tickers: list[str] | None = None,
) -> dict:
    matrix = dict(context.get("as_of_matrix") or {})
    reference = matrix.get("decision_generated_at") or context.get("built_at")
    reference_day = str(reference or "")[:10]
    portfolio_asof = matrix.get("portfolio_snapshot_date") or context.get("portfolio_asof")
    price_dates = dict(matrix.get("price_observation_dates") or context.get("price_asof") or {})
    selected_source = list(price_dates) if tickers is None else tickers
    selected = [str(item).upper() for item in selected_source if item]
    portfolio_age = trading_sessions_after(portfolio_asof, reference_day)
    price_ages = {ticker: trading_sessions_after(price_dates.get(ticker), reference_day)
                  for ticker in selected}
    stale: list[dict] = []
    if portfolio_age is None:
        stale.append({"input": "portfolio", "reason": "기준일 없음"})
    elif portfolio_age > MAX_PORTFOLIO_AGE_SESSIONS:
        stale.append({"input": "portfolio", "age_sessions": portfolio_age})
    for ticker, age in price_ages.items():
        if age is None:
            stale.append({"input": f"price:{ticker}", "reason": "기준일 없음"})
        elif age > MAX_PRICE_AGE_SESSIONS:
            stale.append({"input": f"price:{ticker}", "age_sessions": age})
    return {
        "state": "STALE_EXECUTION_INPUTS" if stale else "FRESH",
        "reference_date": reference_day or None,
        "portfolio_age_sessions": portfolio_age,
        "price_age_sessions": price_ages,
        "stale_inputs": stale,
        "calendar": "XNYS_REGULAR_SESSIONS",
        "directional_explanation_allowed": True,
        "deterministic_numbers_allowed": not stale,
    }


def finalize_execution_plan(plan: Mapping[str, Any] | None, context: Mapping[str, Any]) -> dict:
    body = normalize_json_value(dict(plan or {}))
    body.pop("plan_id", None)
    body.pop("plan_hash", None)
    body["as_of_matrix"] = normalize_json_value(context.get("as_of_matrix") or {})
    digest = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
    body["plan_hash"] = digest
    body["plan_id"] = f"plan_{digest[:16]}"
    return body


def validate_execution_plan_identity(plan: Mapping[str, Any] | None) -> dict:
    """계산기가 봉인한 plan ID/hash가 현재 본문과 정확히 일치하는지 확인한다."""
    body = normalize_json_value(dict(plan or {}))
    expected_hash = str(body.pop("plan_hash", "") or "")
    expected_id = str(body.pop("plan_id", "") or "")
    actual_hash = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
    actual_id = f"plan_{actual_hash[:16]}"
    errors = []
    if not expected_hash:
        errors.append("plan_hash missing")
    elif expected_hash != actual_hash:
        errors.append("plan_hash mismatch")
    if not expected_id:
        errors.append("plan_id missing")
    elif expected_id != actual_id:
        errors.append("plan_id mismatch")
    return {
        "valid": not errors,
        "plan_id": expected_id or None,
        "plan_hash": expected_hash or None,
        "actual_plan_id": actual_id,
        "actual_plan_hash": actual_hash,
        "errors": errors,
    }


def format_as_of_line(matrix: Mapping[str, Any] | None) -> str:
    value = dict(matrix or {})
    generated = str(value.get("decision_generated_at") or "—")[:10]
    market = value.get("market_observation_date") or "—"
    portfolio = value.get("portfolio_snapshot_date") or "—"
    cash = value.get("cash_reconciliation_date") or "—"
    policy = value.get("policy_as_of_date") or "—"
    return (f"판정 생성 {generated} · 시장가격 {market} · 포트폴리오 {portfolio} · "
            f"현금 대사 {cash} · 정책 {policy}")
