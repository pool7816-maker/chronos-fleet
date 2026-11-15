"""Transaction-joining USD trade import with durable revision and receipt links."""
import json
import uuid

import broker_trade_import_schema as schema
from platform_api_core import canonical, digest

from broker_trade_read import _COLUMNS,_ECONOMIC,_TOSS_ECONOMIC,model,economic,_schema,_rows,head


def require_unlinked(con, rows):
    for provider in ('meritz','toss'):
        link=model(provider)[2]
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(link,)).fetchone():
            _schema(con,provider)
            if any(con.execute(f"SELECT 1 FROM {link} WHERE trade_id=?",(row['id'],)).fetchone() for row in rows):
                raise ValueError("증권사 연결 기록은 등록한 결제 근거로 정정·취소하세요.")


def _overlap(con, source, exclude=()):
    from datetime import date, timedelta
    first = date.fromisoformat(source["trade_day"]) - timedelta(days=2)
    last = date.fromisoformat(source["settlement_day"]) + timedelta(days=2)
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='broker_trade_link'").fetchone():
        rows = con.execute("SELECT t.id FROM trades t LEFT JOIN broker_trade_link b ON b.trade_id=t.id "
                           "WHERE t.ticker=? AND t.date BETWEEN ? AND ? AND b.trade_id IS NULL",
                           (source["ticker"], first.isoformat(), last.isoformat())).fetchall()
    else:
        rows = con.execute("SELECT id FROM trades WHERE ticker=? AND date BETWEEN ? AND ?",
                           (source['ticker'],first.isoformat(),last.isoformat())).fetchall()
    other_linked=set()
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='broker_toss_trade_link'").fetchone():
        _schema(con,'toss')
        other_linked={r[0] for r in con.execute('SELECT trade_id FROM broker_toss_trade_link')}
    if any(row[0] not in exclude and row[0] not in other_linked for row in rows):
        raise ValueError("BROKER_TRADE_LEGACY_OVERLAP")
    if con.execute("SELECT 1 FROM position_checkpoint WHERE ticker=? AND as_of_date>=? LIMIT 1",
                   (source["ticker"], source["trade_day"])).fetchone():
        raise ValueError("BROKER_TRADE_CHECKPOINT_OVERLAP")


def prepare(con, source, *, source_sha256, reason,provider='meritz'):
    _schema(con,provider)
    _,versions,_,prefix,fields,_=model(provider)
    # This enrollment supports one account per provider. Losing/recreating its local
    # UUID must not turn already linked events into a second account's imports.
    if con.execute(f"SELECT 1 FROM {versions} WHERE account_uuid<>? LIMIT 1",
                   (source["account_uuid"],)).fetchone():
        raise ValueError("BROKER_TRADE_ENROLLED_ACCOUNT_CHANGED")
    previous = head(con, source["account_uuid"], source["event_key"],provider=provider)
    operation = source["operation"]
    content = digest({key: source[key] for key in fields})
    if operation not in {prefix+suffix for suffix in ('IMPORT','REVISE','VOID')}:
        raise ValueError('BROKER_TRADE_OPERATION')
    if previous is None and operation != prefix+'IMPORT':
        raise ValueError("BROKER_TRADE_ORIGINAL_REQUIRED")
    if previous is not None:
        if operation == prefix+'IMPORT':
            raise ValueError("BROKER_TRADE_ALREADY_RECORDED")
        if previous["source"]["operation"] == prefix+'VOID':
            raise ValueError("BROKER_TRADE_ALREADY_VOID")
        if source["account_scope_sha256"] != previous["source"]["account_scope_sha256"]:
            raise ValueError("BROKER_TRADE_ACCOUNT_CHANGED")
        if (source["ticker"], source["action"]) != (previous["source"]["ticker"], previous["source"]["action"]):
            raise ValueError("BROKER_TRADE_IDENTITY_CHANGED")
        if operation == prefix+'REVISE' and content == previous["content_sha256"]:
            raise ValueError("BROKER_TRADE_NO_CHANGE")
        if operation == prefix+'VOID' and content != previous["content_sha256"]:
            raise ValueError("BROKER_TRADE_VOID_MISMATCH")
    from broker_native_costs import require_settled_costs
    require_settled_costs(source)
    _overlap(con, source, [row["id"] for row in previous["rows"]] if previous else ())
    result = {"source": source, "source_sha256": source_sha256, "content_sha256": content,
              "previous": previous, "reason": reason}
    if provider!='meritz':
        result['provider']=provider
    return {**result, "plan_sha256": digest(result)}


def apply(con, plan, *, principal, request_id):
    if not con.in_transaction:
        raise ValueError("BROKER_TRADE_WRITER_TRANSACTION_REQUIRED")
    if digest({key: value for key, value in plan.items() if key != "plan_sha256"}) != plan["plan_sha256"]:
        raise ValueError("BROKER_TRADE_PLAN_CHANGED")
    source, previous = plan["source"], plan["previous"]
    provider=plan.get('provider','meritz')
    _,_,links,prefix,_,label=model(provider)
    key = source["account_uuid"], source["event_key"]
    if head(con, *key,provider=provider) != previous:
        raise ValueError("BROKER_TRADE_STALE_HEAD")
    if previous and previous["principal"] != principal:
        raise ValueError("BROKER_TRADE_OWNER_MISMATCH")
    _overlap(con, source, [row["id"] for row in previous["rows"]] if previous else ())
    if previous:
        con.execute(f"DELETE FROM {links} WHERE account_uuid=? AND event_key=?", key)
        con.executemany("DELETE FROM trades WHERE id=?", [(row["id"],) for row in previous["rows"]])
    ids, group = [], None
    if source["operation"] != prefix+'VOID':
        group = uuid.uuid4().hex
        # Asset ownership starts on the confirmed execution day. Settled cash
        # moves on its independently confirmed day. No fictitious FX or deposit.
        legs = [(source["trade_day"], source["ticker"], source["action"], source["quantity"], source["price"], "ASSET"),
                (source["settlement_day"], "CASH", "SELL" if source["action"] == "BUY" else "BUY",
                 source["net_cash_usd"], "1", "AUTO_CASH")]
        for day, ticker, action, quantity, price, leg in legs:
            row = con.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo,trade_group_id,leg_type) "
                              "VALUES(?,?,?,?,?,NULL,?,?,?)", (day, ticker, action, float(quantity), float(price),
                              f"[증권사 연동] {label} USD 결제 · 원화 기준 미확인", group, leg))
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
    provider=plan.get('provider','meritz')
    _,versions,links,_,_,_=model(provider)
    if (facts["source"] != source or facts["content_sha256"] != plan["content_sha256"]
            or facts["source_sha256"] != plan["source_sha256"]):
        raise ValueError("BROKER_TRADE_PLAN_CHANGED")
    con.execute(f"INSERT INTO {versions} VALUES(?,?,?,?,?,?,?,?,?)",
                (source["account_uuid"], source["event_key"], facts["revision"], source["operation"],
                 plan["content_sha256"], plan["source_sha256"], principal, request_id, canonical(facts)))
    for row in facts["rows"]:
        con.execute(f"INSERT INTO {links} VALUES(?,?,?,?,?)", (source["account_uuid"], source["event_key"],
                    facts["revision"], row["id"], row["leg_type"]))
    if head(con, source["account_uuid"], source["event_key"],provider=provider) != facts:
        raise ValueError("BROKER_TRADE_LINK_INTEGRITY")
