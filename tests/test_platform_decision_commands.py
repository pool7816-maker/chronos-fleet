"""Disposable journal management: RO preview, immutable history and shared receipts."""
import copy
import json
from pathlib import Path
import sqlite3
import uuid

import pytest
import database
import decision_journal as journal
import platform_api_core as core
import platform_commands as commands
import platform_decision_commands as decisions
import platform_portfolio_commands as manage
from platform_api import AccessPolicy, create_app
from tests.test_platform_api import OWNER, ORIGIN, asgi, envelope, token, write_headers
from tests.test_platform_portfolio_commands import request


@pytest.fixture(autouse=True)
def refresh(monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, 'synchronize_policy_dependents', lambda *a, **k: {'status': 'complete'})
    monkeypatch.setattr(sync, 'synchronize_portfolio_dependents', lambda *a, **k: {'status': 'complete'})


@pytest.fixture
def decision(temp_db):
    value=envelope('DECISION');value['body'].update(intention='BUY',ticker='QQQM')
    key=core.record(OWNER,value,writes_enabled=True)['receipt']['facts']['event_id']
    core.record(OWNER,envelope(),writes_enabled=True)
    return {'kind':'DECISION_EVENT','event_id':key}


def save(value,guard=lambda _: {'test':True}):
    return commands.execute(OWNER,value,writes_enabled=True,new_record_guard=guard)


def link(target, operation='LINK'):
    current=manage.read_target(target);event=current['value']
    if operation=='LINK':
        t=decisions.list_records({'event_id':target['event_id']},trades=True)['items'][0]
        previous=next((x for x in reversed(event['trade_link_history']) if x['trade_id']==t['id']),None)
        body=dict(event_id=target['event_id'],trade_id=t['id'],operation='LINK',expected_link_id=previous['id'] if previous else None,expected_trade_sha256=t['sha256'],memo='명세 대조')
    else:
        previous=event['active_trade_links'][0]
        body=dict(event_id=target['event_id'],trade_id=previous['trade_id'],operation='UNLINK',expected_link_id=previous['id'],memo='정정 이력 보존')
    return request('DECISION_TRADE_LINK',target,body)


def review(target,**changes):
    current=manage.read_target(target);last=current['value']['latest_review']
    body=dict(event_id=target['event_id'],review_date=database.kst_today().isoformat(),process_grade='GOOD',outcome_grade='BAD',
              process_note='규칙과 정보를 확인',outcome_note='관찰 결과 손실',metric='NONE',expected_review_id=last['id'] if last else None,
              expected_links_sha256=current['active_links_sha256'])
    return request('DECISION_REVIEW_RECORD',target,{**body,**changes})


def example(target,mode):
    if mode=='UNLINK':save(link(target))
    return review(target) if mode=='REVIEW' else link(target,mode)


@pytest.mark.parametrize('mode',['LINK','UNLINK','REVIEW'])
def test_pure_preview_atomic_audit_receipt_effect_and_exact_replay(temp_db,decision,mode,monkeypatch):
    import analyzers.mutation_sync as sync
    value=example(decision,mode)
    monkeypatch.setattr(sync,'synchronize_policy_dependents',lambda:pytest.fail('no policy refresh'))
    monkeypatch.setattr(sync,'synchronize_portfolio_dependents',lambda *a:pytest.fail('no financial refresh'))
    before=Path(temp_db.path).read_bytes();state=token()
    p=manage.preview({k:v for k,v in value.items() if k not in {'contract_version','confirmed','request_id'}})
    assert p['scope']=='NONE' and Path(temp_db.path).read_bytes()==before
    result=save(value)
    assert result['receipt']['saved'] and not result['receipt']['facts']['execution_authority']
    assert result['receipt']['derived_state_at_commit']=='NOT_REQUIRED' and token()==state
    assert commands.get_effect(OWNER,value['request_id'])['status']=='complete'
    assert core.get_receipt(OWNER,value['request_id'])==result['receipt']
    after=Path(temp_db.path).read_bytes()
    assert save(value,lambda _:pytest.fail('replay admission'))['replayed']
    assert Path(temp_db.path).read_bytes()==after
    with database.db_session() as con:
        audit=con.execute('SELECT before_json,after_json FROM platform_command_audit WHERE request_id=?',(value['request_id'],)).fetchone()
        assert json.loads(audit[0])==json.loads(core.canonical(p['before']))
        assert json.loads(audit[0])!=json.loads(audit[1])
        assert commands.find(con,OWNER,value['request_id'])


