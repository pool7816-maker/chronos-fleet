"""Replay real collector wrappers in disposable archives; never use live APIs."""
from copy import deepcopy
import pytest
from tests.test_broker_toss_dividend_source import archive,_commit,_FIRST,_DAY
from tests.test_broker_toss_trades import inputs
from broker_toss_orders import collect
from broker_toss_trade_source import load_day


def wrapper(at,order):
    def call(path,params,*,headers):
        return {'data':{'result':{'orders':[order] if params['status']=='CLOSED' else [],
            'hasNext':False,'nextCursor':None}},'headers':{},'http_status':200,'read_at':at.isoformat()}
    return collect(call,'24')


def test_closed_transaction_and_current_order_pages_replay_together(archive):
    tx,order=inputs(_DAY)
    _commit(archive,'complete',_FIRST,[[tx]],mutate=lambda reply:reply['result'].update(
        intraday={'orders':wrapper(_FIRST,order)}))
    root,evidence,_,_=archive
    result=load_day(_DAY,now=_FIRST,state_root=root,evidence_root=evidence)
    assert result['transactions']==[tx] and result['orders']==[order] and result['read_only']


def test_incomplete_new_order_list_never_falls_back_to_an_older_success(archive):
    tx,order=inputs(_DAY)
    def attach(reply):
        native=wrapper(_FIRST,order);native['summary']['status']='PARTIAL'
        reply['result']['intraday']={'orders':native}
    _commit(archive,'incomplete',_FIRST,[[tx]],mutate=attach)
    root,evidence,_,_=archive
    with pytest.raises(ValueError,match='INCOMPLETE'):
        load_day(_DAY,now=_FIRST,state_root=root,evidence_root=evidence)
