"""Replay committed native FX pages; preserve page, account and clock guards."""
from copy import deepcopy
from datetime import datetime,timezone

import pytest

import broker_fx_source as source
from broker_collection_sources import fetch_window
from run_broker_collection import account_scope_pin
from tests.test_broker_collection_sources import _window,_Feed,_toss,_meritz
from tests.test_broker_fx_cash import toss_rows,meritz_rows,DAY,ACCOUNT

PLANNED=datetime(2026,11,6,0,tzinfo=timezone.utc)
FINISHED=datetime(2026,11,6,1,tzinfo=timezone.utc)
CREDENTIAL='d'*64


def native(resource):
    window={**_window(resource),'from_day':DAY,'to_day':DAY}
    if resource.startswith('toss'):
        window['scope']['account_scope_sha256']=account_scope_pin('toss',CREDENTIAL,account_seq='24')
        feed=_Feed(_toss(toss_rows(),read_at='2026-11-06T00:30:00Z'))
    else:
        rows,cash=meritz_rows()
        feed=_Feed(_meritz(rows if resource.endswith('.fx') else cash))
        # The Meritz fixture defaults to November 8, outside this run.
        original=feed.__call__
        def invoke(*a,**k):
            value=original(*a,**k);value['read_at']='2026-11-06T00:30:00Z';return value
        feed=invoke
    result=fetch_window(window,call=feed,account_seq='24' if resource.startswith('toss') else None)['result']
    return window,result


@pytest.mark.parametrize('resource',['toss.fx','meritz.fx','meritz.transactions'])
def test_native_replay_revalidates_full_pages_without_provider_network(resource):
    window,result=native(resource)
    actual=source.replay_rows(resource,result,window,cash_day=DAY,credential_pin=CREDENTIAL,planned=PLANNED,finished=FINISHED)
    expected=toss_rows() if resource.startswith('toss') else meritz_rows()[0 if resource.endswith('.fx') else 1]
    assert actual==expected


@pytest.mark.parametrize('change',['account','params','rows','clock','missing-page','extra-page'])
def test_toss_changed_scope_pagination_body_or_clock_is_rejected(change):
    window,result=native('toss.fx')
    if change=='account':result['private_scope']['account_seq']='25'
    elif change=='params':result['raw_responses'][0]['params']['fromDate']='2026-11-04'
    elif change=='rows':result['rows']=[]
    elif change=='clock':result['raw_responses'][0]['read_at']='2026-11-05T00:00:00Z'
    elif change=='missing-page':result['raw_responses']=[]
    else:result['raw_responses']*=2
    with pytest.raises((ValueError,KeyError)):
        source.replay_rows('toss.fx',result,window,cash_day=DAY,credential_pin=CREDENTIAL,planned=PLANNED,finished=FINISHED)


def test_projection_ignores_transport_refs_but_detects_money_fee_and_cancellation_changes():
    cells={'toss.fx':{'selected':{'rows':[{'net_amount':'200','commission':'0.1','state':'SETTLED','evidence_ref':'old'}]},
        'latest_attempt':{'status':'COMPLETE'}}}
    pin=source.published_projection('toss',DAY,cells)
    cells['toss.fx']['selected']['rows'][0]['evidence_ref']='new'
    assert source.published_projection('toss',DAY,cells)==pin
    for key,value in [('net_amount','201'),('commission','0.2'),('state','CANCELLED')]:
        changed=deepcopy(cells);changed['toss.fx']['selected']['rows'][0][key]=value
        assert source.published_projection('toss',DAY,changed)!=pin
    cells['toss.fx']['latest_attempt']['status']='PARTIAL'
    with pytest.raises(ValueError):source.published_projection('toss',DAY,cells)
