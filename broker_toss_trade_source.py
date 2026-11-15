"""Replay protected closed-day transactions and the newest complete order list."""
from datetime import datetime,timedelta,timezone
from pathlib import Path

import broker_collection_state as state
from broker_collection_plan import KST
from broker_collection_review import _run_windows,_instant
from broker_collection_sources import PARTITION_CONTRACT
from broker_service_storage import STATE_ROOT,EVIDENCE_ROOT
from broker_monitor import _DUE
from broker_toss_dividend_source import _segment_rows
from broker_toss_orders import project as verify_orders
from platform_api_core import digest


def load_day(day,*,now=None,state_root=STATE_ROOT,evidence_root=EVIDENCE_ROOT):
    from datetime import date
    now=(now or datetime.now(timezone.utc)).astimezone(KST)
    target=date.fromisoformat(day)
    if target.isoformat()!=day or target>=now.date():raise ValueError('TOSS_TRADE_CLOSED_DAY_REQUIRED')
    root=state._root(state_root,private=True)
    seed=state._read_bound(root/'seed.json',limit=state._MAX_SEED);seed_pin=state._hash(seed)
    credential,requests=state._load_seed(root/'seed.json',seed_pin,root)
    scopes={r['scope']['resource']:r['scope'] for r in requests}
    scope=scopes['toss.transactions']
    from run_broker_collection import source_scope_pin
    if scope['source_sha256']!=source_scope_pin('toss.transactions'):raise ValueError('TOSS_TRADE_SCOPE')
    head=pointer_raw=state._read_pointer(root);seen=set();orders=None;transactions=None;pins=[]
    required_run=now.date()-timedelta(days=now.time()<_DUE)
    newer=now
    for index in range(8):
        if pointer_raw is None:break
        pointer=state._parse_pointer(pointer_raw,seed_pin);folder=pointer['run_folder']
        if folder in seen:raise ValueError('TOSS_TRADE_CHAIN')
        seen.add(folder)
        result,pointer_raw,files=state._bundle(Path(evidence_root)/folder,evidence_root,pointer['manifest_sha256'],seed_pin)
        planned,finished=_instant(result['plan']['planned_at']),_instant(result['finished_at'])
        if not planned<=finished<=newer:raise ValueError('TOSS_TRADE_CLOCK')
        newer=finished
        if index==0:
            if finished.date()<required_run:raise ValueError('TOSS_TRADE_STALE')
            latest=state._requests(result['next_requests']);state._same_scopes(requests,latest)
            cp=next(r['checkpoint'] for r in latest if r['scope']==scope)
            if cp is None or cp['last_covered_day'] is None or cp['last_covered_day']<day:
                raise ValueError('TOSS_TRADE_COVERAGE')
        for resource,observed,raw,window,pin in _run_windows(result,files,folder,scopes,finished):
            if resource!='toss.transactions':continue
            if orders is None:
                if observed['status']!='COMPLETE':raise ValueError('TOSS_TRADE_LATEST_INCOMPLETE')
                native=raw.get('intraday',{}).get('orders')
                if native is None:raise ValueError('TOSS_TRADE_ORDERS_NOT_COLLECTED')
                verify_orders(native,scope,credential,finished=finished,source_pin=pin)
                orders=[entry['order'] for entry in native['rows']]
                pins.append(pin)
            if transactions is not None or not window['from_day']<=day<=window['to_day']:continue
            if observed['status']!='COMPLETE':raise ValueError('TOSS_TRADE_LATEST_INCOMPLETE')
            segments=raw['segments'] if raw.get('contract')==PARTITION_CONTRACT else [
                {'from_day':window['from_day'],'to_day':window['to_day'],'result':raw}]
            parts=[p for p in segments if p['from_day']<=day<=p['to_day']]
            if len(parts)!=1:raise ValueError('TOSS_TRADE_PARTITION')
            selected=parts[0]
            all_rows=_segment_rows(selected['result'],scope,credential,date.fromisoformat(selected['from_day']),
                date.fromisoformat(selected['to_day']),target,planned,_instant(observed['stored_at']))
            transactions=[row for row in all_rows if row['settlementDate']==day]
            pins.append(pin)
        if orders is not None and transactions is not None:break
    if orders is None or transactions is None:raise ValueError('TOSS_TRADE_RECONFIRMATION_REQUIRED')
    if state._read_pointer(root)!=head or state._read_bound(root/'seed.json',limit=state._MAX_SEED)!=seed:
        raise ValueError('TOSS_TRADE_SOURCE_CHANGED')
    return {'day':day,'transactions':transactions,'orders':orders,'account_scope_sha256':scope['account_scope_sha256'],
        'collection_pointer_sha256':state._hash(head),'source_sha256':digest(pins),'read_only':True}
