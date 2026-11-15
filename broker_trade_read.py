"""Receipt-verified broker links for read-only consumers; no writer imports."""
import json
import broker_trade_import_schema as schema
from research_observations import digest

_COLUMNS = "id,date,ticker,action,quantity,price,amount_krw,memo,trade_group_id,leg_type"
_ECONOMIC = ("account_uuid", "event_key", "ticker", "action", "trade_day", "settlement_day",
             "currency", "quantity", "price", "gross_usd", "fees_usd", "net_cash_usd", "fill_ids")
_TOSS_ECONOMIC = _ECONOMIC[:-1] + ('order_id',)


def model(provider='meritz'):
    """Internal, fixed table/command names; never accept SQL names from a client."""
    if provider=='meritz':
        return schema,'broker_trade_version','broker_trade_link','BROKER_MERITZ_TRADE_',_ECONOMIC,'메리츠'
    if provider=='toss':
        import broker_toss_trade_schema
        return broker_toss_trade_schema,'broker_toss_trade_version','broker_toss_trade_link','BROKER_TOSS_TRADE_',_TOSS_ECONOMIC,'토스'
    raise ValueError('BROKER_TRADE_PROVIDER')


def economic(source,provider='meritz'):
    return digest({key:source[key] for key in model(provider)[4]})


def _schema(con,provider='meritz'):
    if model(provider)[0].validate(con):
        raise ValueError("BROKER_TRADE_SCHEMA_REQUIRED")


def _rows(con, ids):
    if not ids:
        return []
    cursor = con.execute(f"SELECT {_COLUMNS} FROM trades WHERE id IN ({','.join('?' for _ in ids)}) ORDER BY id", ids)
    return [dict(zip(_COLUMNS.split(','), row)) for row in cursor]


def head(con, account, event,*,provider='meritz'):
    _schema(con,provider)
    _,versions,links,_,fields,_=model(provider)
    record = con.execute("SELECT revision,operation,content_sha256,source_sha256,principal,request_id,facts_json "
                         f"FROM {versions} WHERE account_uuid=? AND event_key=? ORDER BY revision DESC LIMIT 1",
                         (account, event)).fetchone()
    if record is None:
        return None
    revision, operation, content, source, principal, request_id, raw = record
    from command_receipt_read import find
    receipt = find(con, principal, request_id)
    facts = json.loads(raw)
    if (receipt is None or receipt[0] != operation or receipt[2]["facts"] != facts
            or (facts["source"]["account_uuid"], facts["source"]["event_key"]) != (account, event)
            or facts["source"]["operation"] != operation or facts["principal"] != principal or facts["request_id"] != request_id
            or facts["revision"] != revision or facts["content_sha256"] != content
            or facts["source_sha256"] != source
            or digest({key: facts["source"][key] for key in fields}) != content):
        raise ValueError("BROKER_TRADE_LINK_INTEGRITY")
    links = con.execute(f"SELECT trade_id,revision,leg_type FROM {links} WHERE account_uuid=? AND event_key=? ORDER BY trade_id",
                        (account, event)).fetchall()
    if (_rows(con, [row[0] for row in links]) != facts["rows"] or len(links) != len(facts["rows"])
            or [(row[1], row[2]) for row in links] != [(revision, row["leg_type"]) for row in facts["rows"]]):
        raise ValueError("BROKER_TRADE_LINK_INTEGRITY")
    if facts["trade_group_id"]:
        group_ids = con.execute("SELECT id FROM trades WHERE trade_group_id=? ORDER BY id", (facts["trade_group_id"],)).fetchall()
        if [row[0] for row in group_ids] != [row["id"] for row in facts["rows"]]:
            raise ValueError("BROKER_TRADE_LINK_INTEGRITY")
    return facts


