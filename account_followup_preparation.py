"""Explicit, bounded RO preparation from existing rows, never event inference.

Only periods with no observed subsequent records can yield an unconfirmed
no-event draft. Price semantics and account completeness still require review.
No connections, files, network, writes, activation or provider calls here.
"""
from copy import deepcopy
from datetime import timedelta
from zoneinfo import ZoneInfo

from analyzers.execution_lineage import latest_completed_xnys_session, _is_xnys_session
from annex_price_provenance import classify_price
from declared_account_report import CONFIRMATIONS, template, verify_opening
from research_observations import ResearchError, day, digest, encode, instant

CONTRACT = "chronos.account_followup_preparation.v1"
MAX_ROWS, MAX_BYTES, MAX_DAYS = 10_000, 4_000_000, 366
COLUMNS = {
    "portfolio_etf": ("id", "date", "ticker", "price", "price_asof"),
    "trades": ("id", "date", "ticker", "action", "quantity", "price", "amount_krw", "trade_group_id", "leg_type"),
    "platform_command_receipt": ("request_id", "command", "recorded_at", "response_sha256"),
    "platform_record_receipt": ("request_id", "operation", "recorded_at", "response_sha256"),
}


def _read(con, table, where="", args=()):
    """Constants-only projection; never accept an arbitrary identifier or SQL."""
    columns = COLUMNS[table]
    schema = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
    if not set(columns) <= schema:
        return {"state": "UNAVAILABLE_SCHEMA", "columns": list(columns), "rows": []}
    cur = con.execute(f"SELECT {','.join(columns)} FROM {table} {where} ORDER BY rowid LIMIT ?", (*args, MAX_ROWS + 1))
    rows = [list(row) for row in cur]
    if len(rows) > MAX_ROWS or len(encode(rows)) > MAX_BYTES:
        raise ResearchError("FOLLOWUP_PREPARATION_SOURCE_LIMIT")
    return {"state": "AVAILABLE", "columns": list(columns), "rows": rows}


def _window(document, through_date, reviewed_at):
    initial = verify_opening(document, reviewed_at)
    completed = day(latest_completed_xnys_session(reviewed_at)["latest_completed_session_date"])
    start = day(initial["date"])
    if completed <= start:
        if through_date is not None:
            raise ResearchError("FOLLOWUP_PREPARATION_NO_COMPLETED_PERIOD")
        return initial, completed, []
    if through_date is None:
        raise ResearchError("FOLLOWUP_PREPARATION_EXPLICIT_END_REQUIRED")
    end = day(through_date)
    if end <= start or end > completed or not _is_xnys_session(end) or (end - start).days > MAX_DAYS:
        raise ResearchError("FOLLOWUP_PREPARATION_PERIOD_LIMIT")
    sessions, on = [], start + timedelta(days=1)
    while on <= end:
        if _is_xnys_session(on):
            sessions.append(on.isoformat())
        on += timedelta(days=1)
    return initial, completed, sessions


def capture(con, document, through_date, reviewed_at):
    """Caller-owned SELECT-only snapshot. Passive imports/reruns do not call it."""
    if not con.in_transaction:
        raise ResearchError("FOLLOWUP_PREPARATION_OWNER_SNAPSHOT_REQUIRED")
    from decision_snapshot import capture_read_segment
    with capture_read_segment(con):
        initial, _, sessions = _window(document, through_date, reviewed_at)
        if not sessions:
            # No table reads, fabricated future day, zero return or empty-day fact.
            return prepare(document, through_date, reviewed_at, {})
        tickers = sorted(t for t, q in initial["positions"].items() if q > 0)
        tables = {}
        if tickers:
            slots = ','.join('?' for _ in tickers)
            tables["portfolio_etf"] = _read(con, "portfolio_etf",
                f"WHERE ticker IN ({slots}) AND (price_asof>? OR date>? OR price_asof IS NULL "
                "OR length(price_asof)<>10 OR date IS NULL OR length(date)<>10)",
                (*tickers, initial["date"], initial["date"]))
        else:
            tables["portfolio_etf"] = {"state": "AVAILABLE", "columns": list(COLUMNS["portfolio_etf"]), "rows": []}
        # Keep the bounded full ledger projection: malformed dates and backdated
        # rows stay observable rather than disappearing behind a range filter.
        for table in ("trades", "platform_command_receipt", "platform_record_receipt"):
            tables[table] = _read(con, table)
        if len(encode(tables)) > MAX_BYTES:
            raise ResearchError("FOLLOWUP_PREPARATION_SOURCE_LIMIT")
        return prepare(document, through_date, reviewed_at, tables)


