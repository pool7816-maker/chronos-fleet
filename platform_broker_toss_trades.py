"""Protected prospective Toss stock-settlement enrollment and common commands."""
from datetime import datetime,timezone
from pathlib import Path
import uuid

import broker_collection_state as state
import broker_trade_import as importer
import broker_toss_settlement as source
import platform_api_core as core
from broker_collection_plan import KST

from installation_paths import DATA_ROOT

CONFIG = DATA_ROOT / "broker-toss-trade-import" / "enrollment.json"
CONTRACT='chronos.broker_toss_trade_enrollment.v1'


def read_enrollment():
    state._root(CONFIG.parent,private=True)
    value=state._parse(state._read_bound(CONFIG,limit=4096))
    if (type(value) is not dict or set(value)!={'contract','enabled','account_uuid','account_scope_sha256','first_day','automatic_initial_records'}
            or value['contract']!=CONTRACT or value['enabled'] is not True
            or str(uuid.UUID(value['account_uuid']))!=value['account_uuid']
            or type(value['automatic_initial_records']) is not bool):
        raise ValueError('TOSS_TRADE_ENROLLMENT')
    from datetime import date
    if date.fromisoformat(value['first_day']).isoformat()!=value['first_day']:raise ValueError('TOSS_TRADE_ENROLLMENT')
    state._pin(value['account_scope_sha256'])
    import platform_broker_dividends as dividends
    if dividends.CONFIG.is_file():
        other=dividends._enrollment()
        if any(value[key]!=other[key] for key in ('account_uuid','account_scope_sha256')):
            raise ValueError('TOSS_TRADE_ACCOUNT_CHANGED')
    return value


def load_reviews(config):
    from collections import Counter
    from datetime import timedelta
    from broker_rollforward_store import load_published
    from broker_toss_trade_source import load_day
    _,generation,current=load_published()
    if not current or generation is None:raise ValueError('TOSS_TRADE_PUBLICATION_REQUIRED')
    today=datetime.now(timezone.utc).astimezone(KST).date().isoformat()
    cells={c['day']:c for c in generation['merged']['days'] if c['resource']=='toss.transactions'
        and config['first_day']<=c['day']<today}
    recorded={}
    with core.readonly_snapshot() as snapshot:
        con=snapshot.connection
        if 17 not in core._capability(con)['pending_versions']:
            keys=con.execute('SELECT DISTINCT event_key FROM broker_toss_trade_version WHERE account_uuid=?',
                (config['account_uuid'],)).fetchall()
            for (event,) in keys:
                prior=importer.head(con,config['account_uuid'],event,provider='toss')
                if prior['source']['operation']!='BROKER_TOSS_TRADE_VOID':
                    recorded.setdefault(prior['source']['settlement_day'],[]).append(prior['source'])
    days=sorted(set(recorded)|{day for day,c in cells.items() if c['selected'] is not None
        and any(r['kind']=='TRADE' and r['currency']=='USD' for r in c['selected']['rows'])},reverse=True)
    cutoff=(datetime.now(KST).date()-timedelta(days=7)).isoformat()
    reviews={};held=0
    for day in days:
        cell=cells.get(day)
        if day<cutoff and day in recorded:
            # Compare the newly published economics with receipt-verified facts;
            # do not silently skip a late deletion, addition or source change.
            rows=[] if cell is None or cell['selected'] is None else cell['selected']['rows']
            actual=Counter(core.digest({k:v for k,v in r.items() if k!='evidence_ref'}) for r in rows
                if r['kind']=='TRADE' and r['currency']=='USD')
            expected=Counter(r['transaction_projection_sha256'] for r in recorded[day])
            if (cell is None or cell['selected'] is None or cell['latest_attempt']['status']!='COMPLETE'
                    or actual!=expected):held+=1
            continue
        try:
            raw=load_day(day)
            if raw['account_scope_sha256']!=config['account_scope_sha256']:raise ValueError('TOSS_TRADE_SCOPE')
            matched=source.match(raw['transactions'],raw['orders'],account_uuid=config['account_uuid'],
                account_scope_sha256=config['account_scope_sha256'],settlement_day=day,today=today)
            held+=len(matched['held'])
            if set(r['event_key'] for r in recorded.get(day,[]))-set(r['event_key'] for r in matched['facts']):
                held+=1
            for fact in matched['facts']:
                code=str(uuid.uuid5(uuid.UUID(config['account_uuid']),fact['event_key']))
                if code in reviews:raise ValueError('TOSS_TRADE_DUPLICATED_EVENT')
                reviews[code]=(fact,core.digest({'fact':fact,'head':raw['collection_pointer_sha256'],'source':raw['source_sha256']}))
        except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError):
            held+=1
    return reviews,held


