"""Original receipts stay immutable; migration 14 is additive and opt-in."""
import json
from pathlib import Path
import sqlite3
import uuid

import pytest
import database
import platform_api_core as core
import platform_commands as commands
import platform_effects as effects
from schema_migrations import MIGRATIONS, apply_migrations
from tests.test_platform_api import OWNER, ORIGIN, envelope, token, asgi, write_headers
from tests.test_platform_commands import admitted, request
from tests.test_platform_effect_recovery import retry_body
from platform_api import AccessPolicy, create_app


@pytest.mark.parametrize('operation',['TRADE','CASH','DECISION'])
def test_original_receipts_recover_without_recreating_financial_facts(temp_db,monkeypatch,operation):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync,'synchronize_portfolio_dependents',lambda *a,**k:{'status':'partial'})
    original=core.record(OWNER,envelope(operation),writes_enabled=True,new_record_guard=admitted)['receipt']
    source=original['request_id']
    with database.db_session() as con:
        before={table:con.execute('SELECT * FROM '+table).fetchall() for table in
                ('trades','manual_indicators','decision_event','platform_record_receipt','platform_command_receipt')}
    if operation=='DECISION':
        assert commands.get_effect(OWNER,source)['scope']=='NONE'
        with pytest.raises(core.APIError) as error:
            effects.retry(OWNER,source,retry_body(source),writes_enabled=True,new_record_guard=admitted)
        assert error.value.code=='REFRESH_NOT_REQUIRED'
        return
    calls=[]
    def refresh(*a,**k):calls.append((a,k));return {'status':'complete'}
    monkeypatch.setattr(sync,'synchronize_portfolio_dependents',refresh)
    body=retry_body(source)
    result=effects.retry(OWNER,source,body,writes_enabled=True,new_record_guard=admitted)
    assert result['refresh']['status']=='complete' and calls==[((None,),{})]
    assert effects.retry(OWNER,source,body,writes_enabled=True,new_record_guard=lambda _:pytest.fail('no replay guard'))['replayed']
    assert len(calls)==1
    with database.db_session() as con:
        assert before=={table:con.execute('SELECT * FROM '+table).fetchall() for table in before}
    assert effects.get_retry(OWNER,source,body['retry_request_id'])['refresh']==result['refresh']


def test_v13_remains_usable_without_14_and_old_outcomes_remain_unknown(temp_db,monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync,'synchronize_portfolio_dependents',lambda *a,**k:{'status':'complete'})
    with database.db_session(write=True) as con:
        from broker_fx_schema import STATEMENTS as fx
        for statement in reversed(fx):
            parts=statement.split()
            con.execute(f"DROP {parts[1]} {parts[2]}")
        con.execute("DELETE FROM schema_migrations WHERE version=18")
        from broker_toss_trade_schema import STATEMENTS as toss
        for statement in reversed(toss):
            parts=statement.split()
            con.execute(f"DROP {parts[1]} {parts[2]}")
        from broker_trade_import_schema import STATEMENTS
        for statement in reversed(STATEMENTS):
            parts = statement.split()
            con.execute(f"DROP {parts[1]} {parts[2]}")
        for trigger in ("broker_dividend_trade_no_update", "broker_dividend_trade_no_delete",
                        "broker_dividend_trade_no_replace"):
            con.execute(f"DROP TRIGGER {trigger}")
        con.execute("DROP TABLE broker_dividend_event")
        con.execute("DROP TABLE broker_dividend_day")
        con.execute('DROP TABLE platform_record_effect')
        con.execute('DELETE FROM schema_migrations WHERE version>=14')
    receipt=core.record(OWNER,envelope(),writes_enabled=True)['receipt'];source=receipt['request_id']
    with pytest.raises(core.APIError) as error:commands.get_effect(OWNER,source)
    assert error.value.code=='OPTIONAL_MIGRATION_REQUIRED'
    # A v13 command's existing derived recovery is not gated by migration 14.
    command=commands.execute(OWNER,request(),writes_enabled=True,new_record_guard=admitted)['receipt']
    assert commands.get_effect(OWNER,command['request_id'])['status']=='complete'
    apply_migrations(backup=False)
    before=Path(temp_db.path).read_bytes()
    observed=commands.get_effect(OWNER,source)
    assert observed['status']=='pending' and observed['reason']=='ORIGINAL_REFRESH_NOT_RECORDED'
    assert Path(temp_db.path).read_bytes()==before and temp_db.count('platform_record_effect')==0
    assert core.get_receipt(OWNER,source)==receipt