@pytest.mark.parametrize('mode',['LINK','UNLINK','REVIEW'])
@pytest.mark.parametrize('failure',['admission','receipt','audit'])
def test_last_gate_receipt_or_audit_failure_rolls_back_entire_journal(temp_db,decision,mode,failure):
    value=example(decision,mode)
    if failure!='admission':
        table='platform_command_'+failure
        with database.db_session(write=True) as con:
            con.execute(f"CREATE TRIGGER fail_command BEFORE INSERT ON {table} BEGIN SELECT RAISE(ABORT,'fixture'); END")
    before=Path(temp_db.path).read_bytes();calls=[]
    def guard(con):
        calls.append(1)
        if len(calls)==2 and failure=='admission':raise core.APIError('BACKUP_NOT_READY','expired',503)
        return {'test':True}
    with pytest.raises((core.APIError,sqlite3.IntegrityError)):
        save(value,guard)
    assert Path(temp_db.path).read_bytes()==before


def test_changed_deleted_trade_unlink_keeps_original_snapshot_and_reviews(temp_db,decision):
    value=link(decision);save(value)
    initial=manage.read_target(decision)['value'];trade_id=value['body']['trade_id']
    save(review(decision))
    with database.db_session(write=True) as con:con.execute('UPDATE trades SET quantity=9 WHERE id=?',(trade_id,))
    changed=manage.read_target(decision)['value']
    assert changed['active_trade_links'][0]['ledger_state']=='CHANGED'
    assert changed['latest_review']['trade_links_at_review'][0]['ledger_state']=='MATCH'
    with database.db_session(write=True) as con:con.execute('DELETE FROM trades WHERE id=?',(trade_id,))
    assert manage.read_target(decision)['value']['active_trade_links'][0]['ledger_state']=='DELETED'
    save(link(decision,'UNLINK'))
    after=manage.read_target(decision)['value']
    assert not after['active_trade_links'] and len(after['trade_link_history'])==2
    assert after['trade_link_history'][0]==initial['trade_link_history'][0]
    assert after['trade_link_history'][1]['trade_snapshot']['quantity']==2
    assert after['sha256']==initial['sha256'] and after['thesis']==initial['thesis']
    assert save(value)['replayed']


@pytest.mark.parametrize('mode',['LINK','REVIEW'])
def test_legacy_child_change_invalidates_target_even_with_same_global_state(temp_db,decision,mode):
    value=example(decision,mode);state=token()
    journal.record_review(**review(decision)['body'])
    assert token()==state
    with pytest.raises(core.APIError) as err:save(value)
    assert err.value.code=='STALE_TARGET'


def test_review_link_hash_and_latest_id_rechecked_even_after_target_refresh(temp_db,decision):
    old=review(decision)
    save(link(decision))
    fresh=request(old['command'],decision,old['body'])
    with pytest.raises(core.APIError) as err:save(fresh)
    assert err.value.code=='STALE_TARGET'
    first=save(review(decision))
    fresh=review(decision,expected_review_id=None)
    with pytest.raises(core.APIError) as err:save(fresh)
    assert err.value.code=='STALE_TARGET' and first['receipt']['facts']['review_id']>0


@pytest.mark.parametrize('change',[{'trade_id':True},{'expected_link_id':True},{'event_id':'de_'+'0'*32},
    {'operation':'연결'},{'expected_trade_sha256':'0'*64},{'trade_id':999999},{'memo':None}])
def test_invalid_link_does_not_create_any_receipt(temp_db,decision,change):
    value=link(decision);value['body'].update(change)
    with pytest.raises(core.APIError):save(value)
    assert temp_db.count('decision_trade_link')==temp_db.count('platform_command_receipt')==0


@pytest.mark.parametrize('change',[{'process_grade':'great'},{'outcome_grade':'BAD','outcome_note':''},
    {'expected_review_id':True},{'expected_links_sha256':'x'},{'metric':'NONE','metric_value':0},
    {'metric':'RETURN_PCT','metric_value':True},{'review_date':'2099-01-01'},{'review_date':'2020-01-01'}])
