"""Transactional preparation and receipt binding for a verified Toss dividend day."""

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
import re
import uuid

import broker_dividend_import_schema as schema
from platform_api_core import digest


COMMAND = schema.COMMAND
FX_POLICY = "BROKER_REPORTED_DIVIDEND_FX"
_NEARBY_DAYS = 2
_MEMO = "[증권사 연동] 토스 결제 배당"
_TICKER = re.compile(r"[A-Z][A-Z0-9.-]{0,11}")
_SHA = re.compile(r"[0-9a-f]{64}")


def _required_schema(con, *, optional=False):
    tables = con.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' "
        "AND name IN ('broker_dividend_day','broker_dividend_event')"
    ).fetchone()[0]
    if optional and tables == 0:
        return False
    if tables != 2 or schema.validate(con):
        raise ValueError("BROKER_DIVIDEND_SCHEMA_REQUIRED")
    return True


def _day(value):
    try:
        if isinstance(value, str) and len(value) == 10:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() == value and date.min + timedelta(days=2) <= parsed <= date.max - timedelta(days=2):
                return parsed
    except ValueError:
        pass
    raise ValueError("BROKER_DIVIDEND_DAY_INVALID") from None


def _uuid(value):
    try:
        if isinstance(value, str) and str(uuid.UUID(value)) == value:
            return value
    except ValueError:
        pass
    raise ValueError("BROKER_DIVIDEND_ID_INVALID") from None


def _sha(value):
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise ValueError("BROKER_DIVIDEND_PIN_INVALID")
    return value


def _ticker(value):
    if not isinstance(value, str) or not _TICKER.fullmatch(value) or value == "CASH":
        raise ValueError("BROKER_DIVIDEND_TICKER_INVALID")
    return value


