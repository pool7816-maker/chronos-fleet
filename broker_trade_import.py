"""Transaction-joining USD trade import with durable revision and receipt links."""
import json
import uuid

import broker_trade_import_schema as schema
from platform_api_core import canonical, digest

_COLUMNS = "id,date,ticker,action,quantity,price,amount_krw,memo,trade_group_id,leg_type"
_ECONOMIC = ("account_uuid", "event_key", "ticker", "action", "trade_day", "settlement_day",
             "currency", "quantity", "price", "gross_usd", "fees_usd", "net_cash_usd", "fill_ids")


def _schema(con):
    if schema.validate(con):
        raise ValueError("BROKER_TRADE_SCHEMA_REQUIRED")


def _rows(con, ids):
    if not ids:
        return []
    cursor = con.execute(f"SELECT {_COLUMNS} FROM trades WHERE id IN ({','.join('?' for _ in ids)}) ORDER BY id", ids)
    return [dict(zip(_COLUMNS.split(','), row)) for row in cursor]


def require_unlinked(con, rows):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='broker_trade_link'").fetchone():
        return
    _schema(con)
    if any(con.execute("SELECT 1 FROM broker_trade_link WHERE trade_id=?", (row["id"],)).fetchone() for row in rows):
        raise ValueError("증권사 연결 기록은 등록한 결제 근거로 정정·취소하세요.")


def head(con, account, event):
    _schema(con)
    record = con.execute("SELECT revision,operation,content_sha256,source_sha256,principal,request_id,facts_json "
                         "FROM broker_trade_version WHERE account_uuid=? AND event_key=? ORDER BY revision DESC LIMIT 1",
                         (account, event)).fetchone()
    if record is None:
        return None
    revision, operation, content, source, principal, request_id, raw = record
    from platform_commands import find
    receipt = find(con, principal, request_id)
    facts = json.loads(raw)
    if (receipt is None or receipt[0] != operation or receipt[2]["facts"] != facts
            or (facts["source"]["account_uuid"], facts["source"]["event_key"]) != (account, event)
            or facts["source"]["operation"] != operation or facts["principal"] != principal or facts["request_id"] != request_id
            or facts["revision"] != revision or facts["content_sha256"] != content
            or facts["source_sha256"] != source
            or digest({key: facts["source"][key] for key in _ECONOMIC}) != content):
        raise ValueError("BROKER_TRADE_LINK_INTEGRITY")
    links = con.execute("SELECT trade_id,revision,leg_type FROM broker_trade_link WHERE account_uuid=? AND event_key=? ORDER BY trade_id",
                        (account, event)).fetchall()
    if (_rows(con, [row[0] for row in links]) != facts["rows"] or len(links) != len(facts["rows"])
            or [(row[1], row[2]) for row in links] != [(revision, row["leg_type"]) for row in facts["rows"]]):
        raise ValueError("BROKER_TRADE_LINK_INTEGRITY")
    if facts["trade_group_id"]:
        group_ids = con.execute("SELECT id FROM trades WHERE trade_group_id=? ORDER BY id", (facts["trade_group_id"],)).fetchall()
        if [row[0] for row in group_ids] != [row["id"] for row in facts["rows"]]:
            raise ValueError("BROKER_TRADE_LINK_INTEGRITY")
    return facts


def _overlap(con, source, exclude=()):
    from datetime import date, timedelta
    first = date.fromisoformat(source["order_day"]) - timedelta(days=2)
    last = date.fromisoformat(source["settlement_day"]) + timedelta(days=2)
    rows = con.execute("SELECT t.id FROM trades t LEFT JOIN broker_trade_link b ON b.trade_id=t.id "
                       "WHERE t.ticker=? AND t.date BETWEEN ? AND ? AND b.trade_id IS NULL",
                       (source["ticker"], first.isoformat(), last.isoformat())).fetchall()
    if any(row[0] not in exclude for row in rows):
        raise ValueError("BROKER_TRADE_LEGACY_OVERLAP")
    if con.execute("SELECT 1 FROM position_checkpoint WHERE ticker=? AND as_of_date>=? LIMIT 1",
                   (source["ticker"], source["trade_day"])).fetchone():
        raise ValueError("BROKER_TRADE_CHECKPOINT_OVERLAP")


