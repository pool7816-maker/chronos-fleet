"""Read-only delivery projection of confirmed portfolio trim judgments."""

from analyzers.portfolio_trim import TRIM_REVIEW, portfolio_trim_judgment


def delivery_observation(judgment):
    """Use the same confirmed rows for alert creation and episode recovery."""
    if judgment["state"] != "READY":
        return None
    alerts = []
    for row in judgment["rows"]:
        if row["action"] == TRIM_REVIEW:
            alerts.append({
                "ticker": row["ticker"], "current_pct": row["current_pct"], "limit_pct": row["limit_pct"],
                "evidence": {"reason": row["reason"], "price_as_of": judgment["price_as_of"],
                             "judgment_sha256": judgment["judgment_sha256"]},
            })
    return {"observed_at": judgment["observed_at"], "alerts": alerts,
            "breached_tickers": sorted(row["ticker"] for row in judgment["rows"])}


def portfolio_trim_observation(console, *, now):
    return delivery_observation(portfolio_trim_judgment(console, now=now))


def read_portfolio_trim_observation(*, now):
    """Borrow one read-only DB view; the caller owns delivery and episode state."""
    from analyzers.operations_console import build_operations_snapshot
    from platform_api_core import readonly_snapshot

    with readonly_snapshot() as scope:
        scope.connection.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
        console = build_operations_snapshot(include_collection_health=False, now=now)
    return delivery_observation(console["portfolio_trim"])
