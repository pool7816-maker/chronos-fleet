"""Pure native FX cash projections; never infer pairs, balances or stock FX cost."""
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import re
import uuid

from research_observations import digest
from record_taxonomy import BROKER_PROVIDERS

CONTRACT = 'chronos.broker_fx_cash_day.v1'
COMMANDS = frozenset({'BROKER_FX_DAY_IMPORT', 'BROKER_FX_DAY_REVISE'})
PROVIDERS = BROKER_PROVIDERS
LEG_KEYS = {'currency','direction','amount','gross_amount','commission','tax',
            'reported_fx_rate','source_reference','pair_reference','basis'}
SOURCE_KEYS = {'contract','provider','account_uuid','account_scope_sha256','cash_day','kind','pairing_basis','legs'}
MAX_LEGS = 256


def require(value, code):
    if not value:raise ValueError('BROKER_FX_' + code)


def number(value, *, nullable=False):
    if value is None and nullable:return None
    try:
        require(type(value) in (str,int,Decimal) and len(str(value)) <= 40, 'AMOUNT')
        amount = Decimal(str(value))
        require(amount.is_finite() and Decimal(0) <= amount <= Decimal('1000000000000000')
                and amount.as_tuple().exponent >= -12, 'AMOUNT')
        text = format(amount, 'f')
        return text.rstrip('0').rstrip('.') if '.' in text else text
    except (InvalidOperation, TypeError, OverflowError):raise ValueError('BROKER_FX_AMOUNT') from None


def day(value):
    require(isinstance(value,str) and len(value)==10 and date.fromisoformat(value).isoformat()==value,'DAY')
    return value


def pin(value):
    require(isinstance(value,str) and re.fullmatch('[0-9a-f]{64}',value),'PIN')
    return value


def account(value):
    require(isinstance(value,str) and str(uuid.UUID(value))==value,'ACCOUNT')
    return value


def _base(provider, account_uuid, scope, cash_day, legs):
    value={'contract':CONTRACT,'provider':provider,'account_uuid':account(account_uuid),
        'account_scope_sha256':pin(scope),'cash_day':day(cash_day),'kind':'FX',
        'pairing_basis':'NATIVE_APPLICATION_AND_CASH' if provider=='meritz' else 'UNPAIRED_SETTLED_CURRENCY_ROWS',
        'legs':sorted(legs,key=digest)}
    validate(value)
    return value


def validate(value):
    require(type(value) is dict and set(value)==SOURCE_KEYS and value['contract']==CONTRACT
            and value['provider'] in PROVIDERS and value['kind']=='FX','SOURCE')
    account(value['account_uuid']);pin(value['account_scope_sha256']);day(value['cash_day'])
    expected='NATIVE_APPLICATION_AND_CASH' if value['provider']=='meritz' else 'UNPAIRED_SETTLED_CURRENCY_ROWS'
    require(value['pairing_basis']==expected and type(value['legs']) is list
            and 1<=len(value['legs'])<=MAX_LEGS and value['legs']==sorted(value['legs'],key=digest),'LEGS')
    pairs={}
    for leg in value['legs']:
        require(type(leg) is dict and set(leg)==LEG_KEYS and leg['currency'] in {'KRW','USD'}
                and leg['direction'] in {'IN','OUT'},'LEG')
        for field in ('amount','gross_amount','commission','tax','reported_fx_rate'):
            require(number(leg[field],nullable=field!='amount')==leg[field],'AMOUNT_CANONICAL')
        require(Decimal(leg['amount'])>0,'POSITIVE_MOVEMENT_REQUIRED')
        pin(leg['source_reference'])
        if value['provider']=='meritz':
            pin(leg['pair_reference']);pairs.setdefault(leg['pair_reference'],[]).append(leg)
            require(leg['basis']=='MERITZ_EXCHANGE_AND_POSTED_CASH','BASIS')
        else:
            require(leg['pair_reference'] is None and leg['basis']=='TOSS_REPORTED_SETTLED_NET','BASIS')
    require({leg['currency'] for leg in value['legs']}=={'KRW','USD'}
            and {leg['direction'] for leg in value['legs']}=={'IN','OUT'},'TWO_CURRENCIES_REQUIRED')
    for legs in pairs.values():
        require(len(legs)==2 and {x['currency'] for x in legs}=={'KRW','USD'}
                and {x['direction'] for x in legs}=={'IN','OUT'},'APPLICATION_PAIR')


def totals(value):
    validate(value)
    result={currency:{'in':'0','out':'0','net':'0'} for currency in ('KRW','USD')}
    for currency in result:
        incoming=sum((Decimal(x['amount']) for x in value['legs'] if x['currency']==currency and x['direction']=='IN'),Decimal(0))
        outgoing=sum((Decimal(x['amount']) for x in value['legs'] if x['currency']==currency and x['direction']=='OUT'),Decimal(0))
        net=incoming-outgoing
        result[currency]={'in':number(incoming),'out':number(outgoing),
            'net':('-' if net<0 else '')+number(abs(net))}
    return result


