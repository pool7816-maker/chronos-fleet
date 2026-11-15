from datetime import datetime,timedelta,timezone
import hashlib
from types import SimpleNamespace
import pytest
import broker_backup_monitor as monitor
import broker_backup_worker as worker


@pytest.fixture
def receipt(tmp_path,monkeypatch):
    now=datetime(2026,11,12,2,36,tzinfo=timezone.utc)
    config=tmp_path/'config.json';config.write_text('{}')
    (tmp_path/worker.STATE_NAME).write_bytes(b'closed state')
    state={'current':{'run':'known'},'pending':None}
    record={'contract':worker.RUN_CONTRACT,'config_sha256':'a'*64,'started_at':now.isoformat(),
        'finished_at':now.isoformat(),'status':'ALREADY_VERIFIED','state_sha256':hashlib.sha256(b'closed state').hexdigest()}
    monkeypatch.setattr(worker,'read_private',lambda path,**k:path.read_bytes())
    monkeypatch.setattr(worker,'load_config',lambda *a:SimpleNamespace(root=tmp_path,pin='a'*64))
    monkeypatch.setattr(worker,'_load_state',lambda _:state)
    monkeypatch.setattr(worker,'_private_json',lambda _:record)
    return config,now,state,record


def test_unconfigured_backup_performs_no_read(tmp_path,monkeypatch):
    monkeypatch.setattr(worker,'read_private',lambda *a,**k:(_ for _ in ()).throw(AssertionError()))
    assert monitor.observe(config_path=tmp_path/'absent')=={}


def test_successful_unchanged_backup_is_fresh_but_old_or_future_attempt_is_not(receipt):
    config,now,_,record=receipt
    assert monitor.observe(config_path=config,now=now)=={}
    assert monitor.observe(config_path=config,now=now+timedelta(days=1))=={'BROKER_BACKUP_STALE':'warning'}
    record['finished_at']=(now+timedelta(seconds=1)).isoformat()
    assert monitor.observe(config_path=config,now=now)=={'BROKER_BACKUP_UNVERIFIED':'critical'}


def test_pending_failure_and_changed_state_never_look_healthy(receipt):
    config,now,state,record=receipt
    state['pending']={'run':'pending'}
    assert monitor.observe(config_path=config,now=now)=={'BROKER_BACKUP_PENDING':'warning'}
    state['pending']=None;record['status']='FAILED'
    assert monitor.observe(config_path=config,now=now)=={'BROKER_BACKUP_PENDING':'warning'}
    record['status']='VERIFIED';record['state_sha256']='b'*64
    assert monitor.observe(config_path=config,now=now)=={'BROKER_BACKUP_UNVERIFIED':'critical'}


def test_pending_upload_in_progress_has_bounded_grace_and_is_not_a_success_receipt(receipt):
    config,now,state,record=receipt
    state['pending']={'run':'pending'}
    record.update(status='RUNNING',finished_at=None)
    assert monitor.observe(config_path=config,now=now)=={}
    assert monitor.observe(config_path=config,now=now+timedelta(minutes=22))=={'BROKER_BACKUP_PENDING':'warning'}
    record['finished_at']=now.isoformat()
    assert monitor.observe(config_path=config,now=now)=={'BROKER_BACKUP_UNVERIFIED':'critical'}


def test_future_or_naive_start_cannot_grant_running_grace(receipt):
    config,now,_,record=receipt
    record.update(status='RUNNING',finished_at=None,started_at=(now+timedelta(seconds=1)).isoformat())
    assert monitor.observe(config_path=config,now=now)=={'BROKER_BACKUP_UNVERIFIED':'critical'}
    record['started_at']=now.replace(tzinfo=None).isoformat()
    assert monitor.observe(config_path=config,now=now)=={'BROKER_BACKUP_UNVERIFIED':'critical'}
