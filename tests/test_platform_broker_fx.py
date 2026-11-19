"""Real isolated SQLite: append-only FX, source races, owner and replay."""
from copy import deepcopy
from datetime import timedelta
import uuid

import pytest

import database
import broker_fx_read as journal
import platform_api_core as core
import platform_broker_fx as broker
import platform_commands as commands
from platform_portfolio_commands import preview as preview_command
from tests.test_broker_fx_cash import fact,ACCOUNT
from tests.test_platform_api import OWNER,token
from tests.test_platform_commands import admitted,request

REVIEW='6b579baa-e15c-4e17-82b8-30b7281a7238'


@pytest.fixture
def reviewed(temp_db,monkeypatch):
    value=fact(day=(database.kst_today()-timedelta(days=3)).isoformat())
    data=[value,'b'*64,'c'*64,'d'*64]
    monkeypatch.setattr(broker,'_load',lambda code:tuple(deepcopy(data)))
    return data


def draft(command='BROKER_FX_DAY_IMPORT'):
    value=request(command)
    value['body']={'review_id':REVIEW,'reason':'원문 정산 검토'}
    return value


def preview(value):
    return preview_command({k:value[k] for k in ('command','target','body','expected_state_token','expected_target_sha256')})


def bound(command='BROKER_FX_DAY_IMPORT'):
    value=draft(command)
    value['body']['expected_review_sha256']=preview(value)['after']['review_sha256']
    return value


def save(value,**kwargs):
    return commands.execute(OWNER,value,writes_enabled=True,new_record_guard=admitted,**kwargs)


def test_native_currency_journal_is_atomic_idempotent_and_does_not_change_usd_book(temp_db,reviewed,monkeypatch):
    value=bound();first=save(value)
    assert first['receipt']['facts']['revision']==1
    assert first['receipt']['facts']['legacy_usd_book_changed'] is False
    assert first['receipt']['derived_state_at_commit']=='NOT_REQUIRED'
    assert temp_db.count('trades')==0
    assert temp_db.count('broker_fx_day_version')==1 and temp_db.count('broker_fx_leg')==2
    assert temp_db.count('platform_command_receipt')==temp_db.count('platform_command_audit')==1
    with core.readonly_snapshot() as snapshot:
        assert journal.head(snapshot.connection,'toss',ACCOUNT,reviewed[0]['cash_day'])==first['receipt']['facts']
    monkeypatch.setattr(broker,'_load',lambda *_:pytest.fail('committed retry does not requery source'))
    replay=commands.execute(OWNER,value,writes_enabled=True,new_record_guard=lambda _:pytest.fail('replay gate'))
    assert replay['replayed'] and replay['receipt']==first['receipt']
    assert broker.read_journal()['items'][0]['totals']['USD']['net']=='200'


def test_correction_appends_new_version_and_preserves_original_legs(temp_db,reviewed):
    original=save(bound())['receipt']['facts']
    changed=deepcopy(reviewed[0]);changed['legs'][0]['amount']='201'
    changed['legs']=sorted(changed['legs'],key=core.digest);reviewed[0]=changed
    second=save(bound('BROKER_FX_DAY_REVISE'))['receipt']['facts']
    assert second['revision']==2 and second['previous_content_sha256']==original['content_sha256']
    assert temp_db.count('broker_fx_day_version')==2 and temp_db.count('broker_fx_leg')==4
    assert temp_db.count('trades')==0
    with temp_db.conn() as con:
        assert con.execute('SELECT facts_json FROM broker_fx_day_version WHERE revision=1').fetchone()[0]==core.canonical(original)


def test_duplicate_new_id_and_unchanged_revision_are_rejected(temp_db,reviewed):
    save(bound())
    with pytest.raises(core.APIError):preview(draft())
    with pytest.raises(core.APIError):preview(draft('BROKER_FX_DAY_REVISE'))
    assert temp_db.count('broker_fx_day_version')==1


