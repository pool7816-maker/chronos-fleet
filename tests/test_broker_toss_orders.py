from copy import deepcopy
from datetime import datetime,timezone

import pytest

import broker_toss_orders as orders
from run_broker_collection import account_scope_pin


def row(ident,*,status='FILLED',settlement='2026-11-12'):
    return {'orderId':ident,'symbol':'TEST','side':'BUY','orderType':'LIMIT','timeInForce':'GTC',
            'status':status,'quantity':'2','currency':'USD','orderedAt':'2026-07-01T12:00:00+09:00',
            'execution':{'filledQuantity':'1','averageFilledPrice':'10','filledAmount':'10',
                         'commission':'0','tax':'0','filledAt':'2026-11-11T11:00:00+09:00','settlementDate':settlement}}


def feed(*,moving=False):
    requests=[]
    def call(path,params,*,headers):
        assert path=='/api/v1/orders' and headers=={'X-Tossinvest-Account':'24'}
        assert 'from' not in params and 'to' not in params
        requests.append(params.copy())
        item=row('open' if params['status']=='OPEN' or moving else 'closed',status='PARTIAL_FILLED' if params['status']=='OPEN' else 'FILLED')
        return {'data':{'result':{'orders':[item],'hasNext':False,'nextCursor':None}},'headers':{},
                'http_status':200,'read_at':'2026-11-11T12:00:00+00:00'}
    return call,requests


def test_older_gtc_and_unsettled_fills_are_reachable_without_settlement_history():
    call,requests=feed();value=orders.collect(call,'24')
    assert value['summary']['status']=='COMPLETE' and len(value['rows'])==2 and len(requests)==2
    scope={'account_scope_sha256':account_scope_pin('toss','a'*64,account_seq='24')}
    projected=orders.project(value,scope,'a'*64,finished=datetime(2026,11,11,12,1,tzinfo=timezone.utc),source_pin='b'*64)
    assert all(r['settlement_day']=='2026-11-12' and r['provisional'] for r in projected)
    assert len({r['evidence_ref'] for r in projected})==2


def test_moving_order_or_changed_raw_source_never_claims_complete():
    call,_=feed(moving=True)
    assert orders.collect(call,'24')['summary']['status']=='PARTIAL'
    call,_=feed();value=orders.collect(call,'24');value['rows'][0]['order']['quantity']='999'
    scope={'account_scope_sha256':account_scope_pin('toss','a'*64,account_seq='24')}
    with pytest.raises(ValueError,match='SOURCE'):
        orders.project(value,scope,'a'*64,finished=datetime(2026,11,11,12,1,tzinfo=timezone.utc),source_pin='b'*64)
