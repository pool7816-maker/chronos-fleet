"""Synthetic settlement evidence, atomic accounting, source races and replay."""
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
import uuid

import pytest

import broker_toss_settlement as source
import broker_trade_import as importer
import platform_api_core as core
import platform_broker_toss_trades as broker
import platform_commands as commands
from platform_portfolio_commands import preview
from database import kst_today
from tests.test_platform_api import OWNER,token

ACCOUNT='055e1eb7-d3bb-40d1-9235-22664a84fd26'
REVIEW='6b579baa-e15c-4e17-82b8-30b7281a7238'


def inputs(day='2026-01-07',quantity='2',side='BUY'):
    prior=(__import__('datetime').date.fromisoformat(day)-timedelta(days=1)).isoformat()
    gross=str(int(quantity)*10)
    tx={'transactionType':side,'marketCountry':'US','currency':'USD','symbol':'QQQ','assetClass':'STOCK',
        'isinCode':None,'quantity':quantity,'filledPrice':None,'amount':gross,'commission':'0.5','tax':'0',
        'netAmount':str(int(gross)+(0.5 if side=='BUY' else -0.5)),'exchangeRate':None,
        'settlementDate':day,'settled':True,'transactionTime':None,'isCancellation':False}
    order={'orderId':'stable-order-1','symbol':'QQQ','side':side,'currency':'USD','orderType':'LIMIT',
        'timeInForce':'GTC','status':'FILLED','quantity':quantity,'orderedAt':prior+'T15:00:00Z',
        'execution':{'filledQuantity':quantity,'averageFilledPrice':'10','filledAmount':gross,
            'commission':'0.5','tax':'0','filledAt':prior+'T16:00:00Z','settlementDate':day}}
    return tx,order


def matched(tx,order):
    return source.match([tx],[order],account_uuid=ACCOUNT,account_scope_sha256='a'*64,
        settlement_day=tx['settlementDate'],today=kst_today().isoformat())


@pytest.mark.parametrize('side',['BUY','SELL'])
def test_actual_settled_cash_costs_and_execution_day_preserved(side):
    tx,order=inputs(side=side);result=matched(tx,order)
    assert len(result['facts'])==1 and not result['held']
    fact=result['facts'][0]
    assert fact['event_key']=='TOSS_ORDER:stable-order-1' and fact['fees_usd']=='0.5'
    assert fact['trade_day']=='2026-01-06' and fact['settlement_day']=='2026-01-07'
    assert fact['amount_krw'] is None and fact['krw_basis']=='UNVERIFIED'


@pytest.mark.parametrize('change',[{'settled':False},{'isCancellation':True},{'netAmount':'20'},
    {'commission':'1'},{'quantity':'3'},{'currency':'KRW'},{'filledPrice':'11'}])
def test_incomplete_cancelled_or_inconsistent_settlements_are_held(change):
    tx,order=inputs();tx.update(change)
    assert not matched(tx,order)['facts'] and matched(tx,order)['held']


def test_order_ambiguity_does_not_deduplicate_and_cancelled_remainder_is_not_void():
    tx,order=inputs();other={**order,'orderId':'different-order'}
    result=source.match([tx],[order,other],account_uuid=ACCOUNT,account_scope_sha256='a'*64,
        settlement_day=tx['settlementDate'],today=kst_today().isoformat())
    assert not result['facts'] and result['held']
    order['status']='CANCELED'
    assert matched(tx,order)['facts'][0]['operation']=='BROKER_TOSS_TRADE_IMPORT'
    order['status']='PARTIAL_FILLED'
    assert not matched(tx,order)['facts']


def test_last_fill_timestamp_cannot_move_all_older_gtc_fills_to_one_day():
    tx,order=inputs()
    order['orderedAt']='2026-01-02T15:00:00Z'
    result=matched(tx,order)
    assert not result['facts'] and result['held']


@pytest.fixture
def reviewed(temp_db,monkeypatch):
    day=(kst_today()-timedelta(days=3)).isoformat()
    tx,order=inputs(day)
    value={'fact':matched(tx,order)['facts'][0],'pin':'b'*64}
    monkeypatch.setattr(broker,'_load',lambda ident:(deepcopy(value['fact']),value['pin'],'c'*64))
    monkeypatch.setattr('analyzers.mutation_sync.synchronize_portfolio_dependents',lambda *a,**k:{'status':'partial'})
    return value


def envelope(operation='BROKER_TOSS_TRADE_IMPORT'):
    draft={'command':operation,'target':{'kind':'NEW'},'expected_state_token':token(),
        'expected_target_sha256':None,'body':{'review_id':REVIEW,'reason':'실제 결제·주문 대조'}}
    first=preview(draft)
    draft['body']['expected_review_sha256']=first['after']['review_sha256']
    return {**draft,'contract_version':1,'request_id':str(uuid.uuid4()),'confirmed':True}


def execute(value):
    return commands.execute(OWNER,value,writes_enabled=True,new_record_guard=lambda _:{'fixture':True})