def _number(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 32 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
        raise ValueError("BROKER_DIVIDEND_AMOUNT_INVALID")
    amount = Decimal(value)
    if not Decimal(0) < amount <= Decimal("1000000000") or Decimal(str(float(amount))) != amount:
        raise ValueError("BROKER_DIVIDEND_AMOUNT_INVALID")
    exact = format(amount, "f")
    return exact.rstrip("0").rstrip(".") if "." in exact else exact


def _window(day):
    offset = timedelta(days=_NEARBY_DAYS)
    return (day - offset).isoformat(), (day + offset).isoformat()


def _guard_legacy_overlap(con, day, tickers):
    for ticker, action, memo in con.execute(
        "SELECT ticker,action,memo FROM trades WHERE leg_type='DIVIDEND' AND date BETWEEN ? AND ?",
        _window(day),
    ):
        parts = memo.split(maxsplit=2) if isinstance(memo, str) else []
        if (ticker != "CASH" or action != "BUY" or len(parts) < 2 or parts[0] != "[배당]"
                or not _TICKER.fullmatch(parts[1]) or parts[1] == "CASH"):
            raise ValueError("BROKER_DIVIDEND_LEGACY_OVERLAP")
        if parts[1] in tickers:
            raise ValueError("BROKER_DIVIDEND_LEGACY_OVERLAP")


def guard_manual_dividend(con, *, day, ticker):
    """Reject a possible duplicate manual dividend after the optional import."""
    if not _required_schema(con, optional=True):
        return
    if con.execute(
        "SELECT 1 FROM broker_dividend_event WHERE source_ticker=? AND settlement_day BETWEEN ? AND ? LIMIT 1",
        (_ticker(ticker), *_window(_day(day))),
    ).fetchone():
        raise ValueError("BROKER_DIVIDEND_ALREADY_LINKED")


def _source_rows(source):
    rows = source.get("rows")
    if not isinstance(rows, list) or not 1 <= len(rows) <= schema.MAX_ROWS:
        raise ValueError("BROKER_DIVIDEND_ROW_COUNT")
    normalized = []
    for row in rows:
        if type(row) is not dict or set(row) != {"ticker", "net_cash_usd", "reported_fx_rate"}:
            raise ValueError("BROKER_DIVIDEND_ROW_INVALID")
        normalized.append({"ticker": _ticker(row["ticker"]), "net_cash_usd": _number(row["net_cash_usd"]),
                           "reported_fx_rate": _number(row["reported_fx_rate"])})
    return sorted(normalized, key=lambda item: (item["ticker"], item["net_cash_usd"], item["reported_fx_rate"]))


def _prior(con, plan):
    existing = con.execute(
        "SELECT content_sha256,events_sha256,principal,request_id,row_count FROM broker_dividend_day "
        "WHERE account_uuid=? AND settlement_day=?", (plan["account_uuid"], plan["day"]),
    ).fetchone()
    if existing is None:
        return None
    content, events, principal, request_id, count = existing
    if (content, events) != (plan["content_sha256"], plan["events_sha256"]):
        raise ValueError("BROKER_DIVIDEND_CHANGED_DAY")
    rows = con.execute(
        "SELECT source_ticker,net_usd_text,rate_text,t.id,t.date,t.ticker,t.action,t.leg_type,"
        "t.quantity,t.price,t.amount_krw,t.memo FROM broker_dividend_event e LEFT JOIN trades t ON t.id=e.trade_id "
        "WHERE e.account_uuid=? AND e.settlement_day=? ORDER BY e.occurrence",
        (plan["account_uuid"], plan["day"]),
    ).fetchall()
    if count != len(rows) or count != len(plan["rows"]):
        raise ValueError("BROKER_DIVIDEND_LINK_INTEGRITY")
    if not con.execute(
        "SELECT 1 FROM platform_command_receipt WHERE principal=? AND request_id=? AND command=?",
        (principal, request_id, COMMAND),
    ).fetchone():
        raise ValueError("BROKER_DIVIDEND_LINK_INTEGRITY")
    for record, event in zip(rows, plan["rows"]):
        ticker, net, rate, trade_id, day, asset, side, leg, qty, price, amount_krw, memo = record
        if ((ticker, net, rate) != (event["ticker"], event["net_cash_usd"], event["reported_fx_rate"])
                or trade_id is None or (day, asset, side, leg) != (plan["day"], "CASH", "BUY", "DIVIDEND")
                or (qty, price, amount_krw) != (float(net), 1.0, float(net) * float(rate))
                or memo != f"[배당] {ticker} {_MEMO}"):
            raise ValueError("BROKER_DIVIDEND_LINK_INTEGRITY")
    return {"principal": principal, "request_id": request_id}


def recorded_day(con, account_uuid, day):
    """Validate durable links even after a day leaves recent collection windows."""
    _required_schema(con)
    key = _uuid(account_uuid), _day(day).isoformat()
    row = con.execute("SELECT content_sha256,events_sha256,principal,request_id FROM broker_dividend_day "
                      "WHERE account_uuid=? AND settlement_day=?", key).fetchone()
    if row is None:
        return None
    rows = [{"ticker": ticker, "net_cash_usd": net, "reported_fx_rate": rate} for ticker, net, rate in con.execute(
        "SELECT source_ticker,net_usd_text,rate_text FROM broker_dividend_event WHERE account_uuid=? "
        "AND settlement_day=? ORDER BY occurrence", key)]
    plan = {"account_uuid": key[0], "day": key[1], "content_sha256": row[0], "events_sha256": row[1], "rows": rows}
    if digest(rows) != row[1]:
        raise ValueError("BROKER_DIVIDEND_LINK_INTEGRITY")
    result = _prior(con, plan)
    from platform_commands import find
    receipt = find(con, row[2], row[3])
    if receipt is None or receipt[0] != COMMAND or receipt[2]["facts"]["day"] != day:
        raise ValueError("BROKER_DIVIDEND_LINK_INTEGRITY")
    return result


def prepare(con, source, *, account_uuid, first_day, fx_policy):
    """Bind the verified whole day to an explicitly enrolled account and policy."""
    _required_schema(con)
    if fx_policy != FX_POLICY:
        raise ValueError("BROKER_DIVIDEND_FX_POLICY_REQUIRED")
    if type(source) is not dict or source.get("status") != "READY_FOR_REVIEW":
        raise ValueError("BROKER_DIVIDEND_SOURCE_UNAVAILABLE")
    day = _day(source.get("day"))
    from database import kst_today

    if day >= kst_today():
        raise ValueError("BROKER_DIVIDEND_DAY_INVALID")
    first = _day(first_day)
    if day < first:
        raise ValueError("BROKER_DIVIDEND_OUTSIDE_ENROLLMENT")
    rows = _source_rows(source)
    plan = {
        "day": day.isoformat(), "account_uuid": _uuid(account_uuid),
        "account_scope_sha256": _sha(source.get("account_scope_sha256")),
        "evidence_sha256": _sha(source.get("evidence_sha256")),
        "content_sha256": _sha(source.get("content_sha256")),
        "events_sha256": digest(rows), "first_day": first.isoformat(), "fx_policy": fx_policy, "rows": rows,
    }
    previous = _prior(con, plan)
    if previous is None:
        _guard_legacy_overlap(con, day, {row["ticker"] for row in rows})
    return {**plan, "plan_sha256": digest(plan), "previous": previous}


def _require_plan(con, plan):
    if not con.in_transaction:
        raise RuntimeError("BROKER_DIVIDEND_WRITER_TRANSACTION_REQUIRED")
    _required_schema(con)
    pinned = {key: value for key, value in plan.items() if key not in {"plan_sha256", "previous"}}
    if (digest(pinned) != plan["plan_sha256"] or digest(plan["rows"]) != plan["events_sha256"]
            or plan["fx_policy"] != FX_POLICY or _day(plan["day"]) < _day(plan["first_day"])):
        raise ValueError("BROKER_DIVIDEND_PLAN_CHANGED")


def apply(con, plan, *, principal, request_id):
    """Save facts through the canonical dividend helper. Caller owns rollback."""
    _require_plan(con, plan)
    _uuid(request_id)
    previous = _prior(con, plan)
    if previous is not None:
        if previous["principal"] != principal:
            raise ValueError("BROKER_DIVIDEND_OWNER_MISMATCH")
        return {"day": plan["day"], "row_count": len(plan["rows"]), "rows": [],
                "replayed": True, "original_receipt": previous}
    if plan["previous"] is not None:
        raise ValueError("BROKER_DIVIDEND_PLAN_CHANGED")
    _guard_legacy_overlap(con, _day(plan["day"]), {row["ticker"] for row in plan["rows"]})
    from database import save_dividend_in_transaction

    facts = [save_dividend_in_transaction(con, plan["day"], row["ticker"], row["net_cash_usd"],
                                          row["reported_fx_rate"], _MEMO) for row in plan["rows"]]
    return {"day": plan["day"], "row_count": len(facts), "rows": facts,
            "replayed": False, "original_receipt": None}


def bind_receipt(con, plan, facts, *, principal, request_id):
    """Bind saved rows to the standard command receipt within its transaction."""
    _require_plan(con, plan)
    if (facts["replayed"] or facts["day"] != plan["day"]
            or facts["row_count"] != len(plan["rows"]) or len(facts["rows"]) != len(plan["rows"])):
        raise ValueError("BROKER_DIVIDEND_LINK_INTEGRITY")
    actual = Counter((row["source_ticker"], row["net_cash_usd"], row["fx_rate"]) for row in facts["rows"])
    expected = Counter((row["ticker"], float(row["net_cash_usd"]), float(row["reported_fx_rate"]))
                       for row in plan["rows"])
    if actual != expected:
        raise ValueError("BROKER_DIVIDEND_LINK_INTEGRITY")
    key = plan["account_uuid"], plan["day"]
    con.execute(
        "INSERT INTO broker_dividend_day VALUES(?,?,?,?,?,?,?,?,?)",
        (*key, plan["account_scope_sha256"], plan["evidence_sha256"], plan["content_sha256"],
         plan["events_sha256"], principal, request_id, facts["row_count"]),
    )
    for index, (row, fact) in enumerate(zip(plan["rows"], facts["rows"]), 1):
        con.execute(
            "INSERT INTO broker_dividend_event VALUES(?,?,?,?,?,?,?)",
            (*key, index, row["ticker"], row["net_cash_usd"], row["reported_fx_rate"], fact["trade_id"]),
        )
    if _prior(con, plan) != {"principal": principal, "request_id": request_id}:
        raise ValueError("BROKER_DIVIDEND_LINK_INTEGRITY")
