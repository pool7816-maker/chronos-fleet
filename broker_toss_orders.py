"""GET-only OPEN and CLOSED orders, including un-settled fills and older GTCs."""
from copy import deepcopy
from datetime import datetime
import time

from broker_toss_readonly import _Session, _order, _required, _fail, TossReadonlyError
from platform_api_core import digest

CONTRACT = "chronos.toss_current_orders.v1"


def collect(call, account, *, max_pages=10):
    if type(max_pages) is not int or not 1 <= max_pages <= 10:
        raise ValueError("TOSS_ORDER_LIMIT")
    session = _Session(call, 90, time.monotonic)
    rows, reasons, ids = [], [], set()
    status = "FAILED"
    try:
        for group in ("OPEN", "CLOSED"):
            params = {"status": group, "limit": 100}  # omitted from/to means all ordered dates, per official spec
            cursors = set()
            for _ in range(max_pages):
                body = _required(session.get('/api/v1/orders', params, account), ('orders','hasNext','nextCursor'))
                if not isinstance(body['orders'], list) or type(body['hasNext']) is not bool:
                    _fail('TOSS_ORDER_RESPONSE')
                if len(rows)+len(body['orders']) > 2000:
                    _fail('TOSS_ORDER_ROW_LIMIT')
                for value in body['orders']:
                    _order(value)
                    if value['orderId'] in ids:
                        _fail('TOSS_ORDER_MOVED_OR_DUPLICATED')
                    ids.add(value['orderId'])
                    rows.append({'query_group':group,'order':deepcopy(value)})
                if not body['hasNext']:
                    if body['nextCursor'] is not None:
                        _fail('TOSS_ORDER_CURSOR')
                    break
                cursor=body['nextCursor']
                if group=='OPEN' or not isinstance(cursor,str) or not cursor or cursor in cursors:
                    _fail('TOSS_ORDER_CURSOR')
                cursors.add(cursor);params={**params,'cursor':cursor}
            else:
                _fail('TOSS_ORDER_PAGE_LIMIT')
        status='COMPLETE'
    except TossReadonlyError as error:
        reasons.append(str(error));status='PARTIAL' if rows else 'FAILED'
    return {'contract':CONTRACT,'account_seq':str(account),'max_pages':max_pages,'rows':rows,
            'raw_responses':session.responses,'summary':{'status':status,'row_count':len(rows),
            'reason_codes':reasons,'read_only':True,'financial_import_allowed':False}}


def project(value, scope, credential, *, finished, source_pin):
    from broker_rollforward_sources import _verify_toss_account
    from broker_history_projection import project_toss, KST
    if value['contract']!=CONTRACT or value['summary']['status']!='COMPLETE':
        raise ValueError('TOSS_ORDER_INCOMPLETE')
    _verify_toss_account(value['account_seq'],scope,credential)
    pages=iter(value['raw_responses'])
    def read(path,params,*,headers):
        page=next(pages)
        stamp=datetime.fromisoformat(page['read_at'])
        if (path!=page['path'] or params!=page['params'] or headers!={'X-Tossinvest-Account':value['account_seq']}
                or stamp>finished or stamp.astimezone(KST).date()!=finished.astimezone(KST).date()):
            raise ValueError('TOSS_ORDER_SOURCE')
        return page
    rebuilt=collect(read,value['account_seq'],max_pages=value['max_pages'])
    if digest(rebuilt)!=digest(value):
        raise ValueError('TOSS_ORDER_SOURCE')
    result=[]
    for index, entry in enumerate(value['rows']):
        order=entry['order']
        row,=project_toss([], [order], source_pin=digest([source_pin,index,order['orderId']]))
        result.append({**row,'resource':'toss.current_orders','source_day':row['day_candidates'][0],
                       'action':order['side'] if order['side'] in ('BUY','SELL') else 'OTHER',
                       'provisional':True,'settlement_day':order['execution']['settlementDate'],
                       'query_group':entry['query_group']})
    return result