def test_source_change_after_preview_or_before_commit_rolls_everything_back(temp_db,reviewed,monkeypatch):
    value=bound();reviewed[1]='e'*64
    with pytest.raises(core.APIError,match='바뀌었습니다'):save(value)
    assert temp_db.count('broker_fx_day_version')==temp_db.count('platform_command_receipt')==0
    value=bound();old_token=token()
    def changed(_):raise core.APIError('BROKER_FX_STALE_REVIEW','changed')
    monkeypatch.setattr(broker,'require_current',changed)
    with pytest.raises(core.APIError):save(value)
    assert temp_db.count('broker_fx_leg')==temp_db.count('platform_command_audit')==0
    assert token()==old_token


def test_receipt_failure_never_leaves_half_a_currency_pair(temp_db,reviewed):
    value=bound()
    with temp_db.conn() as con:
        con.execute("CREATE TRIGGER reject_fx_leg BEFORE INSERT ON broker_fx_leg WHEN NEW.ordinal=1 BEGIN SELECT RAISE(ABORT,'injected'); END")
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):save(value)
    assert temp_db.count('broker_fx_day_version')==temp_db.count('broker_fx_leg')==temp_db.count('platform_command_receipt')==0


def test_current_day_and_other_owner_correction_are_rejected(temp_db,reviewed):
    value=reviewed[0];value['cash_day']=database.kst_today().isoformat()
    with pytest.raises(core.APIError):preview(draft())
    value['cash_day']=(database.kst_today()-timedelta(days=3)).isoformat()
    save(bound());value['legs'][0]['amount']='201';value['legs'].sort(key=core.digest)
    revision=bound('BROKER_FX_DAY_REVISE')
    with pytest.raises(core.APIError):commands.execute('different@example.com',revision,writes_enabled=True,new_record_guard=admitted)
    assert temp_db.count('broker_fx_day_version')==1


def test_modified_stored_leg_is_not_presented_as_verified(temp_db,reviewed):
    save(bound())
    with temp_db.conn() as con:con.execute("UPDATE broker_fx_leg SET amount_text='999' WHERE ordinal=0")
    with pytest.raises(ValueError,match='LEG_INTEGRITY'):broker.read_journal()


def test_owner_only_reads_and_unverified_journal_returns_safe_error(temp_db,reviewed,monkeypatch):
    import json
    from platform_api import AccessPolicy,create_app
    from tests.test_platform_api import ORIGIN,asgi,write_headers
    app=create_app(AccessPolicy(OWNER,ORIGIN))
    for path in ('/api/v1/broker-fx-reviews','/api/v1/broker-fx-ledger'):
        assert asgi(app,path,headers=[(b'host',b'chronos.example.ts.net')])[0]==401
        assert asgi(app,path,headers=write_headers())[0]==200
    def corrupted():raise ValueError('PRIVATE_ACCOUNT_SENTINEL')
    monkeypatch.setattr(broker,'read_journal',corrupted)
    status,headers,payload=asgi(app,'/api/v1/broker-fx-ledger',headers=write_headers())
    assert status==503 and b'PRIVATE_ACCOUNT_SENTINEL' not in payload


def test_missing_optional_schema_does_not_write_or_disable_old_commands(temp_db,reviewed):
    from broker_fx_schema import STATEMENTS
    with temp_db.conn() as con:
        for statement in reversed(STATEMENTS):
            parts=statement.split();con.execute(f'DROP {parts[1]} {parts[2]}')
        con.execute('DELETE FROM schema_migrations WHERE version=18')
    with pytest.raises(core.APIError) as error:preview(draft())
    assert error.value.code=='OPTIONAL_MIGRATION_REQUIRED'
    assert broker.read_journal()['status']=='MIGRATION_REQUIRED'


