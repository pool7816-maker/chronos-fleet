"""Render published broker day selections in the existing FX and history contracts."""
from collections import defaultdict
from datetime import date, datetime, timedelta

import broker_fx_review_store as baseline
from broker_collection_plan import HISTORY_DATE_BASIS, KST
from broker_fx_review import CONTRACT as FX_CONTRACT
from broker_history_reconciliation import MAX_ROWS, reconcile_history, review_dividends


def _span(first, last):
    return (first + timedelta(days=index) for index in range((last - first).days + 1))


def _coalesce(ranges, day, status, row_count):
    if ranges and ranges[-1]["status"] == status and (
            date.fromisoformat(ranges[-1]["to_date"]) + timedelta(days=1) == day):
        ranges[-1]["to_date"] = day.isoformat()
        ranges[-1]["row_count"] += row_count
    else:
        ranges.append({"from_date": day.isoformat(), "to_date": day.isoformat(),
                       "status": status, "row_count": row_count})


def _project(generation, config, current, *, now=None):
    merged = generation["merged"]
    first, last = map(date.fromisoformat, (merged["from_day"], merged["to_day"]))
    yesterday = (datetime.now(KST) if now is None else now.astimezone(KST)).date() - timedelta(days=1)
    groups = defaultdict(dict)
    for value in merged["days"]:
        key = value["resource"], value["day"]
        if value["day"] in groups[key[0]]:
            raise ValueError("ROLLFORWARD_DUPLICATE_DAY")
        groups[key[0]][key[1]] = value

    coverages, rows, states, cancellations = {}, defaultdict(list), [], {}
    for resource, basis in HISTORY_DATE_BASIS.items():
        windows, gaps, issues = [], [], set()
        covered, contiguous = None, True
        source_days = groups[resource]
        latest_attempt = max((day["latest_attempt"] for day in source_days.values()),
                             default=None, key=lambda item: (item["observed_at"], item["status"] != "COMPLETE"))
        for day in _span(first, last):
            token = day.isoformat()
            value = source_days.get(token)
            selected = value["selected"] if value is not None else None
            if selected is None:
                contiguous = False
                _coalesce(gaps, day, "FAILED", 0)
                issues.add("COVERAGE_GAP")
            else:
                if contiguous:
                    covered = day
                batch = selected["rows"]
                _coalesce(windows, day, "COMPLETE", len(batch))
                rows[resource].extend(batch)
                cancellations[(resource, token)] = sum(
                    row.get("cancellation") is True or row.get("state") == "CANCELLATION_REVIEW" for row in batch)
            if value is not None and value["latest_attempt"]["status"] != "COMPLETE":
                issues.add("SOURCE_" + value["latest_attempt"]["status"])
        if not windows:
            issues.add("MISSING_SOURCE")
        status = "COMPLETE" if not issues else "PARTIAL" if windows else "FAILED"
        coverages[resource] = {"date_basis": basis, "status": status, "row_count": len(rows[resource]),
                               "windows": windows, "gaps": gaps, "issues": sorted(issues)}
        states.append({"resource": resource, "date_basis": basis,
                       "covered_through": None if covered is None else covered.isoformat(),
                       "state": latest_attempt["status"] if latest_attempt else "NOT_COLLECTED",
                       "gap_days": max(0, (yesterday - (covered or (first - timedelta(days=1)))).days)})
    states.append({"resource": "toss.closed_orders", "date_basis": "KST_ORDERED_AT",
                   "covered_through": config["baseline_through"], "state": "NOT_COLLECTED", "gap_days": None})
    stale = (not current or any(item["gap_days"] for item in states)
             or any(info["status"] != "COMPLETE" for info in coverages.values()))
    changes = [
        {"resource": item["resource"], "day": item["day"], "previous_rows": item["previous_count"],
         "current_rows": item["current_count"], "cancellations": cancellations.get((item["resource"], item["day"]), 0)}
        for item in merged["changes"]
    ]
    meta = {"status": "STALE" if stale else "CURRENT", "baseline_through": config["baseline_through"],
            "collection_at": generation["published_at"], "sources": states, "changes": changes[-100:],
            "changes_truncated": merged["changes_truncated"] or len(changes) > 100,
            "reason": "PUBLICATION_STALE" if not current else "HISTORY_QUALITY" if stale else None}
    return coverages, rows, meta


