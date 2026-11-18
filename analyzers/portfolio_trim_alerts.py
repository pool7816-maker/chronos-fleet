"""Read per-asset trim reviews from the same policy projection as the strategy page."""

from datetime import date, timezone
import re
from zoneinfo import ZoneInfo

from config import ADAPTIVE_GROWTH_POLICY
from numeric_utils import finite_or_none


def portfolio_trim_observation(console, *, now):
    """Return a verified alert sample, or None when the read cannot clear an episode."""
    if now.utcoffset() is None:
        raise ValueError("An aware observation time is required")
    authority = console.get("authority") or {}
    execution = console.get("execution") or {}
    portfolio = console.get("portfolio") or {}
    if (authority.get("adaptive_production") is not True
            or execution.get("state") != "READY"
            or (portfolio.get("accounting") or {}).get("valid") is not True):
        return None

    source = console.get("source_as_of") or {}
    try:
        policy_date = date.fromisoformat(source["policy"])
        portfolio_date = date.fromisoformat(source["portfolio"])
    except (KeyError, TypeError, ValueError):
        return None
    if policy_date != portfolio_date or policy_date > now.astimezone(ZoneInfo("Asia/Seoul")).date():
        return None
    regime = console.get("regime") or {}
    quality = regime.get("data_quality") or {}
    price = (quality.get("price_freshness") or {}).get("QQQ_PRICE") or {}
    cutloss = regime.get("adaptive_cutloss") or {}
    observed_session = price.get("observation_date")
    if (not observed_session or observed_session != price.get("latest_completed_session_date")
            or price.get("age_sessions") != 0
            or cutloss.get("evidence_status") != "CONFIRMED"
            or cutloss.get("price_asof") != observed_session):
        return None
    if observed_session > policy_date.isoformat():
        return None
    saved_cap = (console.get("policy_snapshot") or {}).get("qld_effective_cap") or {}
    candidates = saved_cap.get("candidates") or {}
    cutloss_caps = ADAPTIVE_GROWTH_POLICY["tactical_overrides"]["cutloss_qld_caps"]
    expected = cutloss_caps.get(cutloss.get("status"))
    if finite_or_none(saved_cap.get("cap")) is None or candidates.get("cutloss") != expected:
        # The latest completed QQQ observation and stored production cap must agree.
        return None

    destination = (console.get("strategy_horizons") or {}).get("destination") or {}
    decision = destination.get("shadow_decision") or {}
    plan = decision.get("hard_cap_plan") or {}
    if decision.get("policy_authority") != "PRODUCTION" or plan.get("state") not in {
        "REVIEW_ONLY", "NO_HARD_CAP_ACTION",
    }:
        return None
    sales = plan.get("sales")
    if not isinstance(sales, list):
        return None

    alerts, breached = [], set()
    for sale in sales:
        ticker = sale.get("ticker")
        current = finite_or_none(sale.get("current_pct"))
        limit = finite_or_none(sale.get("hard_cap_pct"))
        action = sale.get("action")
        if (not isinstance(ticker, str) or not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,14}", ticker)
                or current is None or limit is None or not 0 <= limit <= current <= 100
                or ticker in breached or action not in {"REVIEW_TRIM_TO_SOFT_MAX", "WATCH_NATURAL_DILUTION"}):
            return None
        if current == limit:
            continue  # The shared planner rounds displayed percentages to four places.
        breached.add(ticker)
        if action == "REVIEW_TRIM_TO_SOFT_MAX":
            alerts.append({"ticker": ticker, "current_pct": current, "limit_pct": limit})

    return {"observed_at": now.astimezone(timezone.utc).isoformat(),
            "alerts": alerts, "breached_tickers": sorted(breached)}


def read_portfolio_trim_observation(*, now):
    """Use local read-only application inputs. The caller owns delivery and state."""
    from analyzers.operations_console import build_operations_snapshot

    return portfolio_trim_observation(build_operations_snapshot(include_collection_health=False), now=now)
