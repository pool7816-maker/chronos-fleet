"""Protected prospective FX enrollment and owner-reviewed journal commands."""
from contextlib import nullcontext
from datetime import datetime,timezone
from pathlib import Path
import uuid

import broker_collection_state as state
from broker_collection_plan import KST
from broker_fx_cash import account,day,pin,require,COMMANDS,PROVIDERS,totals
import platform_api_core as core

from installation_paths import DATA_ROOT

CONFIG = DATA_ROOT / "broker-fx-import" / "enrollment.json"
CONTRACT='chronos.broker_fx_enrollment.v1'


def read_enrollment():
    state._root(CONFIG.parent,private=True)
    value=state._parse(state._read_bound(CONFIG,limit=8192))
    require(type(value) is dict and set(value)=={'contract','enabled','first_day','automatic_initial_records','accounts'}
        and value['contract']==CONTRACT and value['enabled'] is True
        and type(value['automatic_initial_records']) is bool and set(value['accounts'])==set(PROVIDERS),'ENROLLMENT')
    day(value['first_day'])
    import platform_broker_trades as meritz
    import platform_broker_dividends as toss
    existing={'meritz':meritz.read_enrollment(),'toss':toss._enrollment()}
    for provider,entry in value['accounts'].items():
        require(type(entry) is dict and set(entry)=={'account_uuid','account_scope_sha256'},'ENROLLMENT')
        account(entry['account_uuid']);pin(entry['account_scope_sha256'])
        require(all(entry[k]==existing[provider][k] for k in entry),'ENROLLMENT_ACCOUNT_CHANGED')
    return value


def review_id(provider,entry,cash_day):
    return str(uuid.uuid5(uuid.UUID(entry['account_uuid']),'FX_DAY:'+provider+':'+cash_day))


def load_reviews(config):
    from broker_rollforward_store import load_published
    from broker_fx_source import load_day,published_projection
    from broker_fx_read import head
    from decision_snapshot import active_connection
    _,generation,current=load_published()
    require(current and generation is not None,'PUBLICATION_REQUIRED')
    # Even an unchanged historical journal cannot certify a newly selected
    # account. Bind the current collection seed before the stable-day shortcut.
    from broker_service_storage import STATE_ROOT
    root=state._root(STATE_ROOT,private=True)
    seed=state._hash(state._read_bound(root/'seed.json',limit=state._MAX_SEED))
    _,requests=state._load_seed(root/'seed.json',seed,root)
    scopes={r['scope']['resource']:r['scope']['account_scope_sha256'] for r in requests}
    require(all(scopes[provider+'.fx']==entry['account_scope_sha256']
        for provider,entry in config['accounts'].items()) and
        scopes['meritz.transactions']==config['accounts']['meritz']['account_scope_sha256'],'SOURCE_ACCOUNT')
    today=datetime.now(timezone.utc).astimezone(KST).date().isoformat()
    cells={(c['resource'],c['day']):c for c in generation['merged']['days']}
    recorded={}
    # Preview and the collector's admission check already own a read snapshot.
    # Borrow it there, while standalone reads still pin their own transaction.
    borrowed = active_connection()
    with (nullcontext() if borrowed is not None else core.readonly_snapshot()) as snapshot:
        con = borrowed if borrowed is not None else snapshot.connection
        if 18 not in core._capability(con)['pending_versions']:
            for provider,entry in config['accounts'].items():
                for (cash_day,) in con.execute('SELECT DISTINCT cash_day FROM broker_fx_day_version '
                        'WHERE provider=? AND account_uuid=?',(provider,entry['account_uuid'])):
                    recorded[provider,cash_day]=head(con,provider,entry['account_uuid'],cash_day)
    candidates=set(recorded)|{(provider,cash_day) for (resource,cash_day),cell in cells.items()
        for provider in PROVIDERS if resource==provider+'.fx' and config['first_day']<=cash_day<today
        and cell['selected'] is not None and cell['selected']['rows']}
    reviews={};held=0;already=0
    # Financial backlog is oldest first; newer rows cannot hide the earlier gap.
    for provider,cash_day in sorted(candidates,key=lambda x:(x[1],x[0])):
        selected={name:cells[name,cash_day] for name in (provider+'.fx','meritz.transactions')
                  if (name,cash_day) in cells and (provider=='meritz' or name==provider+'.fx')}
        previous=recorded.get((provider,cash_day))
        try:
            projection=published_projection(provider,cash_day,selected)
            if previous and projection==previous['projection_sha256']:
                already+=1;continue
            source,proof,projection=load_day(provider,cash_day,config['accounts'][provider])
            if source is None:
                if previous:held+=1  # disappearance never silently voids a prior native movement
                continue
            code=review_id(provider,config['accounts'][provider],cash_day)
            reviews[code]=(source,proof,projection)
        except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError,StopIteration):held+=1
        if len(reviews)>=16:break
    return reviews,held,already


