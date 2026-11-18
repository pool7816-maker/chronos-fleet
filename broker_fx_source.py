"""Replay closed FX days from committed, published local broker evidence."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from pathlib import Path

import broker_collection_state as state
from broker_collection_plan import KST
from broker_collection_review import _instant,_run_windows
from broker_collection_sources import fetch_window,PARTITION_CONTRACT,MAX_PAGES,HISTORICAL_RECHECK_MODE
from broker_rollforward_sources import _verify_toss_account
from broker_rollforward_store import load_published
from broker_service_storage import STATE_ROOT,EVIDENCE_ROOT
from research_observations import digest
from broker_fx_cash import require,day,pin,meritz_day,toss_day

MAX_RUNS=64


def published_projection(provider,cash_day,cells):
    """Stable reported economics, without transport fingerprints or row ordering."""
    resource=provider+'.fx'
    require(resource in cells and cells[resource]['selected'] is not None
            and cells[resource]['latest_attempt']['status']=='COMPLETE','DAY_INCOMPLETE')
    rows={resource:sorted([{k:v for k,v in row.items() if k!='evidence_ref'}
        for row in cells[resource]['selected']['rows']],key=digest)}
    if provider=='meritz':
        cash=cells.get('meritz.transactions')
        require(cash is not None and cash['selected'] is not None and cash['latest_attempt']['status']=='COMPLETE','DAY_INCOMPLETE')
        rows['meritz.transactions']=sorted([{k:v for k,v in row.items() if k!='evidence_ref'}
            for row in cash['selected']['rows'] if row['kind']=='FX'],key=digest)
    return digest({'provider':provider,'cash_day':cash_day,'rows':rows})


def replay_rows(resource,source,window,*,cash_day,credential_pin,planned,finished):
    """Validate native pagination and body replay, never call a provider."""
    if source.get('contract')==PARTITION_CONTRACT:
        parts=[(p['from_day'],p['to_day'],p['result']) for p in source['segments']]
    else:parts=[(window['from_day'],window['to_day'],source)]
    matches=[p for p in parts if p[0]<=cash_day<=p[1]]
    require(len(matches)==1,'SOURCE_SEGMENT')
    first,last,native=matches[0];selected={**window,'from_day':first,'to_day':last}
    provider=resource.split('.')[0]
    if provider=='toss':
        private=native['private_scope']
        _verify_toss_account(private['account_seq'],window['scope'],credential_pin)
        account=int(private['account_seq']);pages=native['raw_responses']
        require((private['from_date'],private['to_date'])==(first,last),'SOURCE_SCOPE')
    else:account=None;pages=native['raw_pages']
    require(type(pages) is list and 1<=len(pages)<=MAX_PAGES,'SOURCE_PAGES')
    cursor=0
    def read(path,params,**_):
        nonlocal cursor
        require(cursor<len(pages),'SOURCE_PAGES')
        page=pages[cursor];cursor+=1
        stamp=_instant(page['read_at'])
        require(planned<=stamp<=finished and stamp.astimezone(KST).date().isoformat()>cash_day,'SOURCE_CLOCK')
        if provider=='toss':require(path==page['path'] and params==page['params'],'SOURCE_REQUEST')
        return deepcopy(page)
    replay=fetch_window(selected,call=read,account_seq=account,max_pages=MAX_PAGES,
        allow_historical=selected['mode']==HISTORICAL_RECHECK_MODE)['result']
    summary=replay.get('summary',replay)
    original=native.get('summary',native)
    require(cursor==len(pages) and summary['status']=='COMPLETE' and original['status']=='COMPLETE'
            and digest(replay['rows'])==digest(native['rows']),'SOURCE_REPLAY')
    replay_pages=replay['raw_responses'] if provider=='toss' else replay['raw_pages']
    require(digest(replay_pages)==digest(pages),'SOURCE_REPLAY')
    if provider=='toss':
        # Native rows are preserved separately from the collector's observations.
        rows=[row for page in pages for row in page['data']['result']['transactions']]
        return [r for r in rows if r['settlementDate']==cash_day]
    return [r for r in replay['rows'] if r['tr_date']==cash_day.replace('-','')]


def load_day(provider,cash_day,account,*,now=None,state_root=STATE_ROOT,evidence_root=EVIDENCE_ROOT):
    require(provider in {'meritz','toss'},'PROVIDER');day(cash_day);pin(account['account_scope_sha256'])
    now=now or datetime.now(timezone.utc)
    require(now.utcoffset() is not None,'SOURCE_CLOCK');now=now.astimezone(KST)
    require(cash_day<now.date().isoformat(),'CLOSED_DAY_REQUIRED')
    root=state._root(Path(state_root),private=True)
    seed_raw=state._read_bound(root/'seed.json',limit=state._MAX_SEED);seed=state._hash(seed_raw)
    credential,requests=state._load_seed(root/'seed.json',seed,root)
    scopes={r['scope']['resource']:r['scope'] for r in requests}
    wanted={provider+'.fx'}|({'meritz.transactions'} if provider=='meritz' else set())
    require(all(scopes[name]['account_scope_sha256']==account['account_scope_sha256'] for name in wanted),'SOURCE_ACCOUNT')
    _,publication,current=load_published(state_root=root)
    require(current and publication is not None,'PUBLICATION_REQUIRED')
    initial=pointer=state._read_pointer(root)
    require(initial is not None and publication['collection_pointer_sha256']==state._hash(initial),'PUBLICATION_STALE')
    cells={c['resource']:c for c in publication['merged']['days'] if c['day']==cash_day and c['resource'] in wanted}
    require(set(cells)==wanted and all(c['selected'] is not None and c['latest_attempt']['status']=='COMPLETE'
        and c['selected']['evidence_ref']==c['latest_attempt']['evidence_ref'] for c in cells.values()),'DAY_INCOMPLETE')
    cutoff=now.date()-timedelta(days=now.time().replace(tzinfo=None)<datetime.strptime('10:35','%H:%M').time())
    published=_instant(publication['published_at'])
    require(published<=now and published.astimezone(KST).date()>=cutoff,'PUBLICATION_STALE')
    found={};seen=set();newer=now
    for _ in range(MAX_RUNS):
        if pointer is None:break
        meta=state._parse_pointer(pointer,seed);name=meta['run_folder']
        require(name not in seen,'SOURCE_CHAIN');seen.add(name)
        result,pointer,files=state._bundle(Path(evidence_root)/name,evidence_root,meta['manifest_sha256'],seed)
        finished=_instant(result['finished_at']);planned=_instant(result['plan']['planned_at'])
        require(planned<=finished<=newer,'SOURCE_CLOCK');newer=finished
        state._same_scopes(requests,state._requests(result['next_requests']))
        for resource,observed,raw,window,evidence in _run_windows(result,files,name,scopes,finished):
            if resource not in wanted or resource in found or not window['from_day']<=cash_day<=window['to_day']:continue
            require(observed['status']=='COMPLETE','DAY_INCOMPLETE')
            selected=cells[resource]['selected']
            require(meta['manifest_sha256']==selected['manifest_sha256'] and evidence==selected['evidence_ref'],'PUBLISHED_SOURCE_CHANGED')
            found[resource]=replay_rows(resource,raw,window,cash_day=cash_day,credential_pin=credential,planned=planned,finished=finished)
        if set(found)==wanted:break
    require(set(found)==wanted and state._read_pointer(root)==initial,'SOURCE_RECONFIRMATION_REQUIRED')
    args={'account_uuid':account['account_uuid'],'account_scope_sha256':account['account_scope_sha256'],'cash_day':cash_day}
    value=(meritz_day(found['meritz.fx'],found['meritz.transactions'],**args) if provider=='meritz'
        else toss_day(found['toss.fx'],**args))
    proof=digest({'collection':state._hash(initial),'published':publication['collection_pointer_sha256'],
        'day':cash_day,'provider':provider,'sources':{r:cells[r]['selected'] for r in sorted(wanted)}})
    return value,proof,published_projection(provider,cash_day,cells)
