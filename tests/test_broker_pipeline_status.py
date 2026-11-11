from types import SimpleNamespace

import pytest

import broker_pipeline_status as pipeline


def setup(monkeypatch,tmp_path):
    state=pipeline.state
    monkeypatch.setattr(state,'_assert_lock',lambda _:None)
    monkeypatch.setattr(state,'_root',lambda *a,**k:tmp_path)
    monkeypatch.setattr(state,'_read_bound',lambda p,**k:p.read_bytes())
    monkeypatch.setattr(state,'_read_pointer',lambda _:b'current')
    monkeypatch.setattr(pipeline,'verify_path',lambda *a,**k:None)
    return SimpleNamespace(path=tmp_path/'collection.lock')


def result(status='ADMISSION_PENDING'):
    return {'status':'COMPLETE','rollforward':{'status':'PUBLISHED'},'ledger':{'status':status,'needs_review':0},
            'intraday_attempted':5,'intraday_failed':1}


def test_source_success_cannot_hide_ledger_or_current_day_failure(monkeypatch,tmp_path):
    lock=setup(monkeypatch,tmp_path)
    pipeline.write(lock,result(),state_root=tmp_path)
    value=pipeline.read(state_root=tmp_path)
    assert value['status']=='CURRENT' and value['collection']=='COMPLETE'
    assert value['ledger']=='ADMISSION_PENDING' and value['intraday_failed']==1
    monkeypatch.setattr(pipeline.state,'_read_pointer',lambda _:b'newer')
    assert pipeline.read(state_root=tmp_path)=={'status':'STALE'}


def test_changed_pointer_cannot_publish_status_for_another_collection(monkeypatch,tmp_path):
    lock=setup(monkeypatch,tmp_path)
    heads=iter([b'old',b'new'])
    monkeypatch.setattr(pipeline.state,'_read_pointer',lambda _:next(heads))
    with pytest.raises(ValueError,match='SOURCE_CHANGED'):pipeline.write(lock,result(),state_root=tmp_path)
    assert not (tmp_path/pipeline.NAME).exists()


def test_nonpersonal_report_rejects_extra_body_or_unbounded_values(monkeypatch,tmp_path):
    lock=setup(monkeypatch,tmp_path)
    pipeline.write(lock,result('COMPLETE'),state_root=tmp_path)
    value=pipeline.read(state_root=tmp_path)
    value.pop('status');value['account_raw']='private'
    with pytest.raises(ValueError,match='CONTRACT'):pipeline._validate(value)
