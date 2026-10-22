"""Derived recovery cannot mutate/replay original facts, even after lost replies."""
import json
from pathlib import Path
from types import SimpleNamespace
import uuid

import pytest
import database
import platform_api_core as core
import platform_commands as commands
import platform_effects as effects
from platform_api import AccessPolicy, create_app
from tests.test_platform_api import OWNER, ORIGIN, asgi, token, write_headers, envelope
from tests.test_platform_commands import request, admitted


@pytest.fixture
def saved(temp_db, monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, 'synchronize_portfolio_dependents', lambda *a, **k: {'status': 'partial'})
    value=request()
    result=commands.execute(OWNER,value,writes_enabled=True,new_record_guard=admitted)
    return temp_db,result['receipt']


def retry_body(source):
    return dict(retry_request_id=str(uuid.uuid4()), expected_state_token=token(),
                expected_effect_token=commands.get_effect(OWNER, source)['effect_token'], confirmed=True)


def retry(source, body, **kwargs):
    return effects.retry(OWNER,source,body,writes_enabled=True,new_record_guard=admitted,**kwargs)


def test_retry_rebuilds_current_sources_and_preserves_original_facts_receipt(saved, monkeypatch):
    db,receipt=saved;source=receipt['request_id'];body=retry_body(source)
    before_receipt=core.get_receipt(OWNER,source)
    before_trades=db.count('trades');before_audit=db.count('platform_command_audit')
    calls=[]
    import analyzers.mutation_sync as sync
    def rebuild(*args,**kwargs):
        calls.append((args,kwargs));return {'status':'complete','portfolio':{'status':'complete'}}
    monkeypatch.setattr(sync,'synchronize_portfolio_dependents',rebuild)
    result=retry(source,body)
    assert result['refresh']['status']=='complete' and result['refresh']['scopes']=={'PORTFOLIO':'complete','POLICY':'complete'}
    assert calls==[((None,),{})] and core.get_receipt(OWNER,source)==before_receipt
    assert db.count('trades')==before_trades and db.count('platform_command_audit')==before_audit
    before=Path(db.path).read_bytes()
    replay=effects.retry(OWNER,source,body,writes_enabled=True,new_record_guard=lambda _:pytest.fail('replay guard'))
    assert replay['replayed'] and len(calls)==1 and Path(db.path).read_bytes()==before
    assert effects.get_retry(OWNER,source,body['retry_request_id'])['refresh']==result['refresh']


def test_stale_ledger_or_effect_has_no_calculation_and_new_claim(saved, monkeypatch):
    db,receipt=saved;source=receipt['request_id'];body=retry_body(source)
    monkeypatch.setattr(effects,'refresh',lambda *a,**k:pytest.fail('stale cannot execute'))
    for field,code in [('expected_state_token','STALE_RECORD_STATE'),('expected_effect_token','STALE_EFFECT_STATE')]:
        with pytest.raises(core.APIError) as error:retry(source,{**body,field:'0'*64})
        assert error.value.code==code
    assert db.count('platform_command_effect')==2


def test_personal_policy_input_change_invalidates_preview_without_ledger_change(saved):
    db,receipt=saved;source=receipt['request_id'];body=retry_body(source)
    original=token()
    with database.db_session(write=True) as con:
        con.execute("INSERT INTO manual_indicators(date,keyword,value,memo) VALUES('2026-10-01','RESEARCH_NOTE',1,'new')")
    assert token()==original
    with pytest.raises(core.APIError) as error:retry(source,body)
    assert error.value.code=='STALE_EFFECT_STATE' and db.count('platform_command_effect')==2


def test_source_changes_during_calculation_cannot_be_marked_complete(saved, monkeypatch):
    db,receipt=saved;source=receipt['request_id'];body=retry_body(source)
    def rebuild(scope):
        with database.db_session(write=True) as con:
            con.execute("INSERT INTO manual_indicators(date,keyword,value,memo) VALUES('2026-10-01','RESEARCH_NOTE',1,'new')")
        return {'status':'complete','scope':scope,'scopes':{'PORTFOLIO':'complete','POLICY':'complete'},'reason':'DERIVED_REFRESH_COMPLETE'}
    monkeypatch.setattr(effects,'refresh',rebuild)
    result=retry(source,body)
    assert result['refresh']['status']=='partial' and result['refresh']['reason']=='SOURCE_CHANGED_DURING_REFRESH'


def test_pending_claim_survives_final_failure_and_replay_does_not_execute(saved, monkeypatch):
    db,receipt=saved;source=receipt['request_id'];body=retry_body(source)
    original=commands._effect
    def write(con,owner,source,status,result):
        if status!='pending':raise OSError('storage failure')
        return original(con,owner,source,status,result)
    monkeypatch.setattr(commands,'_effect',write)
    monkeypatch.setattr(effects,'refresh',lambda scope:dict(status='complete',scope=scope,scopes={'PORTFOLIO':'complete','POLICY':'complete'}))
    assert retry(source,body)['refresh']['status']=='pending'
    monkeypatch.setattr(effects,'refresh',lambda *a:pytest.fail('same request never resumes twice'))
    assert retry(source,body)['replayed']
    assert commands.get_effect(OWNER,source)['status']=='pending'