def toss_day(rows, *, account_uuid, account_scope_sha256, cash_day):
    """Use reported settled net amounts; provider has no conversion-pair ID."""
    from broker_toss_readonly import _transaction
    day(cash_day);legs=[]
    for row in rows:
        _transaction(row)
        if row['transactionType'] not in {'EXCHANGE_IN','EXCHANGE_OUT'} or row['settlementDate']!=cash_day:continue
        require(row['settled'] is True and row['isCancellation'] is False,'CANCELLATION_OR_UNSETTLED')
        require(all(row[k] is None for k in ('symbol','assetClass','isinCode','quantity','filledPrice')),'FX_INSTRUMENT')
        currency=row['currency'];require(currency in {'KRW','USD'},'CURRENCY')
        require(row['marketCountry']=={'KRW':'KR','USD':'US'}[currency],'CURRENCY')
        projection={k:row[k] for k in ('transactionType','currency','settlementDate','settled','isCancellation','transactionTime')}
        for key in ('amount','netAmount','commission','tax','exchangeRate'):
            projection[key]=number(row[key],nullable=key in ('amount','exchangeRate'))
        require(currency!='KRW' or projection['exchangeRate'] is None,'RATE')
        if row['transactionTime'] is not None:
            stamp=datetime.fromisoformat(row['transactionTime'].replace('Z','+00:00'))
            require(stamp.utcoffset() is not None,'CLOCK')
            projection['transactionTime']=stamp.astimezone(timezone.utc).isoformat()
        legs.append({'currency':currency,'direction':'IN' if row['transactionType']=='EXCHANGE_IN' else 'OUT',
            'amount':projection['netAmount'],'gross_amount':projection['amount'],
            'commission':projection['commission'],'tax':projection['tax'],'reported_fx_rate':projection['exchangeRate'],
            'source_reference':digest(projection),'pair_reference':None,'basis':'TOSS_REPORTED_SETTLED_NET'})
    if not legs:return None
    return _base('toss',account_uuid,account_scope_sha256,cash_day,legs)


def meritz_day(exchanges, transactions, *, account_uuid, account_scope_sha256, cash_day):
    """Require an atomic reported exchange and an independent posted cash match."""
    from broker_meritz_fx_history import _observe
    from broker_meritz_history import _transaction
    target=date.fromisoformat(day(cash_day));legs=[];references=set();used_cash=set()
    for row in transactions:_transaction(row,target,target)
    for row in exchanges:
        observed=_observe(row,target,target)
        require(observed['processing_state']=='BROKER_REPORTED_EXCHANGE','CANCELLATION_OR_UNCONFIRMED')
        require(row['crcd']=='USD' and int(row['aplt_srno'])>0,'APPLICATION_ID')
        reference=(row['aplt_date'],row['aplt_hour'],int(row['aplt_srno']))
        require(reference not in references,'APPLICATION_ID_NOT_UNIQUE');references.add(reference)
        buy=row['mnec_clcd']=='1'
        label='환전외화매수(자체)' if buy else '환전외화매도(자체)'
        foreign,krw=(number(row[k]) for k in ('frcr_tr_amt','tr_amt'))
        candidates=[(i,cash) for i,cash in enumerate(transactions)
            # This native entry reports the KRW side of the conversion. USD
            # direction comes from the currency-bound exchange record.
            if cash['smcd_name']==label and cash['cncl_yn']=='N' and cash['io_cls_code']==('2' if buy else '1')
            and number(cash.get('frcr_tr_amt'))==foreign and number(cash.get('tr_amt'))==krw]
        require(len(candidates)==1,'CASH_MATCH_NOT_UNIQUE')
        index,cash=candidates[0];require(index not in used_cash,'CASH_MATCH_REUSED');used_cash.add(index)
        pair=digest({'day':cash_day,'application':reference})
        evidence=digest({'application':reference,'day':cash_day,'foreign_amount':foreign,'krw_amount':krw,
            'applied_rate':number(row['aply_exrt']),'cash_kind':cash['smcd'],'cash_flow':cash['io_cls_code']})
        for currency,amount,direction in [('USD',foreign,'IN' if buy else 'OUT'),('KRW',krw,'OUT' if buy else 'IN')]:
            legs.append({'currency':currency,'direction':direction,'amount':amount,'gross_amount':None,
                'commission':None,'tax':None,'reported_fx_rate':number(row['aply_exrt']),
                'source_reference':digest([evidence,currency]),'pair_reference':pair,'basis':'MERITZ_EXCHANGE_AND_POSTED_CASH'})
    if not legs:return None
    return _base('meritz',account_uuid,account_scope_sha256,cash_day,legs)
