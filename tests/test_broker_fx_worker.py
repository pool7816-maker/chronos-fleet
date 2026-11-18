"""Prospective automatic admission never silently corrects or cancels history."""
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
import uuid

import pytest
import database
import broker_fx_worker as worker
import platform_broker_fx as broker
import broker_fx_read as journal
import platform_api_core as core
from tests.test_broker_fx_cash import fact,ACCOUNT


@pytest.fixture
def automatic(temp_db,tmp_path,monkeypatch):
    config=tmp_path/'enrollment.json';config.write_text('{}');monkeypatch.setattr(broker,'CONFIG',config)
    monkeypatch.setattr(broker,'read_enrollment',lambda:{'automatic_initial_records':True})
    value=fact(day=(database.kst_today()-timedelta(days=3)).isoformat())
    monkeypatch.setattr(broker,'load_reviews',lambda _:({'review':(value,'b'*64,'c'*64)},0,0))
    monkeypatch.setattr('server_runtime.load',lambda:{'writes_enabled':True,'owner_login':'owner@example.com'})
    monkeypatch.setattr('server_runtime.writer_gate',lambda _:SimpleNamespace(require_ready=lambda _:{}))
    return value


def test_initial_request_id_is_stable_and_corrections_require_human_review(automatic,monkeypatch):
    calls=[]
    monkeypatch.setattr(journal,'head',lambda *_:None)
    monkeypatch.setattr(broker,'prepare',lambda *a,**k:{'review_sha256':'d'*64})
    monkeypatch.setattr('platform_commands.execute',lambda *a,**k:calls.append(a[1]))
    assert worker.post_verified_initials()['stored']==1
    assert worker.post_verified_initials()['stored']==1
    assert calls[0]['request_id']==calls[1]['request_id']==str(uuid.uuid5(uuid.UUID(ACCOUNT),'FX_INITIAL:toss:'+automatic['cash_day']))
    previous={'content_sha256':'e'*64}
    monkeypatch.setattr(journal,'head',lambda *_:previous)
    held=worker.post_verified_initials()
    assert held['status']=='REVIEW_REQUIRED' and held['needs_review']==1 and len(calls)==2
    previous['content_sha256']=core.digest(automatic)
    assert worker.post_verified_initials()['already_recorded']==1 and len(calls)==2


def test_backlog_is_bounded_and_incomplete_admission_is_visible(automatic,monkeypatch):
    reviews={}
    for i in range(10):
        value=deepcopy(automatic);value['cash_day']=(database.kst_today()-timedelta(days=i+1)).isoformat()
        reviews[str(i)]=(value,'b'*64,'c'*64)
    monkeypatch.setattr(broker,'load_reviews',lambda _:(reviews,0,0))
    monkeypatch.setattr(journal,'head',lambda *_:None)
    monkeypatch.setattr(broker,'prepare',lambda *a,**k:{'review_sha256':'d'*64})
    calls=[];monkeypatch.setattr('platform_commands.execute',lambda *a,**k:calls.append(a[1]))
    result=worker.post_verified_initials()
    assert result['status']=='ADMISSION_PENDING' and result['stored']==len(calls)==8


def test_failed_source_never_reports_complete_or_mutates_anything(automatic,monkeypatch):
    def unavailable(_):raise ValueError('source changed')
    monkeypatch.setattr(broker,'load_reviews',unavailable)
    assert worker.post_verified_initials()['status']=='ADMISSION_PENDING'


def test_disabled_enrollment_has_no_work(monkeypatch):
    assert worker.post_verified_initials() is None