def test_cross_format_retry_namespace_and_missing_owner_are_rejected(temp_db,monkeypatch):
    monkeypatch.setattr(effects,'refresh',lambda scope,**k:dict(status='partial',scope=scope,scopes={'PORTFOLIO':'partial','POLICY':'partial'}))
    old=core.record(OWNER,envelope(),writes_enabled=True)['receipt']['request_id']
    new=commands.execute(OWNER,request(),writes_enabled=True,new_record_guard=admitted)['receipt']['request_id']
    body=retry_body(old)
    effects.retry(OWNER,old,body,writes_enabled=True,new_record_guard=admitted)
    with pytest.raises(core.APIError) as error:
        effects.retry(OWNER,new,{**retry_body(new),'retry_request_id':body['retry_request_id']},writes_enabled=True,new_record_guard=admitted)
    assert error.value.code=='REQUEST_ID_REUSED'
    with pytest.raises(core.APIError) as error:commands.get_effect('other@example.com',old)
    assert error.value.status==404


def test_original_pending_claim_survives_final_ack_failure_and_read_only_reconnect(temp_db,monkeypatch):
    source=core.record(OWNER,envelope(),writes_enabled=True)['receipt']['request_id'];body=retry_body(source)
    calls=[]
    def guard(con):
        calls.append(1)
        if len(calls)>=3:raise core.APIError('BACKUP_NOT_READY','expired',503)
        return {}
    result=effects.retry(OWNER,source,body,writes_enabled=True,new_record_guard=guard)
    assert result['refresh']['status']=='pending'
    monkeypatch.setattr(effects,'refresh',lambda *a,**k:pytest.fail('no repeat calculation'))
    assert effects.retry(OWNER,source,body,writes_enabled=True,new_record_guard=admitted)['replayed']
    app=create_app(AccessPolicy(OWNER,ORIGIN),writes_enabled=False)
    path=f'/api/v1/receipts/{source}/effects/retries/{body["retry_request_id"]}'
    assert asgi(app,path)[0]==200
    assert asgi(app,f'/api/v1/receipts/{source}/effects/retry','POST',write_headers(),core.canonical(body).encode())[0]==403


@pytest.mark.parametrize('operation',['UPDATE','DELETE','REPLACE'])
def test_record_effect_schema_is_append_only_even_replace(temp_db,operation):
    source=core.record(OWNER,envelope(),writes_enabled=True)['receipt']['request_id']
    with database.db_session(write=True) as con:
        with pytest.raises(sqlite3.IntegrityError):
            if operation=='UPDATE':con.execute('UPDATE platform_record_effect SET status=\'complete\'')
            elif operation=='DELETE':con.execute('DELETE FROM platform_record_effect')
            else:con.execute('INSERT OR REPLACE INTO platform_record_effect SELECT * FROM platform_record_effect LIMIT 1')


def test_initial_effect_failure_rolls_back_fact_and_receipt(temp_db):
    with database.db_session(write=True) as con:
        con.execute("CREATE TRIGGER fail_effect BEFORE INSERT ON platform_record_effect BEGIN SELECT RAISE(ABORT,'fault'); END")
    with pytest.raises(sqlite3.IntegrityError):core.record(OWNER,envelope(),writes_enabled=True)
    assert temp_db.count('trades')==temp_db.count('platform_record_receipt')==0