def _load(code):
    try:
        account(code)
        config=read_enrollment();reviews,_,_=load_reviews(config)
        require(code in reviews,'REVIEW_UNAVAILABLE')
        return (*reviews[code],state._hash(state._read_bound(CONFIG,limit=8192)))
    except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError):
        raise core.APIError('BROKER_FX_UNVERIFIED','등록된 계좌와 종료일 환전 근거를 확인하세요.',409) from None


def list_reviews():
    from record_taxonomy import COMMAND_TYPES
    catalog={'providers':PROVIDERS,'commands':{c:COMMAND_TYPES[c] for c in sorted(COMMANDS)}}
    if not CONFIG.is_file():return {**catalog,'items':[],'status':'NOT_ENABLED','verified':0,'recorded':0,'rejected':0}
    try:
        config=read_enrollment();reviews,held,already=load_reviews(config)
        from broker_fx_read import head
        items=[]
        with core.readonly_snapshot() as snapshot:
            ready=18 not in core._capability(snapshot.connection)['pending_versions']
            for code,(source,_,_) in reviews.items():
                previous=head(snapshot.connection,source['provider'],source['account_uuid'],source['cash_day']) if ready else None
                items.append({'code':code,'provider':source['provider'],'day':source['cash_day'],
                    'label':PROVIDERS[source['provider']]+' · '+source['cash_day']+' 환전 정산',
                    'command':'BROKER_FX_DAY_REVISE' if previous else 'BROKER_FX_DAY_IMPORT'})
        return {**catalog,'items':items,'verified':len(reviews),'recorded':already,'rejected':held}
    except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError):
        return {**catalog,'items':[],'status':'ENROLLMENT_OR_SOURCE_REQUIRED'}


def prepare(con,command,body,*,preview_only=False):
    if preview_only:core._fields(body,('review_id','reason'),('expected_review_sha256',))
    else:core._fields(body,('review_id','reason','expected_review_sha256'))
    reason=core._memo(body['reason']);require(reason.strip(),'REASON_REQUIRED')
    if 18 in core._capability(con)['pending_versions']:
        raise core.APIError('OPTIONAL_MIGRATION_REQUIRED','환전 정산 원장용 선택 이관이 필요합니다.',503)
    source,proof,projection,config_pin=_load(body['review_id'])
    from broker_fx_import import prepare as prepare_import
    plan=prepare_import(con,command,source,source_sha256=proof,projection_sha256=projection,reason=reason)
    review_sha=core.digest({'plan':plan['plan_sha256'],'enrollment':config_pin})
    if 'expected_review_sha256' in body and body['expected_review_sha256']!=review_sha:
        raise core.APIError('BROKER_FX_STALE_REVIEW','환전 원문 또는 기장 상태가 바뀌었습니다. 다시 미리보기하세요.')
    return {'plan':plan,'review_id':body['review_id'],'config_sha256':config_pin,'review_sha256':review_sha}


def require_current(prepared):
    source,proof,projection,config_pin=_load(prepared['review_id'])
    if (source!=prepared['plan']['source'] or proof!=prepared['plan']['source_sha256']
            or projection!=prepared['plan']['projection_sha256'] or config_pin!=prepared['config_sha256']):
        raise core.APIError('BROKER_FX_STALE_REVIEW','저장 전 환전 원문 또는 계좌 등록이 바뀌었습니다.')


def preview(con,value):
    from record_taxonomy import BROKER_FX_PAIRING_BASES
    require(value['target']=={'kind':'NEW'},'REVIEW_TARGET')
    prepared=prepare(con,value['command'],value['body'],preview_only=True)
    return {'request':value,'before':prepared['plan']['previous'],'after':{'source':prepared['plan']['source'],
        'totals':totals(prepared['plan']['source']),'review_sha256':prepared['review_sha256'],
        'pairing_label':BROKER_FX_PAIRING_BASES[prepared['plan']['source']['pairing_basis']]},'scope':'NONE',
        'notice':'증권사가 보고한 원화·달러 정산 이동을 기록합니다. 외부 입금·잔액·주식 원화 원가로 자동 합산하지 않습니다.'}


def read_journal():
    from broker_fx_read import list_heads
    from record_taxonomy import BROKER_FX_PAIRING_BASES
    with core.readonly_snapshot() as snapshot:
        if 18 in core._capability(snapshot.connection)['pending_versions']:
            return {'items':[],'status':'MIGRATION_REQUIRED','cash_balance_certified':False}
        values=list_heads(snapshot.connection)
    return {'items':[{'provider':v['source']['provider'],'day':v['source']['cash_day'],'revision':v['revision'],
        'leg_count':len(v['source']['legs']),'pairing_basis':v['source']['pairing_basis'],
        'pairing_label':BROKER_FX_PAIRING_BASES[v['source']['pairing_basis']],'totals':v['totals']} for v in values],
        'status':'REPORTED_SETTLEMENT_MOVEMENTS','cash_balance_certified':False,'legacy_usd_book_changed':False,
        'stock_trade_fx_basis_assigned':False}
