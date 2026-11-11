"""Project independently verified broker rows for the combined ledger review."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re
from zoneinfo import ZoneInfo


KST = timezone(timedelta(hours=9))
MERITZ_KINDS = {
    ('102010', '전자계좌입금'): 'DEPOSIT', ('004010', '타사대체입고'): 'TRANSFER',
    ('083050', '슈퍼365-RP매수'): 'RP', ('083060', '슈퍼365-RP매도'): 'RP',
    ('112050', '슈퍼365-USDRP매수'): 'RP', ('112040', '슈퍼365-USDRP매도'): 'RP',
    ('223010', '배당금'): 'DIVIDEND', ('223080', '배당세금출금(원화)'): 'TAX',
    ('007510', '환전외화매수(자체)'): 'FX',
    ('015170', '외화예탁금이용료'): 'INTEREST', ('015110', '예탁금이용료'): 'INTEREST',
    ('229040', '액면분할출고'): 'CORPORATE_ACTION', ('229030', '액면분할입고'): 'CORPORATE_ACTION',
    ('255030', '해외주식매도대금'): 'CASH', ('255020', '해외주식매도'): 'OTHER',
    ('255060', '해외주식매수대금'): 'CASH', ('255050', '해외주식매수'): 'OTHER',
    ('255070', '해외주식 매수'): 'OTHER', ('255040', '해외주식 매도'): 'OTHER',
}
TOSS_KINDS = {
    'BUY': 'TRADE', 'SELL': 'TRADE', 'DEPOSIT': 'DEPOSIT', 'WITHDRAWAL': 'WITHDRAWAL',
    'INTEREST': 'INTEREST', 'DIVIDEND': 'DIVIDEND', 'FEE': 'FEE', 'EXCHANGE_IN': 'FX', 'EXCHANGE_OUT': 'FX',
    'SECURITIES_TRANSFER_IN': 'TRANSFER', 'SECURITIES_TRANSFER_OUT': 'TRANSFER',
}


def parse_meritz_stock_master(raw):
    """Confirm exact exchange/symbol pairs using the official exst master bytes."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 3_000_000:
        raise ValueError('MERITZ_MASTER_SIZE')
    symbols = {}
    for line in raw.splitlines():
        pair = line.split(b'`', 2)[:2]
        if (len(pair) != 2 or not re.fullmatch(rb'[A-Z0-9]{2}', pair[0])
                or not re.fullmatch(rb'[A-Z0-9.\-]{1,12}', pair[1])):
            raise ValueError('MERITZ_MASTER_FIELDS')
        market, ticker = (value.decode('ascii') for value in pair)
        key = ticker + '.' + market
        if key in symbols and symbols[key] != ticker:
            raise ValueError('MERITZ_MASTER_CONFLICT')
        symbols[key] = ticker
    return symbols


def _amount(value):
    if value in (None, ''):
        return None
    try:
        number = Decimal(str(value).replace(',', ''))
        if number.is_finite() and abs(number.adjusted()) <= 120 and abs(number.as_tuple().exponent) <= 120:
            return format(number, 'f')
    except (ValueError, InvalidOperation):
        pass
    return None


def _compact_day(raw):
    return date(int(raw[:4]), int(raw[4:6]), int(raw[6:])).isoformat()


def _reference(pin, resource, ordinal):
    raw = json.dumps([pin, resource, ordinal], separators=(',', ':')).encode()
    return hashlib.sha256(raw).hexdigest()


def project_meritz(transactions, orders, symbols, *, source_pin):
    rows = []
    for index, row in enumerate(transactions):
        kind = MERITZ_KINDS.get((row['smcd'], row['smcd_name']), 'UNKNOWN')
        rows.append({'provider': 'meritz', 'kind': kind, 'action': 'OTHER',
            'day_candidates': [_compact_day(row['tr_date'])], 'ticker': symbols.get(row.get('iscd')),
            'quantity': _amount(row.get('if_tr_qty')), 'unit_price': _amount(row.get('byng_unpr')),
            'source_flow': {'1':'IN','2':'OUT'}.get(row.get('io_cls_code')),
            'currency': None, 'amount_krw': _amount(row.get('tr_amt')),
            'amount': _amount(row.get('frcr_tr_amt')),
            'cancellation': row['cncl_yn'] == 'Y', 'evidence_ref': _reference(source_pin, 'transactions', index)})
    for index, row in enumerate(orders):
        quantity = _amount(row.get('cntg_dqty'))
        filled = quantity is not None and Decimal(quantity) > 0
        days = [_compact_day(row['oder_date'])]
        if row['cntg_ymdh']:
            days.append(date.fromisoformat(row['cntg_ymdh'][:10]).isoformat())
        rows.append({'provider': 'meritz', 'kind': 'ORDER',
            'action': ('BUY' if row['seln_byov_clcd'] == '2' else 'SELL') if filled else 'OTHER',
            'day_candidates': list(dict.fromkeys(days)), 'ticker': symbols.get(row['iscd']),
            'quantity': quantity, 'unit_price': _amount(row.get('cntg_crnc_prc')), 'currency': row['crcd'],
            'amount': _amount(row.get('cntg_camt')), 'cancellation': row['oder_rctf_cncl_cls_code'] == '2',
            'evidence_ref': _reference(source_pin, 'orders', index)})
    return rows


def _toss_days(row):
    days = [row['settlementDate']]
    if row['transactionTime']:
        at = datetime.fromisoformat(row['transactionTime'].replace('Z', '+00:00'))
        days.append(at.astimezone(KST).date().isoformat())
        if row['marketCountry'] in ('US', 'USA'):
            days.append(at.astimezone(ZoneInfo('America/New_York')).date().isoformat())
    return list(dict.fromkeys(days))


def project_toss(transactions, closed_orders, *, source_pin):
    rows = []
    for index, row in enumerate(transactions):
        code = row['transactionType']
        rows.append({'provider': 'toss', 'kind': TOSS_KINDS.get(code, 'UNKNOWN'),
            'action': code if code in ('BUY', 'SELL') and row['settled'] else 'OTHER',
            'source_flow': ('IN' if code in ('DEPOSIT','DIVIDEND','INTEREST','SECURITIES_TRANSFER_IN') else
                            'OUT' if code in ('WITHDRAWAL','SECURITIES_TRANSFER_OUT') else None),
            'day_candidates': _toss_days(row), 'ticker': row['symbol'],
            'quantity': _amount(row['quantity']), 'unit_price': _amount(row['filledPrice']),
            'currency': row['currency'], 'amount': _amount(row['amount']), 'net_amount': _amount(row['netAmount']),
            'commission': _amount(row['commission']), 'tax': _amount(row['tax']),
            'cancellation': row['isCancellation'], 'evidence_ref': _reference(source_pin, 'transactions', index)})
    for index, row in enumerate(closed_orders):
        execution = row['execution']
        at = datetime.fromisoformat(row['orderedAt'].replace('Z', '+00:00'))
        rows.append({'provider': 'toss', 'kind': 'ORDER', 'action': 'OTHER',
            'day_candidates': [at.astimezone(KST).date().isoformat()], 'ticker': row['symbol'],
            'quantity': _amount(execution['filledQuantity']), 'unit_price': _amount(execution['averageFilledPrice']),
            'currency': row['currency'], 'amount': _amount(execution['filledAmount']),
            'commission': _amount(execution['commission']), 'tax': _amount(execution['tax']),
            'cancellation': row['status'] in ('CANCELED', 'CANCELLED'),
            'evidence_ref': _reference(source_pin, 'closed_orders', index)})
    return rows