def _load(review_id):
    try:
        if str(uuid.UUID(review_id))!=review_id:raise ValueError()
        config=read_enrollment();reviews,_=load_reviews(config)
        fact,pin=reviews[review_id]
        return fact,pin,core.digest(config)
    except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError):
        raise core.APIError('BROKER_TRADE_UNVERIFIED','계좌·주문번호·실제 결제가 일치하는 토스 근거가 필요합니다.',409) from None


def list_reviews():
    try:
        config=read_enrollment();reviews,held=load_reviews(config)
        with core.readonly_snapshot() as snapshot:
            con=snapshot.connection;available=17 not in core._capability(con)['pending_versions']
            recorded=con.execute('SELECT count(*) FROM broker_toss_trade_version v WHERE account_uuid=? AND revision=(SELECT max(revision) FROM broker_toss_trade_version x WHERE x.account_uuid=v.account_uuid AND x.event_key=v.event_key) AND operation<>?',(config['account_uuid'],'BROKER_TOSS_TRADE_VOID')).fetchone()[0] if available else 0
            items=[]
            for code,(fact,_) in reviews.items():
                previous=importer.head(con,fact['account_uuid'],fact['event_key'],provider='toss') if available else None
                if previous and previous['source']['operation']=='BROKER_TOSS_TRADE_VOID':continue
                if previous and previous['content_sha256']==importer.economic(fact,'toss'):continue
                items.append({'code':code,'label':f"{fact['ticker']} · {fact['settlement_day']} 실제 결제",
                    'command':'BROKER_TOSS_TRADE_REVISE' if previous else fact['operation']})
        return {'items':items,'verified':len(reviews),'recorded':recorded,'rejected':held}
    except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError):
        return {'items':[],'status':'ENROLLMENT_OR_API_EVIDENCE_REQUIRED'}


def prepare(con,command,body,*,preview_only=False):
    if preview_only:
        core._fields(body,('review_id','reason'),('expected_review_sha256',))
    else:
        core._fields(body,('review_id','reason','expected_review_sha256'))
    reason=core._memo(body['reason'])
    if not reason:raise ValueError('토스 실제 결제의 기장·정정 사유를 확인하세요.')
    if 17 in core._capability(con)['pending_versions']:
        raise core.APIError('OPTIONAL_MIGRATION_REQUIRED','토스 매매 원장 연결의 선택 이관이 필요합니다.',503)
    fact,pin,enrollment=_load(body['review_id'])
    if command=='BROKER_TOSS_TRADE_REVISE' and fact['operation']=='BROKER_TOSS_TRADE_IMPORT':fact={**fact,'operation':command}
    if command not in source.COMMANDS or fact['operation']!=command:raise ValueError('토스 결제 근거와 처리 유형이 다릅니다.')
    plan=importer.prepare(con,fact,source_sha256=pin,reason=reason,provider='toss')
    review_sha=core.digest({'plan':plan['plan_sha256'],'enrollment':enrollment})
    if 'expected_review_sha256' in body and body['expected_review_sha256']!=review_sha:
        raise core.APIError('BROKER_TRADE_STALE_REVIEW','토스 결제 근거가 바뀌었습니다. 다시 미리보기하세요.')
    return {'plan':plan,'review_id':body['review_id'],'config_sha256':enrollment,'review_sha256':review_sha}


def require_current(prepared):
    fact,pin,enrollment=_load(prepared['review_id'])
    if prepared['plan']['source']['operation']=='BROKER_TOSS_TRADE_REVISE' and fact['operation']=='BROKER_TOSS_TRADE_IMPORT':
        fact={**fact,'operation':'BROKER_TOSS_TRADE_REVISE'}
    if fact!=prepared['plan']['source'] or pin!=prepared['plan']['source_sha256'] or enrollment!=prepared['config_sha256']:
        raise core.APIError('BROKER_TRADE_STALE_REVIEW','저장 전 토스 결제 또는 계좌 등록이 바뀌었습니다.')


def preview(con,value):
    if value['target']!={'kind':'NEW'}:raise ValueError('토스 결제 사건을 선택하세요.')
    prepared=prepare(con,value['command'],value['body'],preview_only=True)
    return {'request':value,'before':prepared['plan']['previous'],
        'after':{'settlement':prepared['plan']['source'],'review_sha256':prepared['review_sha256']},
        'scope':'PORTFOLIO','notice':'실제 USD 결제·수수료를 연결합니다. 원화 세금 기준은 별도 확인이 필요합니다.'}