def test_receipt_linked_fees_retry_revision_and_void_leave_one_active_version(temp_db,reviewed,monkeypatch):
    request=envelope();first=execute(request)
    assert temp_db.count('trades')==2
    from broker_native_costs import enrich,economic_price
    with temp_db.conn() as con:
        asset=con.execute("SELECT id,date,ticker,action,quantity,price FROM trades WHERE ticker='QQQ'").fetchone()
        row=enrich(con,[dict(zip(('id','date','ticker','action','quantity','price'),asset))])[0]
        assert economic_price(row)==10.25
        assert con.execute("SELECT quantity FROM trades WHERE ticker='CASH'").fetchone()==(20.5,)
    saved=broker._load
    monkeypatch.setattr(broker,'_load',lambda _:(_ for _ in ()).throw(AssertionError('no source read for committed retry')))
    assert execute(request)['receipt']==first['receipt']
    monkeypatch.setattr(broker,'_load',saved)
    reviewed['fact'].update(quantity='3',gross_usd='30',net_cash_usd='30.5')
    execute(envelope('BROKER_TOSS_TRADE_REVISE'))
    with temp_db.conn() as con:
        assert importer.head(con,ACCOUNT,reviewed['fact']['event_key'],provider='toss')['revision']==2
    reviewed['fact']['operation']='BROKER_TOSS_TRADE_VOID'
    execute(envelope('BROKER_TOSS_TRADE_VOID'))
    assert temp_db.count('trades')==0 and temp_db.count('broker_toss_trade_version')==3
    assert temp_db.count('platform_command_receipt')==3


def test_source_race_rolls_back_receipt_rows_and_links(temp_db,reviewed,monkeypatch):
    request=envelope()
    monkeypatch.setattr(broker,'require_current',lambda _:(_ for _ in ()).throw(ValueError('changed')))
    with pytest.raises(core.APIError):execute(request)
    assert temp_db.count('trades')==temp_db.count('platform_command_receipt')==temp_db.count('broker_toss_trade_version')==0


def test_background_writer_only_imports_and_honors_backup_gate(temp_db,reviewed,tmp_path,monkeypatch):
    from broker_toss_trade_worker import post_verified_initials
    path=tmp_path/'enrollment.json';path.touch()
    config={'account_uuid':ACCOUNT,'automatic_initial_records':True}
    monkeypatch.setattr(broker,'CONFIG',path)
    monkeypatch.setattr(broker,'read_enrollment',lambda:config)
    monkeypatch.setattr(broker,'load_reviews',lambda _:({REVIEW:(reviewed['fact'],reviewed['pin'])},0))
    monkeypatch.setattr('server_runtime.load',lambda:{'writes_enabled':True,'owner_login':OWNER})
    def denied(_):raise core.APIError('BACKUP_NOT_READY','fixture',503)
    monkeypatch.setattr('server_runtime.writer_gate',lambda _:SimpleNamespace(require_ready=denied))
    assert post_verified_initials()['status']=='ADMISSION_PENDING' and temp_db.count('trades')==0
    monkeypatch.setattr('server_runtime.writer_gate',lambda _:SimpleNamespace(require_ready=lambda _:{'ready':True}))
    assert post_verified_initials()['stored']==1
    assert post_verified_initials()['already_recorded']==1
    reviewed['fact'].update(quantity='3',gross_usd='30',net_cash_usd='30.5')
    result=post_verified_initials()
    assert result['needs_review']==1 and result['stored']==0
    assert temp_db.count('trades')==2


def test_old_recorded_day_compares_published_economics_and_never_masks_deletion_or_failure(temp_db,reviewed,monkeypatch):
    from broker_history_projection import project_toss
    day=(kst_today()-timedelta(days=20)).isoformat()
    tx,order=inputs(day);reviewed['fact']=matched(tx,order)['facts'][0]
    execute(envelope())
    rows=project_toss([tx],[],source_pin='d'*64)
    cell={'resource':'toss.transactions','day':day,'selected':{'rows':rows},'latest_attempt':{'status':'COMPLETE'}}
    monkeypatch.setattr('broker_rollforward_store.load_published',lambda:({}, {'merged':{'days':[cell]}},True))
    monkeypatch.setattr('broker_toss_trade_source.load_day',lambda _:(_ for _ in ()).throw(AssertionError('no unbounded old source replay')))
    config={'account_uuid':ACCOUNT,'account_scope_sha256':'a'*64,'first_day':day}
    assert broker.load_reviews(config)==({},0)
    cell['latest_attempt']['status']='PARTIAL'
    assert broker.load_reviews(config)==({},1)
    cell['latest_attempt']['status']='COMPLETE';cell['selected']['rows']=[]
    assert broker.load_reviews(config)==({},1)


def test_toss_review_catalog_is_owner_only_and_read_only(monkeypatch):
    import json
    from platform_api import AccessPolicy,create_app
    from tests.test_platform_api import ORIGIN,asgi
    calls=[]
    monkeypatch.setattr(broker,'list_reviews',lambda:calls.append(True) or {'items':[]})
    app=create_app(AccessPolicy(OWNER,ORIGIN))
    assert asgi(app,'/api/v1/broker-toss-trade-reviews',headers=[])[0]==401 and not calls
    status,headers,raw=asgi(app,'/api/v1/broker-toss-trade-reviews')
    assert status==200 and json.loads(raw)=={'items':[]} and headers[b'cache-control']==b'no-store'
