"""거래 계산 입력의 기준일·신선도·계획 식별자를 한 곳에서 관리한다."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timedelta
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from advisor.contracts import canonical_json, normalize_json_value
from config import ORDER_PLANNER


MAX_PORTFOLIO_AGE_SESSIONS = int(
    ORDER_PLANNER.get("max_portfolio_age_trading_sessions", 1))
MAX_PRICE_AGE_SESSIONS = int(
    ORDER_PLANNER.get("max_price_age_trading_sessions", 1))
XNYS_TIMEZONE = ZoneInfo("America/New_York")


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


def _is_xnys_session(day: date) -> bool:
    return day.weekday() < 5 and day not in nyse_holidays(day.year)


def _previous_xnys_session(day: date, *, include_day: bool = True) -> date:
    current = day if include_day else day - timedelta(days=1)
    while not _is_xnys_session(current):
        current -= timedelta(days=1)
    return current


def _xnys_close_time(day: date) -> time:
    """대표적인 XNYS 조기 폐장일을 포함한 현지 폐장 시각.

    수량 신선도 판정은 장이 끝난 세션만 세어야 한다. 미국 독립기념일 전날,
    추수감사절 다음 날, 크리스마스이브가 실제 거래일이면 통상 13시에 닫힌다.
    """
    thanksgiving = _nth_weekday(day.year, 11, 3, 4)
    if day == thanksgiving + timedelta(days=1):
        return time(13, 0)
    if day.month == 7 and day.day == 3:
        return time(13, 0)
    if day.month == 12 and day.day == 24:
        return time(13, 0)
    return time(16, 0)


def latest_completed_xnys_session(reference: object) -> dict:
    """판단 시각 현재 완료된 마지막 XNYS 세션을 반환한다.

    timezone이 있는 시각은 뉴욕 현지시각과 폐장 시각을 비교한다. 날짜 전용 또는
    timezone 없는 과거 입력은 기존 호환성을 위해 해당 날짜 세션이 완료된 것으로
    취급한다.
    """
    raw = str(reference or "").strip()
    reference_day = _day(reference)
    parsed: datetime | None = reference if isinstance(reference, datetime) else None
    if parsed is None and "T" in raw:
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            parsed = None
    if parsed is None or parsed.tzinfo is None:
        completed = (
            _previous_xnys_session(reference_day)
            if reference_day is not None else None
        )
        return {
            "decision_market_time": None,
            "latest_completed_session_date": completed.isoformat() if completed else None,
            "market_close_time": None,
            "timezone_aware": False,
        }

    market_dt = parsed.astimezone(XNYS_TIMEZONE)
    market_day = market_dt.date()
    market_day_is_session = _is_xnys_session(market_day)
    close_at = _xnys_close_time(market_day) if market_day_is_session else None
    if (market_day_is_session and close_at is not None
            and market_dt.time().replace(tzinfo=None) >= close_at):
        completed = market_day
    else:
        completed = _previous_xnys_session(market_day, include_day=False)
    return {
        "decision_market_time": market_dt.isoformat(),
        "latest_completed_session_date": completed.isoformat(),
        "market_close_time": (
            close_at.isoformat(timespec="minutes") if close_at else None),
        "decision_market_day_is_session": market_day_is_session,
        "timezone_aware": True,
    }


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


def _age_sessions(observed: object, completed_session: object) -> int | None:
    """완료 세션보다 늦은 KST 스냅샷 날짜는 0세션 경과로 취급한다."""
    observed_day, reference_day = _day(observed), _day(completed_session)
    if observed_day is None or reference_day is None:
        return None
    if observed_day >= reference_day:
        return 0
    return trading_sessions_after(observed_day, reference_day)


def assess_execution_freshness(
    context: Mapping[str, Any], *, tickers: list[str] | None = None,
) -> dict:
    matrix = dict(context.get("as_of_matrix") or {})
    reference = matrix.get("decision_generated_at") or context.get("built_at")
    completed = latest_completed_xnys_session(reference)
    reference_day = completed.get("latest_completed_session_date")
    decision_day = _day(reference)
    portfolio_asof = matrix.get("portfolio_snapshot_date") or context.get("portfolio_asof")
    price_dates = dict(matrix.get("price_observation_dates") or context.get("price_asof") or {})
    selected_source = list(price_dates) if tickers is None else tickers
    selected = [str(item).upper() for item in selected_source if item]
    portfolio_age = _age_sessions(portfolio_asof, reference_day)
    price_ages = {ticker: _age_sessions(price_dates.get(ticker), reference_day)
                  for ticker in selected}
    stale: list[dict] = []
    portfolio_day = _day(portfolio_asof)
    if (portfolio_day is not None and decision_day is not None
            and portfolio_day > decision_day):
        stale.append({"input": "portfolio", "reason": "미래 기준일",
                      "observation_date": portfolio_asof,
                      "decision_calendar_date": decision_day.isoformat(),
                      "latest_completed_session_date": reference_day})
    elif portfolio_age is None:
        stale.append({"input": "portfolio", "reason": "기준일 없음",
                      "observation_date": portfolio_asof,
                      "latest_completed_session_date": reference_day})
    elif portfolio_age > MAX_PORTFOLIO_AGE_SESSIONS:
        stale.append({"input": "portfolio", "age_sessions": portfolio_age,
                      "max_age_sessions": MAX_PORTFOLIO_AGE_SESSIONS,
                      "observation_date": portfolio_asof,
                      "latest_completed_session_date": reference_day})
    for ticker, age in price_ages.items():
        observed_day = _day(price_dates.get(ticker))
        completed_day = _day(reference_day)
        if (observed_day is not None and completed_day is not None
                and observed_day > completed_day):
            stale.append({
                "input": f"price:{ticker}",
                "reason": "미완료·미래 시장 세션 관측일",
                "observation_date": price_dates.get(ticker),
                "latest_completed_session_date": reference_day,
            })
        elif age is None:
            stale.append({"input": f"price:{ticker}", "reason": "기준일 없음",
                          "observation_date": price_dates.get(ticker),
                          "latest_completed_session_date": reference_day})
        elif age > MAX_PRICE_AGE_SESSIONS:
            stale.append({"input": f"price:{ticker}", "age_sessions": age,
                          "max_age_sessions": MAX_PRICE_AGE_SESSIONS,
                          "observation_date": price_dates.get(ticker),
                          "latest_completed_session_date": reference_day})
    return {
        "state": "STALE_EXECUTION_INPUTS" if stale else "FRESH",
        "decision_generated_at": reference or None,
        "decision_market_time": completed.get("decision_market_time"),
        "decision_calendar_date": str(reference or "")[:10] or None,
        "reference_date": reference_day or None,
        "latest_completed_session_date": reference_day or None,
        "market_close_time": completed.get("market_close_time"),
        "portfolio_observation_date": portfolio_asof or None,
        "portfolio_age_sessions": portfolio_age,
        "max_portfolio_age_sessions": MAX_PORTFOLIO_AGE_SESSIONS,
        "price_observations": {
            ticker: {
                "observation_date": price_dates.get(ticker),
                "age_sessions": price_ages.get(ticker),
            }
            for ticker in selected
        },
        "price_age_sessions": price_ages,
        "max_price_age_sessions": MAX_PRICE_AGE_SESSIONS,
        "stale_inputs": stale,
        "calendar": "XNYS_COMPLETED_SESSIONS",
        "directional_explanation_allowed": True,
        "deterministic_numbers_allowed": not stale,
    }


def finalize_execution_plan(plan: Mapping[str, Any] | None, context: Mapping[str, Any]) -> dict:
    body = normalize_json_value(dict(plan or {}))
    if (body.get("plan_id") or body.get("plan_hash")) and body.get("annex_shadow") != context.get("annex_shadow"):
        raise ValueError("execution plan shadow reference mismatch")
    body.pop("plan_id", None)
    body.pop("plan_hash", None)
    body["as_of_matrix"] = normalize_json_value(context.get("as_of_matrix") or {})
    if context.get("annex_shadow") is not None:
        from annex_binding import validate_reference
        body["annex_shadow"] = normalize_json_value(validate_reference(context["annex_shadow"]))
    elif "annex_shadow" in body:
        raise ValueError("execution plan shadow reference has no context")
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
    if "annex_shadow" in body:
        try:
            from annex_binding import validate_reference
            validate_reference(body["annex_shadow"])
        except (ValueError, TypeError, KeyError):
            errors.append("invalid annex shadow reference")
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
            f"현금 원장 {cash} · 정책 {policy}")
