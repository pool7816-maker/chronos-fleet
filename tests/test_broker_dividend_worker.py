from datetime import timedelta
from types import SimpleNamespace

import pytest

import database
import platform_broker_dividends as broker
import broker_dividend_worker as worker
import broker_toss_dividend_source as source
import server_runtime
from tests.test_platform_broker_dividends import reviewed


@pytest.fixture
def automatic(reviewed,tmp_path,monkeypatch):
    day,_,value=reviewed
    config=broker._enrollment()
    config={k:v for k,v in config.items() if k not in {'reviewed_day','content_sha256'}}
    config.update(contract=broker.AUTOMATIC_CONTRACT,automatic_initial_records=True)
    monkeypatch.setattr(broker,'_enrollment',lambda:config.copy())
    path=tmp_path/'enrollment.json';path.touch();monkeypatch.setattr(broker,'CONFIG',path)
    monkeypatch.setattr(worker,'candidate_days',lambda first:[day])
    observations=[]
    def load(day,**kwargs):observations.append(kwargs);return value.copy()
    monkeypatch.setattr(source,'load_dividend_day',load)
    monkeypatch.setattr(server_runtime,'load',lambda:{'writes_enabled':True,'owner_login':'owner@example.test'})
    monkeypatch.setattr(server_runtime,'writer_gate',lambda _:SimpleNamespace(require_ready=lambda _:{'isolated':True}))
    return value,config,observations


def test_first_settled_api_day_posts_once_and_a_new_collection_reuses_links(temp_db,automatic):
    first=worker.post_verified_dividends();assert first['stored']==1 and first['status']=='COMPLETE'
    second=worker.post_verified_dividends();assert second['already_recorded']==1 and second['stored']==0
    assert temp_db.count('trades')==2 and temp_db.count('broker_dividend_day')==1
    assert all(v=={'minimum_observations':1} for v in automatic[2])


def test_missing_reported_fx_is_a_visible_review_and_never_invented(temp_db,automatic):
    automatic[0]['rows']=[{**r,'reported_fx_rate':None} for r in automatic[0]['rows']]
    value=worker.post_verified_dividends()
    assert value['status']=='REVIEW_REQUIRED' and value['needs_review']==1 and temp_db.count('trades')==0


def test_expired_backup_keeps_the_first_day_pending_without_partial_records(temp_db,automatic,monkeypatch):
    from platform_api_core import APIError
    def fail(_):raise APIError('BACKUP_NOT_READY','isolated stale backup',503)
    monkeypatch.setattr(server_runtime,'writer_gate',lambda _:SimpleNamespace(require_ready=fail))
    assert worker.post_verified_dividends()['status']=='ADMISSION_PENDING'
    assert all(temp_db.count(table)==0 for table in ('trades','broker_dividend_day','platform_command_receipt'))
