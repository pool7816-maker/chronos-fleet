"""Receipt-verified native FX journal reads; no writer or collector imports."""
import json

from research_observations import digest
import broker_fx_schema as schema
from broker_fx_cash import validate,totals,COMMANDS


def require_schema(con):
    if schema.validate(con):raise ValueError('BROKER_FX_SCHEMA_REQUIRED')


def head(con,provider,account_uuid,cash_day):
    require_schema(con)
    row=con.execute('SELECT revision,operation,content_sha256,source_sha256,projection_sha256,principal,request_id,facts_json '
        'FROM broker_fx_day_version WHERE provider=? AND account_uuid=? AND cash_day=? ORDER BY revision DESC LIMIT 1',
        (provider,account_uuid,cash_day)).fetchone()
    if row is None:return None
    revision,operation,content,source,projection,principal,request_id,raw=row
    facts=json.loads(raw);value=facts['source'];validate(value)
    from command_receipt_read import find
    receipt=find(con,principal,request_id)
    if (operation not in COMMANDS or receipt is None or receipt[0]!=operation or receipt[2]['facts']!=facts
            or (value['provider'],value['account_uuid'],value['cash_day'])!=(provider,account_uuid,cash_day)
            or facts['principal']!=principal or facts['request_id']!=request_id or facts['command']!=operation
            or facts['revision']!=revision or facts['content_sha256']!=content or digest(value)!=content
            or facts['source_sha256']!=source or facts['projection_sha256']!=projection or facts['totals']!=totals(value)):
        raise ValueError('BROKER_FX_RECEIPT_INTEGRITY')
    rows=con.execute('SELECT ordinal,currency,direction,amount_text,source_reference,pair_reference,leg_json '
        'FROM broker_fx_leg WHERE provider=? AND account_uuid=? AND cash_day=? AND revision=? ORDER BY ordinal',
        (provider,account_uuid,cash_day,revision)).fetchall()
    expected=[(i,leg['currency'],leg['direction'],leg['amount'],leg['source_reference'],leg['pair_reference'],
        json.dumps(leg,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False))
        for i,leg in enumerate(value['legs'])]
    if rows!=expected:raise ValueError('BROKER_FX_LEG_INTEGRITY')
    return facts


def list_heads(con,*,limit=100):
    require_schema(con)
    if type(limit) is not int or not 1<=limit<=100:raise ValueError('BROKER_FX_READ_LIMIT')
    keys=con.execute('SELECT DISTINCT provider,account_uuid,cash_day FROM broker_fx_day_version '
        'ORDER BY cash_day DESC,provider,account_uuid LIMIT ?', (limit,)).fetchall()
    return [head(con,*key) for key in keys]