def test_recorded_unchanged_day_survives_old_raw_horizon_but_disappearance_is_held(temp_db,reviewed,monkeypatch,tmp_path):
    save(bound())
    day=reviewed[0]['cash_day'];entry={'account_uuid':ACCOUNT,'account_scope_sha256':'a'*64}
    config={'first_day':day,'accounts':{'meritz':entry,'toss':entry}}
    cells=[{'resource':provider+'.fx','day':day,'selected':{'rows':[{'net_amount':'200'}] if provider=='toss' else []},
        'latest_attempt':{'status':'COMPLETE'}} for provider in ('meritz','toss')]
    monkeypatch.setattr('broker_rollforward_store.load_published',lambda:(None,{'merged':{'days':cells}},True))
    monkeypatch.setattr(broker.state,'_root',lambda *a,**k:tmp_path)
    monkeypatch.setattr(broker.state,'_read_bound',lambda *a,**k:b'seed')
    scopes=[{'scope':{'resource':name,'account_scope_sha256':'a'*64}} for name in ('meritz.fx','meritz.transactions','toss.fx')]
    monkeypatch.setattr(broker.state,'_load_seed',lambda *a:('b'*64,scopes))
    monkeypatch.setattr('broker_fx_source.published_projection',lambda *a:'c'*64)
    monkeypatch.setattr('broker_fx_source.load_day',lambda *a:pytest.fail('stable day does not require old raw replay'))
    assert broker.load_reviews(config)==({},0,1)
    monkeypatch.setattr('broker_fx_source.published_projection',lambda *a:'e'*64)
    monkeypatch.setattr('broker_fx_source.load_day',lambda *a:(None,'f'*64,'e'*64))
    assert broker.load_reviews(config)==({},1,0)
    assert temp_db.count('broker_fx_day_version')==1
    scopes[-1]['scope']['account_scope_sha256']='d'*64
    with pytest.raises(ValueError,match='SOURCE_ACCOUNT'):broker.load_reviews(config)


def test_positive_candidate_uses_the_outer_preview_snapshot_and_posts_once(temp_db, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from broker_fx_worker import post_verified_initials

    value = fact(day=(database.kst_today() - timedelta(days=3)).isoformat())
    day = value["cash_day"]
    account = {key: value[key] for key in ("account_uuid", "account_scope_sha256")}
    config = {"first_day": day, "automatic_initial_records": True,
              "accounts": {"meritz": account, "toss": account}}
    enrollment = tmp_path / "enrollment.json"
    enrollment.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(broker, "CONFIG", enrollment)
    monkeypatch.setattr(broker, "read_enrollment", lambda: config)
    monkeypatch.setattr(broker.state, "_root", lambda *a, **k: tmp_path)
    monkeypatch.setattr(broker.state, "_read_bound", lambda *a, **k: b"fixture")
    scopes = [{"scope": {"resource": resource, "account_scope_sha256": account["account_scope_sha256"]}}
              for resource in ("meritz.fx", "meritz.transactions", "toss.fx")]
    monkeypatch.setattr(broker.state, "_load_seed", lambda *a: ("b" * 64, scopes))
    cells = [{"resource": "toss.fx", "day": day, "selected": {"rows": [{"net_amount": "200"}]},
              "latest_attempt": {"status": "COMPLETE"}}]
    monkeypatch.setattr("broker_rollforward_store.load_published", lambda: (None, {"merged": {"days": cells}}, True))
    monkeypatch.setattr("broker_fx_source.published_projection", lambda *a: "c" * 64)
    monkeypatch.setattr("broker_fx_source.load_day", lambda *a: (value, "b" * 64, "c" * 64))
    monkeypatch.setattr("server_runtime.load", lambda: {"writes_enabled": True, "owner_login": OWNER})
    monkeypatch.setattr("server_runtime.writer_gate", lambda _: SimpleNamespace(require_ready=admitted))

    pending = draft()
    pending["body"]["review_id"] = broker.review_id("toss", account, day)
    assert preview(pending)["after"]["totals"]["USD"]["net"] == "200"
    assert temp_db.count("broker_fx_day_version") == 0
    first = post_verified_initials()
    again = post_verified_initials()
    assert first["status"] == again["status"] == "COMPLETE"
    assert first["stored"] == 1 and again["stored"] == 0 and again["already_recorded"] == 1
    assert temp_db.count("broker_fx_day_version") == 1
    assert temp_db.count("broker_fx_leg") == 2
    assert temp_db.count("trades") == 0
