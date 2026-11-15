"""Match complete settled stock transactions to unique native Toss order IDs."""
from collections import Counter
from datetime import date,datetime
from decimal import Decimal,InvalidOperation
import re
import uuid
from zoneinfo import ZoneInfo

from platform_api_core import digest

CONTRACT='chronos.toss_settlement_review.v1'
COMMANDS=frozenset({'BROKER_TOSS_TRADE_IMPORT','BROKER_TOSS_TRADE_REVISE','BROKER_TOSS_TRADE_VOID'})


def decimal(value,*,zero=False):
    if type(value) not in (str,int) or not re.fullmatch(r'[0-9]{1,15}(?:\.[0-9]{1,12})?',str(value)):
        raise ValueError('TOSS_SETTLEMENT_NUMBER')
    n=Decimal(str(value))
    if n<0 or n==0 and not zero or n>Decimal('1000000000000'):
        raise ValueError('TOSS_SETTLEMENT_NUMBER')
    return n


def text(value):
    s=format(value,'f');return s.rstrip('0').rstrip('.') if '.' in s else s


def instant(value):
    v=datetime.fromisoformat(value.replace('Z','+00:00'))
    if v.utcoffset() is None:raise ValueError('TOSS_SETTLEMENT_CLOCK')
    return v


def transaction_projection(row):
    from broker_history_projection import project_toss
    value,=project_toss([row],[],source_pin='0'*64)
    return digest({k:v for k,v in value.items() if k!='evidence_ref'})


def _matches(tx,order):
    e=order['execution']
    return (order['side']==tx['transactionType'] and order['symbol']==tx['symbol'] and order['currency']=='USD'
        and e['settlementDate']==tx['settlementDate']
        and decimal(e['filledQuantity'])==decimal(tx['quantity'])
        and decimal(e['filledAmount'])==decimal(tx['amount'])
        and decimal(e['commission'],zero=True)==decimal(tx['commission'],zero=True)
        and decimal(e['tax'],zero=True)==decimal(tx['tax'],zero=True))


def match(transactions,orders,*,account_uuid,account_scope_sha256,settlement_day,today):
    """No guessed transaction IDs, netting, balance differences or cancellation inference."""
    if (str(uuid.UUID(account_uuid))!=account_uuid or not re.fullmatch('[0-9a-f]{64}',account_scope_sha256)
            or date.fromisoformat(settlement_day).isoformat()!=settlement_day
            or date.fromisoformat(settlement_day)>=date.fromisoformat(today)):
        raise ValueError('TOSS_SETTLEMENT_SCOPE')
    if len(transactions)>10000 or len(orders)>2000:raise ValueError('TOSS_SETTLEMENT_LIMIT')
    counts=Counter(digest(row) for row in transactions)
    order_ids=Counter(row['orderId'] for row in orders)
    facts,held=[],[]
    for row in transactions:
        if row['settlementDate']!=settlement_day or row['transactionType'] not in {'BUY','SELL'}:
            continue
        try:
            if (row['marketCountry'] not in {'US','USA'} or row['currency']!='USD'
                    or row['assetClass']!='STOCK' or row['settled'] is not True or row['isCancellation'] is not False
                    or not isinstance(row['symbol'],str) or not re.fullmatch(r'[A-Z][A-Z0-9.-]{0,11}',row['symbol'])
                    or row['symbol']=='CASH' or counts[digest(row)]!=1):
                raise ValueError('TOSS_SETTLEMENT_TRANSACTION_REVIEW')
            candidates=[]
            for order in orders:
                try:
                    if _matches(row,order):candidates.append(order)
                except (KeyError,ValueError,TypeError,InvalidOperation):
                    continue
            if len(candidates)!=1:raise ValueError('TOSS_SETTLEMENT_ORDER_AMBIGUOUS')
            order=candidates[0];ident=order['orderId'];execution=order['execution']
            if (order_ids[ident]!=1 or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}',ident)
                    or order['status'] not in {'FILLED','CANCELED','CANCELLED'}):
                raise ValueError('TOSS_SETTLEMENT_ORDER_REVIEW')
            quantity=decimal(row['quantity']);gross=decimal(row['amount'])
            price=decimal(execution['averageFilledPrice']);fees=decimal(row['commission'],zero=True)+decimal(row['tax'],zero=True)
            net=decimal(row['netAmount'])
            if (abs(quantity*price-gross)>Decimal('0.01')
                    or row['filledPrice'] is not None and abs(decimal(row['filledPrice'])-price)>Decimal('0.00000001')
                    or net!=gross+(fees if row['transactionType']=='BUY' else -fees)):
                raise ValueError('TOSS_SETTLEMENT_AMOUNT')
            traded=instant(execution['filledAt']);ordered=instant(order['orderedAt'])
            trade_day=traded.astimezone(ZoneInfo('America/New_York')).date().isoformat()
            order_day=ordered.astimezone(ZoneInfo('America/New_York')).date().isoformat()
            # The API exposes only the final fill time, not every fill. Same
            # local execution day bounds all fills; an older GTC can span days.
            if ordered>traded or order_day!=trade_day or not trade_day<=settlement_day:
                raise ValueError('TOSS_SETTLEMENT_DATE')
            facts.append({'account_uuid':account_uuid,'account_scope_sha256':account_scope_sha256,
                'event_key':'TOSS_ORDER:'+ident,'order_id':ident,'operation':'BROKER_TOSS_TRADE_IMPORT',
                'order_day':order_day,'trade_day':trade_day,'settlement_day':settlement_day,'ticker':row['symbol'],
                'action':row['transactionType'],'currency':'USD','quantity':text(quantity),'price':text(price),
                'gross_usd':text(gross),'fees_usd':text(fees),'net_cash_usd':text(net),'amount_krw':None,
                'krw_basis':'UNVERIFIED','settlement_basis':'BROKER_REPORTED_SETTLED_TRANSACTION_AND_ORDER',
                'transaction_sha256':digest(row),'transaction_projection_sha256':transaction_projection(row),
                'order_sha256':digest(order)})
        except (KeyError,ValueError,TypeError,AttributeError,InvalidOperation,OverflowError):
            held.append({'source_sha256':digest(row),'reason_code':'TOSS_SETTLEMENT_REVIEW_REQUIRED'})
    duplicates={v['event_key'] for v in facts if sum(f['event_key']==v['event_key'] for f in facts)>1}
    if duplicates:
        held.extend({'source_sha256':v['transaction_sha256'],'reason_code':'TOSS_SETTLEMENT_DUPLICATED_ORDER'} for v in facts if v['event_key'] in duplicates)
        facts=[v for v in facts if v['event_key'] not in duplicates]
    return {'contract':CONTRACT,'facts':facts,'held':held,'financial_complete':not held}
