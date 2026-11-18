"""Native FX amounts, missing pairs and cancellation boundaries."""
from copy import deepcopy

import pytest

import broker_fx_cash as fx
from tests.test_broker_meritz_fx_history import exchange
from tests.test_broker_meritz_history import transaction
from tests.test_broker_toss_trades import inputs

ACCOUNT='055e1eb7-d3bb-40d1-9235-22664a84fd26'
DAY='2026-11-05'


def meritz_rows(*, sell=False):
    return [exchange(mnec_clcd='2' if sell else '1')], [transaction(
        smcd='007510',smcd_name='환전외화매도(자체)' if sell else '환전외화매수(자체)',
        io_cls_code='1' if sell else '2',frcr_tr_amt='200',tr_amt=275068)]


def toss_rows(day=DAY):
    base=inputs(day)[0]
    base.update(symbol=None,assetClass=None,isinCode=None,quantity=None,filledPrice=None,
        transactionType='EXCHANGE_IN',amount='200.1',netAmount='200',commission='0.07',
        tax='0',exchangeRate='1375.34',transactionTime=day+'T01:00:00Z')
    krw={**base,'transactionType':'EXCHANGE_OUT','currency':'KRW','marketCountry':'KR',
        'amount':'275068','netAmount':'275069','commission':'1','exchangeRate':None}
    return [base,krw]


def fact(provider='toss',day=DAY):
    args=dict(account_uuid=ACCOUNT,account_scope_sha256='a'*64,cash_day=day)
    if provider=='toss':return fx.toss_day(toss_rows(day),**args)
    rows,cash=meritz_rows()
    for row in rows+cash:row['tr_date']=day.replace('-','')
    return fx.meritz_day(rows,cash,**args)


@pytest.mark.parametrize('sell',[False,True])
def test_meritz_requires_both_native_amounts_and_preserves_reported_rate(sell):
    rows,cash=meritz_rows(sell=sell)
    result=fx.meritz_day(rows,cash,account_uuid=ACCOUNT,account_scope_sha256='a'*64,cash_day=DAY)
    totals=fx.totals(result)
    assert totals['USD']['net']==('-200' if sell else '200')
    assert totals['KRW']['net']==('275068' if sell else '-275068')
    assert len({x['pair_reference'] for x in result['legs']})==1
    assert all(x['commission'] is None and x['tax'] is None for x in result['legs'])
    # Rounded native KRW, rather than a recomputed amount, remains authoritative.
    rows[0]['tr_amt']=275069;cash[0]['tr_amt']=275069
    changed=fx.meritz_day(rows,cash,account_uuid=ACCOUNT,account_scope_sha256='a'*64,cash_day=DAY)
    assert abs(int(fx.totals(changed)['KRW']['net']))==275069


@pytest.mark.parametrize('change',['cancel','missing','ambiguous','direction','amount','unconfirmed','duplicate'])
def test_meritz_unmatched_or_cancelled_conversion_is_held(change):
    rows,cash=meritz_rows()
    if change=='cancel':rows[0]['mnec_clcd']='3'
    elif change=='missing':cash=[]
    elif change=='ambiguous':cash*=2
    elif change=='direction':cash[0]['io_cls_code']='1'
    elif change=='amount':cash[0]['tr_amt']+=1
    elif change=='unconfirmed':rows[0]['rspn_cntt']='확인 대기'
    else:rows*=2
    with pytest.raises(ValueError):
        fx.meritz_day(rows,cash,account_uuid=ACCOUNT,account_scope_sha256='a'*64,cash_day=DAY)


def test_toss_uses_native_net_preserves_duplicate_multiplicity_and_never_pairs():
    result=fact()
    assert fx.totals(result)['USD']['net']=='200'
    assert fx.totals(result)['KRW']['net']=='-275069'
    assert all(x['pair_reference'] is None for x in result['legs'])
    twice=fx.toss_day(toss_rows()*2,account_uuid=ACCOUNT,account_scope_sha256='a'*64,cash_day=DAY)
    assert len(twice['legs'])==4 and fx.totals(twice)['USD']['net']=='400'
    assert result==fx.toss_day(list(reversed(toss_rows())),account_uuid=ACCOUNT,account_scope_sha256='a'*64,cash_day=DAY)


@pytest.mark.parametrize('change',[{'settled':False},{'isCancellation':True},{'currency':'EUR'},
        {'symbol':'QQQ'},{'netAmount':None},{'netAmount':'NaN'},{'netAmount':'0'}])
def test_toss_partial_or_cancelled_day_cannot_be_posted(change):
    rows=toss_rows();rows[0].update(change)
    with pytest.raises(ValueError):
        fx.toss_day(rows,account_uuid=ACCOUNT,account_scope_sha256='a'*64,cash_day=DAY)


def test_one_sided_day_and_float_amounts_are_rejected():
    with pytest.raises(ValueError):
        fx.toss_day(toss_rows()[:1],account_uuid=ACCOUNT,account_scope_sha256='a'*64,cash_day=DAY)
    for value in (True,0.1,'-1','Infinity','0.0000000000001'):
        with pytest.raises(ValueError):fx.number(value)
    assert fx.number('200.000')=='200'


def test_empty_day_has_no_invented_zero_transaction():
    args=dict(account_uuid=ACCOUNT,account_scope_sha256='a'*64,cash_day=DAY)
    assert fx.toss_day([],**args) is None and fx.meritz_day([],[],**args) is None