def test_ack_expiry_before_claim_commit_rolls_back_and_never_computes(saved, monkeypatch):
    db,receipt=saved;source=receipt['request_id'];body=retry_body(source);calls=[]
    def guard(con):
        calls.append(1)
        if len(calls)==2:raise core.APIError('BACKUP_NOT_READY','expired',503)
        return {}
    monkeypatch.setattr(effects,'refresh',lambda *a:pytest.fail('claim not committed'))
    with pytest.raises(core.APIError):effects.retry(OWNER,source,body,writes_enabled=True,new_record_guard=guard)
    assert db.count('platform_command_effect')==2


def test_same_id_different_body_or_source_is_rejected(saved, monkeypatch):
    db,receipt=saved;source=receipt['request_id'];body=retry_body(source)
    monkeypatch.setattr(effects,'refresh',lambda scope:dict(status='partial',scope=scope,scopes={'PORTFOLIO':'partial','POLICY':'partial'}))
    retry(source,body)
    with pytest.raises(core.APIError) as error:retry(source,{**body,'expected_state_token':'0'*64})
    assert error.value.code=='REQUEST_ID_REUSED'
    second=commands.execute(OWNER,request(),writes_enabled=True,new_record_guard=admitted)['receipt']['request_id']
    with pytest.raises(core.APIError) as error:retry(second,{**retry_body(second),'retry_request_id':body['retry_request_id']})
    assert error.value.code=='REQUEST_ID_REUSED'


def test_source_lock_serializes_recovery(saved):
    _,receipt=saved;source=receipt['request_id'];body=retry_body(source)
    with effects.refresh_lock(OWNER,source):
        with pytest.raises(core.APIError) as error:retry(source,body)
    assert error.value.code=='REFRESH_IN_PROGRESS'


def test_readonly_status_and_auth_still_available_while_writes_disabled(saved):
    db,receipt=saved;source=receipt['request_id'];body=retry_body(source)
    result=retry(source,body)
    app=create_app(AccessPolicy(OWNER,ORIGIN),writes_enabled=False)
    path=f'/api/v1/receipts/{source}/effects/retries/{body["retry_request_id"]}'
    before=Path(db.path).read_bytes()
    status,headers,raw=asgi(app,path)
    assert status==200 and json.loads(raw)['refresh']==result['refresh'] and headers[b'cache-control']==b'no-store'
    assert Path(db.path).read_bytes()==before
    assert asgi(app,f'/api/v1/receipts/{source}/effects/retry','POST',write_headers(),core.canonical(body).encode())[0]==403
    assert asgi(app,path,headers=[(b'host',b'chronos.example.ts.net'),(b'tailscale-user-login',b'other@example.com')])[0]==401


def test_transport_origin_body_and_explicit_confirmation(saved):
    _,receipt=saved;source=receipt['request_id'];body=retry_body(source)
    app=create_app(AccessPolicy(OWNER,ORIGIN),writes_enabled=True,backup_gate=SimpleNamespace(require_ready=admitted))
    path=f'/api/v1/receipts/{source}/effects/retry'
    assert asgi(app,path,'POST',body=core.canonical(body).encode())[0]==403
    assert asgi(app,path,'POST',write_headers(),core.canonical({**body,'confirmed':False}).encode())[0]==422
    assert asgi(app,path,'POST',write_headers(),core.canonical(body).encode())[0]==200


def test_policy_partial_scopes_and_nothing_to_retry(saved, monkeypatch):
    db,receipt=saved;source=receipt['request_id'];body=retry_body(source)
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync,'synchronize_portfolio_dependents',lambda *a,**k:dict(status='partial',portfolio={'status':'complete'}))
    result=retry(source,body)
    assert result['refresh']['scopes']=={'PORTFOLIO':'complete','POLICY':'partial'}
    monkeypatch.setattr(sync,'synchronize_portfolio_dependents',lambda *a,**k:dict(status='complete'))
    retry(source,retry_body(source))
    with pytest.raises(core.APIError) as error:retry(source,retry_body(source))
    assert error.value.code=='REFRESH_NOT_REQUIRED'


def test_legacy_record_is_reported_saved_and_unsupported_not_missing(temp_db):
    receipt=core.record(OWNER,envelope(),writes_enabled=True,new_record_guard=admitted)['receipt']
    source=receipt['request_id']
    with pytest.raises(core.APIError) as error:commands.get_effect(OWNER,source)
    assert error.value.code=='DERIVED_RECOVERY_UNSUPPORTED'
    body=dict(retry_request_id=str(uuid.uuid4()),expected_state_token=token(),expected_effect_token='0'*64,confirmed=True)
    with pytest.raises(core.APIError) as error:retry(source,body)
    assert error.value.code=='DERIVED_RECOVERY_UNSUPPORTED'
    assert core.get_receipt(OWNER,source)==receipt and temp_db.count('platform_command_receipt')==0