def _baseline(loader, config):
    view = loader()
    through = view["to_date"] if config is None else config["baseline_through"]
    return {**view, "rollforward": {"status": "BASELINE", "baseline_through": through,
                                   "collection_at": None, "sources": [], "changes": [],
                                   "changes_truncated": False, "reason": "NOT_PUBLISHED"}}


def load_fx_view(config, generation, current):
    if generation is None:
        return _baseline(baseline.load_latest_fx_review, config)
    coverage, groups, metadata = _project(generation, config, current)
    coverage = {name: coverage[name + ".fx"] for name in ("meritz", "toss")}
    rows = sorted(groups["meritz.fx"] + groups["toss.fx"], key=lambda row: row["day"], reverse=True)
    if len(rows) > MAX_ROWS:
        raise ValueError("ROLLFORWARD_FX_LIMIT")
    statuses = {value["status"] for value in coverage.values()}
    merged = generation["merged"]
    return {"contract": FX_CONTRACT, "from_date": merged["from_day"], "to_date": merged["to_day"],
            "status": statuses.pop() if len(statuses) == 1 else "PARTIAL", "coverage": coverage, "rows": rows,
            "canonical_write": False, "financial_import_allowed": False, "historical_coverage_certified": False,
            "settlement_certified": False, "stock_trade_fx_certified": False, "rollforward": metadata}


def _read_ledger(first, last):
    from platform_api_core import readonly_snapshot, record_state

    keys = ("id", "date", "ticker", "action", "quantity", "price")
    dividend_keys = ("date", "ticker", "action", "quantity", "price", "memo")
    with readonly_snapshot() as scope:
        state = record_state(scope.connection)
        rows = scope.connection.execute(
            "SELECT id,date,ticker,action,quantity,price FROM trades WHERE date BETWEEN ? AND ? "
            "AND ticker<>'CASH' AND action IN ('BUY','SELL') ORDER BY id LIMIT ?",
            (first, last, MAX_ROWS + 1)).fetchall()
        if len(rows) > MAX_ROWS:
            raise ValueError("ROLLFORWARD_LEDGER_LIMIT")
        dividends = scope.connection.execute(
            "SELECT date,ticker,action,quantity,price,memo FROM trades WHERE date BETWEEN ? AND ? "
            "AND leg_type='DIVIDEND' ORDER BY id LIMIT ?", (first, last, MAX_ROWS + 1)).fetchall()
        if len(dividends) > MAX_ROWS:
            raise ValueError("ROLLFORWARD_LEDGER_LIMIT")
    return [dict(zip(keys, row)) for row in rows], state, [dict(zip(dividend_keys, row)) for row in dividends]


def load_history_view(config, generation, current, *, load_ledger=_read_ledger):
    if generation is None:
        return _baseline(baseline.load_latest_history_review, config)
    coverage, groups, metadata = _project(generation, config, current)
    groups["toss.closed_orders"] = generation["toss_closed_orders"]
    order = ("meritz.transactions", "meritz.overseas_orders", "toss.transactions", "toss.closed_orders")
    sources = [(resource, row) for resource in order for row in groups[resource]]
    first, last = generation["merged"]["from_day"], generation["merged"]["to_day"]
    ledger, state, dividends = load_ledger(first, last)
    review = reconcile_history([row for _, row in sources], ledger)
    for row in review["source_rows"]:
        resource, source = sources[row["source_index"]]
        row.update(resource=resource, source_day=source["day_candidates"][0], source_flow=source.get("source_flow"))
    review.update(from_date=first, to_date=last, ledger_state=state, rollforward=metadata,
                  dividend_review=review_dividends(review["source_rows"], dividends),
                  coverage={name: coverage[name + ".transactions"] for name in ("meritz", "toss")})
    return review
