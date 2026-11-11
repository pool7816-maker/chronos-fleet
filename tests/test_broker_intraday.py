from copy import deepcopy
from datetime import datetime

import pytest

import broker_intraday as intraday
from broker_collection_plan import HISTORY_DATE_BASIS, KST

NOW = datetime(2026,11,11,21,44,tzinfo=KST)


def window(resource='toss.transactions'):
    return {'scope':{'resource':resource,'account_scope_sha256':'a'*64,'source_sha256':'b'*64},
            'mode':'OVERLAP','date_basis':HISTORY_DATE_BASIS[resource],
            'from_day':'2026-11-04','to_day':'2026-11-10','previous_checkpoint_sha256':'c'*64}


def test_current_day_is_a_separate_attempt_and_never_expands_closed_coverage():
    selected=window();primary={'window':selected,'status':'COMPLETE','result':{'rows':[]}}
    called=[]
    def fetch(value):
        called.append(value)
        return {'window':value,'status':'COMPLETE','result':{'rows':[{'native':'new'}]}}
    result=intraday.attach(primary,selected,now=NOW,fetch=fetch)
    assert selected['to_day']=='2026-11-10' and 'intraday' not in primary['result']
    assert result['window']==selected and result['status']=='COMPLETE'
    assert called[0]['from_day']==called[0]['to_day']=='2026-11-11'
    assert result['result']['intraday']['reply']['result']['rows']==[{'native':'new'}]


def test_a_current_day_failure_preserves_closed_history_and_is_explicit():
    value=window();primary={'window':value,'status':'COMPLETE','result':{'rows':[{'closed':True}]}}
    result=intraday.attach(primary,value,now=NOW,fetch=lambda _:(_ for _ in ()).throw(OSError('offline')))
    assert result['status']=='COMPLETE' and result['result']['rows']==primary['result']['rows']
    assert result['result']['intraday']['reply']['status']=='FAILED'


def fake_store(monkeypatch,tmp_path,*,failed=False,wrong_scope=False,old=False):
    import broker_rollforward_sources
    state=intraday.state
    scopes={name:window(name)['scope'] for name in HISTORY_DATE_BASIS}
    monkeypatch.setattr(state,'_root',lambda *a,**k:tmp_path)
    monkeypatch.setattr(state,'_read_bound',lambda *a,**k:b'seed')
    monkeypatch.setattr(state,'_load_seed',lambda *a:('e'*64,[{'scope':s} for s in scopes.values()]))
    monkeypatch.setattr(state,'_read_pointer',lambda *a:b'head')
    monkeypatch.setattr(state,'_parse_pointer',lambda *a:{'run_folder':'current','manifest_sha256':'f'*64})
    stamp=NOW.replace(day=10) if old else NOW
    bundles=[]
    def bundle(*a,**k):
        bundles.append(True)
        return {'finished_at':stamp.isoformat()},b'older',{}
    monkeypatch.setattr(state,'_bundle',bundle)
    observations=[]
    for name in scopes:
        w=window(name)
        today={**w,'from_day':stamp.date().isoformat(),'to_day':stamp.date().isoformat()}
        if wrong_scope:today['scope']={**today['scope'],'account_scope_sha256':'0'*64}
        reply={'window':today,'status':'PARTIAL' if failed and name=='toss.transactions' else 'COMPLETE',
               'result':{'rows':[{'provider':name.split('.')[0],'kind':'UNKNOWN'}]}}
        observations.append((name,{}, {'intraday':{'contract':intraday.CONTRACT,'read_only':True,'reply':reply}},w,'a'*64))
    monkeypatch.setattr(intraday,'_run_windows',lambda *a:observations)
    monkeypatch.setattr(broker_rollforward_sources,'_complete_rows',lambda resource,raw,*a:deepcopy(raw['rows']))
    return bundles


def test_failed_newest_resource_does_not_fall_back_or_drop_unknown_types(monkeypatch,tmp_path):
    calls=fake_store(monkeypatch,tmp_path,failed=True)
    value=intraday.load(now=NOW,state_root=tmp_path,evidence_root=tmp_path)
    assert not value['current'] and value['resources']['toss.transactions']['status']=='INCOMPLETE'
    assert len(value['rows'])==4 and all(row['provisional'] and row['kind']=='UNKNOWN' for row in value['rows'])
    assert len(calls)==1


def test_wrong_account_and_previous_day_are_not_fresh(monkeypatch,tmp_path):
    fake_store(monkeypatch,tmp_path,wrong_scope=True)
    with pytest.raises(ValueError,match='SCOPE'):intraday.load(now=NOW,state_root=tmp_path,evidence_root=tmp_path)
    fake_store(monkeypatch,tmp_path,old=True)
    value=intraday.load(now=NOW,state_root=tmp_path,evidence_root=tmp_path)
    assert not value['rows'] and all(value['resources'][name]['status']=='STALE' for name in HISTORY_DATE_BASIS)