def prepare(con, source, *, source_sha256, reason):
    _schema(con)
    # This enrollment supports one Meritz account. Losing/recreating its local
    # UUID must not turn already linked events into a second account's imports.
    if con.execute("SELECT 1 FROM broker_trade_version WHERE account_uuid<>? LIMIT 1",
                   (source["account_uuid"],)).fetchone():
        raise ValueError("BROKER_TRADE_ENROLLED_ACCOUNT_CHANGED")
    previous = head(con, source["account_uuid"], source["event_key"])
    operation = source["operation"]
    content = digest({key: source[key] for key in _ECONOMIC})
    if previous is None and operation != "BROKER_MERITZ_TRADE_IMPORT":
        raise ValueError("BROKER_TRADE_ORIGINAL_REQUIRED")
    if previous is not None:
        if operation == "BROKER_MERITZ_TRADE_IMPORT":
            raise ValueError("BROKER_TRADE_ALREADY_RECORDED")
        if previous["source"]["operation"] == "BROKER_MERITZ_TRADE_VOID":
            raise ValueError("BROKER_TRADE_ALREADY_VOID")
        if source["account_scope_sha256"] != previous["source"]["account_scope_sha256"]:
            raise ValueError("BROKER_TRADE_ACCOUNT_CHANGED")
        if (source["ticker"], source["action"]) != (previous["source"]["ticker"], previous["source"]["action"]):
            raise ValueError("BROKER_TRADE_IDENTITY_CHANGED")
        if operation == "BROKER_MERITZ_TRADE_REVISE" and content == previous["content_sha256"]:
            raise ValueError("BROKER_TRADE_NO_CHANGE")
        if operation == "BROKER_MERITZ_TRADE_VOID" and content != previous["content_sha256"]:
            raise ValueError("BROKER_TRADE_VOID_MISMATCH")
    # This first supported cohort has no fees. Nonzero fees need native USD
    # cost/proceeds support in every FIFO consumer before admission is opened.
    if source["fees_usd"] != "0":
        raise ValueError("BROKER_TRADE_NONZERO_FEES_UNSUPPORTED")
    _overlap(con, source, [row["id"] for row in previous["rows"]] if previous else ())
    result = {"source": source, "source_sha256": source_sha256, "content_sha256": content,
              "previous": previous, "reason": reason}
    return {**result, "plan_sha256": digest(result)}


def apply(con, plan, *, principal, request_id):
    if not con.in_transaction:
        raise ValueError("BROKER_TRADE_WRITER_TRANSACTION_REQUIRED")
    if digest({key: value for key, value in plan.items() if key != "plan_sha256"}) != plan["plan_sha256"]:
        raise ValueError("BROKER_TRADE_PLAN_CHANGED")
    source, previous = plan["source"], plan["previous"]
    key = source["account_uuid"], source["event_key"]
    if head(con, *key) != previous:
        raise ValueError("BROKER_TRADE_STALE_HEAD")
    if previous and previous["principal"] != principal:
        raise ValueError("BROKER_TRADE_OWNER_MISMATCH")
    _overlap(con, source, [row["id"] for row in previous["rows"]] if previous else ())
    if previous:
        con.execute("DELETE FROM broker_trade_link WHERE account_uuid=? AND event_key=?", key)
        con.executemany("DELETE FROM trades WHERE id=?", [(row["id"],) for row in previous["rows"]])
    ids, group = [], None
    if source["operation"] != "BROKER_MERITZ_TRADE_VOID":
        group = uuid.uuid4().hex
        # Asset ownership starts on the confirmed execution day. Settled cash
        # moves on its independently confirmed day. No fictitious FX or deposit.
        legs = [(source["trade_day"], source["ticker"], source["action"], source["quantity"], source["price"], "ASSET"),
                (source["settlement_day"], "CASH", "SELL" if source["action"] == "BUY" else "BUY",
                 source["net_cash_usd"], "1", "AUTO_CASH")]
        for day, ticker, action, quantity, price, leg in legs:
            row = con.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo,trade_group_id,leg_type) "
                              "VALUES(?,?,?,?,?,NULL,?,?,?)", (day, ticker, action, float(quantity), float(price),
                              "[증권사 연동] 메리츠 USD 결제 · 원화 기준 미확인", group, leg))
            ids.append(row.lastrowid)
    from database import mark_portfolio_snapshot_dirty
    mark_portfolio_snapshot_dirty(con=con)
    return {"source": source, "revision": 1 if previous is None else previous["revision"] + 1,
            "content_sha256": plan["content_sha256"], "source_sha256": plan["source_sha256"],
            "previous_content_sha256": previous["content_sha256"] if previous else None,
            "principal": principal, "request_id": request_id, "trade_group_id": group,
            "rows": _rows(con, ids), "reason": plan["reason"]}


def bind_receipt(con, plan, facts, *, principal, request_id):
    if not con.in_transaction or facts["principal"] != principal or facts["request_id"] != request_id:
        raise ValueError("BROKER_TRADE_WRITER_TRANSACTION_REQUIRED")
    source = plan["source"]
    if (facts["source"] != source or facts["content_sha256"] != plan["content_sha256"]
            or facts["source_sha256"] != plan["source_sha256"]):
        raise ValueError("BROKER_TRADE_PLAN_CHANGED")
    con.execute("INSERT INTO broker_trade_version VALUES(?,?,?,?,?,?,?,?,?)",
                (source["account_uuid"], source["event_key"], facts["revision"], source["operation"],
                 plan["content_sha256"], plan["source_sha256"], principal, request_id, canonical(facts)))
    for row in facts["rows"]:
        con.execute("INSERT INTO broker_trade_link VALUES(?,?,?,?,?)", (source["account_uuid"], source["event_key"],
                    facts["revision"], row["id"], row["leg_type"]))
    if head(con, source["account_uuid"], source["event_key"]) != facts:
        raise ValueError("BROKER_TRADE_LINK_INTEGRITY")
