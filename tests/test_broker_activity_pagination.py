import pytest

from ui.broker_activity_panel import select_activity


def activity():
    row={'provider':'toss','day':'2026-11-11','source':'토스 거래','basis':'결제일(KST)',
         'kind':'UNKNOWN','state':'당일 관측·변경 가능','ticker':None,'action':'OTHER',
         'currency':'USD','quantity':None,'price':None,'amount':'1','net':None,'krw':None}
    return {'rows':[{**row,'amount':str(i)} for i in range(205)],'through':'2026-11-10',
            'published_at':'2026-11-11T10:20:00+09:00','current':True,'intraday':{'day':'2026-11-11','current':True}}


def test_every_observed_row_including_unknown_types_is_reachable():
    source=activity();rows=[]
    for page in range(1,8):
        value=select_activity(source,{'page':str(page),'kind':'UNKNOWN'})
        rows.extend(value['rows'])
        assert value['matched_count']==205 and value['pages']==7
    assert len(rows)==205 and len({r['보고 금액'] for r in rows})==205
    assert all(r['유형']=='유형 미확인' and '당일' in r['자료 상태'] for r in rows)


@pytest.mark.parametrize('query',[{'page':'0'},{'size':'101'},{'provider':'unregistered'},{'kind':'FREE_TEXT'},
                                {'from':'2026-11-31'},{'from':'2026-11-12','to':'2026-11-11'},
                                {'account':'raw'},{'page':'99999999999'}])
def test_unstructured_or_unbounded_queries_are_rejected(query):
    with pytest.raises(ValueError):select_activity(activity(),query)