def prepare(document, through_date, reviewed_at, tables):
    """Pure preparation; even a complete draft carries only false confirmations."""
    initial, completed, sessions = _window(document, through_date, reviewed_at)
    if not isinstance(tables, dict) or len(encode(tables)) > MAX_BYTES:
        raise ResearchError("FOLLOWUP_PREPARATION_SOURCE_LIMIT")
    base = {"contract": CONTRACT, "state": "WAIT_NEXT_COMPLETED_SESSION", "read_at": reviewed_at,
            "startpoint_document_sha256": digest(document), "startpoint_review_sha256": document["review"]["sha256"],
            "from_date": initial["date"], "through_date": through_date,
            "latest_completed_session": completed.isoformat(), "required_sessions": sessions,
            "source_sha256": digest(tables), "sources": deepcopy(tables), "price_candidates": [],
            "observed_period_trades": [], "subsequent_records": [], "issues": [], "draft": None,
            "prices_semantics_verified": False, "account_events_complete": False,
            "source_authenticity_certified": False, "performance_tracking_started": False,
            "db_writes": False, "external_network_used": False, "execution_authority": False}
    if not sessions:
        if tables:
            raise ResearchError("FOLLOWUP_PREPARATION_UNEXPECTED_SOURCES")
        return {"payload": base, "sha256": digest(base)}
    if set(tables) != set(COLUMNS):
        raise ResearchError("FOLLOWUP_PREPARATION_SOURCE_SHAPE")
    for table, columns in COLUMNS.items():
        source = tables[table]
        if (not isinstance(source, dict) or set(source) != {"state", "columns", "rows"}
                or source["columns"] != list(columns) or source["state"] not in ("AVAILABLE", "UNAVAILABLE_SCHEMA")
                or not isinstance(source["rows"], list) or len(source["rows"]) > MAX_ROWS
                or any(not isinstance(row, list) or len(row) != len(columns) for row in source["rows"])
                or (source["state"] == "UNAVAILABLE_SCHEMA" and source["rows"])):
            raise ResearchError("FOLLOWUP_PREPARATION_SOURCE_SHAPE")
        if source["state"] != "AVAILABLE":
            base["issues"].append({"code": "UNAVAILABLE_SCHEMA", "table": table})
    start, end = day(initial["date"]), day(through_date)
    at, cutoff = instant(reviewed_at), instant(document["review"]["payload"]["reviewed_at"])
    # Any observed row in the period requires explicit event normalization.
    # A cash memo, estimated fee or payment date cannot stand in for that work.
    for row in tables["trades"]["rows"]:
        try:
            on = day(row[1])
        except (TypeError, ValueError):
            base["issues"].append({"code": "INVALID_LEDGER_DATE", "row_id": row[0]})
            continue
        if start < on <= end:
            base["observed_period_trades"].append(dict(zip(COLUMNS["trades"], row)))
    if base["observed_period_trades"]:
        base["issues"].append({"code": "PERIOD_RECORDS_NEED_EVENT_REVIEW"})
    from platform_startpoint_commands import COMMAND as STARTPOINT_COMMAND
    for table in ("platform_command_receipt", "platform_record_receipt"):
        for row in tables[table]["rows"]:
            try:
                recorded = instant(row[2])
            except (TypeError, ValueError):
                base["issues"].append({"code": "INVALID_RECEIPT_TIME", "table": table, "request_id": row[0]})
                continue
            if recorded > at:
                base["issues"].append({"code": "FUTURE_RECEIPT", "table": table, "request_id": row[0]})
            if recorded >= cutoff and row[1] not in (STARTPOINT_COMMAND, "DECISION"):
                base["subsequent_records"].append({"table": table, **dict(zip(COLUMNS[table], row))})
    if base["subsequent_records"]:
        base["issues"].append({"code": "SUBSEQUENT_RECORDS_NEED_REVIEW"})
    required_tickers = sorted(t for t, q in initial["positions"].items() if q > 0)
    candidates = {}
    for row in tables["portfolio_etf"]["rows"]:
        if row[2] not in required_tickers:
            raise ResearchError("FOLLOWUP_PREPARATION_UNEXPECTED_TICKER")
        state, observed = classify_price(row, completed)
        if state == "KNOWN_DATE_ORIGINAL_LINEAGE_UNVERIFIED" and day(row[1]) > at.astimezone(ZoneInfo("Asia/Seoul")).date():
            state, observed = "FUTURE_MATERIALIZATION_DATE", None
        if observed is not None and start < observed <= end:
            candidates.setdefault((observed.isoformat(), row[2]), []).append(row)
        elif observed is None:
            try:
                in_scope = start <= day(row[1]) <= at.astimezone(ZoneInfo("Asia/Seoul")).date()
            except (TypeError, ValueError):
                in_scope = True
            if in_scope:
                base["issues"].append({"code": "INVALID_OR_UNKNOWN_PRICE_DATE", "row_id": row[0], "classification": state})
    frames = []
    for on in sessions:
        prices, refs = {}, []
        for ticker in required_tickers:
            rows = candidates.get((on, ticker), [])
            values = sorted(set(float(row[3]) for row in rows))
            state = "MISSING" if not values else "CONFLICT" if len(values) > 1 else "SINGLE_NUMERIC_CANDIDATE"
            base["price_candidates"].append({"date": on, "ticker": ticker, "state": state,
                "values": values, "row_ids": [r[0] for r in rows], "row_sha256": [digest(r) for r in rows],
                "price_semantics": "UNKNOWN_STORED_PRICE_NOT_SOURCE_VERIFIED"})
            if state != "SINGLE_NUMERIC_CANDIDATE":
                base["issues"].append({"code": "PRICE_" + state, "date": on, "ticker": ticker})
            else:
                prices[ticker] = values[0]
                refs.extend(rows)
        frames.append({"date": on, "prices": prices, "price_source_sha256": digest(refs), "events": []})
    base["state"] = "NEEDS_SOURCE_OR_EVENT_REVIEW"
    if not base["issues"]:
        draft = template(document, reviewed_at)
        draft.update(through_date=through_date, sessions=frames)
        base.update(state="UNCONFIRMED_NO_RECORDED_EVENT_DRAFT", draft=draft)
    return {"payload": base, "sha256": digest(base)}


def confirm_draft(document, prepared, confirmations, reviewed_at):
    """An explicit caller confirmation only; never persisted or auto-selected."""
    body = prepared["payload"]
    if (prepared["sha256"] != digest(body) or body["contract"] != CONTRACT
            or body["state"] != "UNCONFIRMED_NO_RECORDED_EVENT_DRAFT"
            or digest(document) != body["startpoint_document_sha256"]
            or instant(body["read_at"]) > instant(reviewed_at)
            or set(confirmations) != set(CONFIRMATIONS)
            or any(value is not True for value in confirmations.values())):
        raise ResearchError("FOLLOWUP_PREPARATION_EXPLICIT_CONFIRMATION_REQUIRED")
    # Rebuild from the same captured rows. Hash edits cannot turn a missing
    # price/event, a conflict or a changed opening into a calculable draft.
    rebuilt = prepare(document, body["through_date"], body["read_at"], body["sources"])
    if rebuilt != prepared:
        raise ResearchError("FOLLOWUP_PREPARATION_CHANGED")
    draft = deepcopy(body["draft"])
    draft["confirmations"] = dict(confirmations)
    return draft
