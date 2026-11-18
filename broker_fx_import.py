"""Owner-transaction FX journal records, without changing the legacy USD book."""
from datetime import datetime,timezone

from platform_api_core import canonical,digest
from broker_collection_plan import KST
from broker_fx_cash import validate,pin,COMMANDS,totals
from broker_fx_read import require_schema,head


def prepare(con,command,source,*,source_sha256,projection_sha256,reason):
    require_schema(con);validate(source);pin(source_sha256);pin(projection_sha256)
    if command not in COMMANDS or not isinstance(reason,str) or not reason.strip():
        raise ValueError('BROKER_FX_COMMAND_OR_REASON')
    if source['cash_day']>=datetime.now(timezone.utc).astimezone(KST).date().isoformat():
        raise ValueError('BROKER_FX_CLOSED_DAY_REQUIRED')
    provider,account,cash_day=(source[k] for k in ('provider','account_uuid','cash_day'))
    if con.execute('SELECT 1 FROM broker_fx_day_version WHERE provider=? AND account_uuid<>? LIMIT 1',(provider,account)).fetchone():
        raise ValueError('BROKER_FX_ACCOUNT_CHANGED')
    previous=head(con,provider,account,cash_day)
    content=digest(source)
    if command=='BROKER_FX_DAY_IMPORT' and previous is not None:raise ValueError('BROKER_FX_ALREADY_RECORDED')
    if command=='BROKER_FX_DAY_REVISE':
        if previous is None:raise ValueError('BROKER_FX_PREVIOUS_REQUIRED')
        if previous['source']['account_scope_sha256']!=source['account_scope_sha256']:raise ValueError('BROKER_FX_ACCOUNT_CHANGED')
        if previous['content_sha256']==content:raise ValueError('BROKER_FX_NO_CHANGE')
    plan={'command':command,'source':source,'source_sha256':source_sha256,'content_sha256':content,
        'projection_sha256':projection_sha256,'previous':previous,'reason':reason}
    return {**plan,'plan_sha256':digest(plan)}


def apply(con,plan,*,principal,request_id):
    if not con.in_transaction:raise ValueError('BROKER_FX_WRITER_TRANSACTION_REQUIRED')
    if digest({k:v for k,v in plan.items() if k!='plan_sha256'})!=plan['plan_sha256']:
        raise ValueError('BROKER_FX_PLAN_CHANGED')
    source=plan['source'];validate(source)
    previous=head(con,source['provider'],source['account_uuid'],source['cash_day'])
    if previous!=plan['previous']:raise ValueError('BROKER_FX_STALE_HEAD')
    if previous and previous['principal']!=principal:raise ValueError('BROKER_FX_OWNER_MISMATCH')
    return {'command':plan['command'],'source':source,'content_sha256':plan['content_sha256'],
        'source_sha256':plan['source_sha256'],'previous_content_sha256':previous['content_sha256'] if previous else None,
        'projection_sha256':plan['projection_sha256'],
        'revision':previous['revision']+1 if previous else 1,'principal':principal,'request_id':request_id,
        'totals':totals(source),'reason':plan['reason'],'legacy_usd_book_changed':False,
        'cash_balance_certified':False,'stock_trade_fx_basis_assigned':False}


def bind_receipt(con,plan,facts,*,principal,request_id):
    if (not con.in_transaction or facts['principal']!=principal or facts['request_id']!=request_id
            or facts['source']!=plan['source'] or facts['content_sha256']!=plan['content_sha256']
            or facts['source_sha256']!=plan['source_sha256'] or facts['projection_sha256']!=plan['projection_sha256']):
        raise ValueError('BROKER_FX_PLAN_CHANGED')
    if apply(con,plan,principal=principal,request_id=request_id)!=facts:
        raise ValueError('BROKER_FX_PLAN_CHANGED')
    source=plan['source'];key=source['provider'],source['account_uuid'],source['cash_day']
    if head(con,*key)!=plan['previous']:raise ValueError('BROKER_FX_STALE_HEAD')
    con.execute('INSERT INTO broker_fx_day_version VALUES(?,?,?,?,?,?,?,?,?,?,?)',
        (*key,facts['revision'],facts['command'],facts['content_sha256'],facts['source_sha256'],facts['projection_sha256'],principal,request_id,canonical(facts)))
    for i,leg in enumerate(source['legs']):
        con.execute('INSERT INTO broker_fx_leg VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            (*key,facts['revision'],i,leg['currency'],leg['direction'],leg['amount'],leg['source_reference'],leg['pair_reference'],canonical(leg)))
    if head(con,*key)!=facts:raise ValueError('BROKER_FX_RECEIPT_INTEGRITY')