def test_invalid_review_does_not_create_any_receipt(temp_db,decision,change):
    with pytest.raises(core.APIError):save(review(decision,**change))
    assert temp_db.count('decision_review')==temp_db.count('platform_command_receipt')==0


@pytest.mark.parametrize('value',[0,-12.5])
def test_signed_and_zero_user_measurement_retains_declared_authority(temp_db,decision,value):
    day=database.kst_today().isoformat()
    save(review(decision,metric='RETURN_PCT',metric_value=value,measurement_start=day,measurement_end=day,source_ref='증권사 조회 참고'))
    current=manage.read_target(decision)['value']['latest_review']
    assert current['measurement']['value']==value
    assert current['measurement']['authority']=='USER_DECLARED_NOT_CALCULATED_OR_ATTRIBUTED'
    save(review(decision,process_grade='UNRATED',outcome_grade='UNRATED',process_note='',outcome_note=''))
    now=manage.read_target(decision)['value']
    assert len(now['review_history'])==2 and now['latest_review']['supersedes_review_id']==current['id']
    assert now['review_history'][0]==current


def test_large_immutable_history_is_bound_by_compact_audit_without_new_schema(temp_db,decision):
    for _ in range(9):journal.record_review(**review(decision,process_note='가'*16000,outcome_note='나'*16000)['body'])
    state=manage.read_target(decision)
    assert len(core.canonical(state['value']))>262144
    save(review(decision))
    with database.db_session() as con:
        before,after=con.execute('SELECT before_json,after_json FROM platform_command_audit ORDER BY rowid DESC LIMIT 1').fetchone()
        assert max(len(before),len(after))<262144
        assert json.loads(after)['review_history_count']==10
        assert 'trade_links_at_review' not in json.loads(after)['latest_review']
    assert len(manage.read_target(decision)['value']['review_history'])==10


def test_ro_paging_and_exact_candidate_hashes(temp_db,decision):
    day=database.kst_today().isoformat()
    with journal._write_session() as con:
        for i in range(51):journal.record_decision_in_transaction(con,decision_date=day,intention='HOLD',timing='CONTEMPORANEOUS',topic='actions',thesis=f'판단 {i}')
    before=Path(temp_db.path).read_bytes()
    a=decisions.list_records({});b=decisions.list_records({'offset':'50'})
    assert a['matched_count']==52 and len(a['items'])==50 and len(b['items'])==2
    assert {r['event_id'] for r in a['items']}.isdisjoint({r['event_id'] for r in b['items']})
    rows=decisions.list_records({'event_id':decision['event_id']},trades=True)['items']
    assert len(rows)==1 and rows[0]['ticker']=='QQQM'
    with database.db_session() as con:assert rows[0]['sha256']==journal.digest(journal._trade(con,rows[0]['id']))
    assert Path(temp_db.path).read_bytes()==before
    with pytest.raises(core.APIError):decisions.list_records({'offset':'-1'})
    with pytest.raises(core.APIError):decisions.list_records({'ticker':"A';DROP"})


def test_authenticated_ro_routes_and_preview_when_writes_disabled(temp_db,decision):
    app=create_app(AccessPolicy(OWNER,ORIGIN),writes_enabled=False)
    assert asgi(app,'/api/v1/manage/decisions',headers=[])[0]==401
    assert asgi(app,'/api/v1/manage/decisions',headers=write_headers())[0]==200
    async def query_app(scope,receive,send):
        return await app({**scope,'query_string':('event_id='+decision['event_id']).encode()},receive,send)
    assert asgi(query_app,'/api/v1/manage/decision-trades',headers=write_headers())[0]==200
    value=review(decision);preview={k:v for k,v in value.items() if k not in {'request_id','confirmed','contract_version'}}
    before=Path(temp_db.path).read_bytes()
    assert asgi(app,'/api/v1/command-preview',method='POST',headers=write_headers(),body=json.dumps(preview).encode())[0]==200
    assert asgi(app,'/api/v1/commands',method='POST',headers=write_headers(),body=json.dumps(value).encode())[0]==403
    assert Path(temp_db.path).read_bytes()==before
