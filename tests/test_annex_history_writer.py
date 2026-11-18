"""Long replay, normalized storage, explicit migration and lease-bound writer."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import socket
import sqlite3

import pytest
import annex_history as history
import annex_history_schema as schema
import annex_sources as sources
import annex_writer as writer
import annex_journal_schema as prototype
import collect_lease
import database
from analyzers.annex_state import project
from research_observations import ResearchError, digest, encode
from schema_migrations import MIGRATIONS, apply_migrations, inspect_schema
from tests.test_annex_source_journal import seed, AT, LATER, LIMITS


@pytest.fixture
def db(tmp_path):
    con = sqlite3.connect(tmp_path/'history.db')
    seed(con)
    con.execute('BEGIN IMMEDIATE')
    schema.apply_temporary(con)
    con.commit()
    yield con
    con.close()


def candidate(con, at=AT):
    con.execute('BEGIN')
    try:
        return history.prepare(con,at,LIMITS)
    finally:
        con.rollback()


def audit(con,pin=None):
    con.execute('BEGIN')
    try:
        return history.audit(con,pin)
    finally:
        con.rollback()


def pin(receipt):
    return {'sequence':receipt['payload']['sequence'],'sha256':receipt['sha256']}


def counts(con):
    return [con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in schema.TABLES]


def test_normalization_reuses_rows_and_stream_reconstructs_identical_batch(db):
    first=candidate(db)
    history.publish_temporary(db,first)
    r1=audit(db)
    assert r1['batch']==first['batch'] and r1['checkpoint']==first['checkpoint']
    before=counts(db)
    history.publish_temporary(db,candidate(db,LATER),pin(r1['receipt']))
    after=counts(db)
    assert after[0]==before[0] and after[1:]==[2,2,1,2]
    result=audit(db,pin(r1['receipt']))
    assert result['checkpoint']['payload']['sequence']==2
    bodies=[row[0] for row in db.execute('SELECT payload_json FROM annex_shadow_batch')]
    assert all('"raw":' not in body for body in bodies)
    assert result['receipt']['payload']['stored_event_bytes'] < result['receipt']['payload']['replayed_batch_bytes']
    assert db.execute('SELECT x FROM preserved').fetchone()[0]=='original'


def test_retry_noop_source_and_head_conflict_are_atomic(db):
    first=candidate(db)
    history.publish_temporary(db,first)
    before=counts(db)
    assert history.publish_temporary(db,first)==first['checkpoint'] and counts(db)==before
    second=candidate(db,LATER)
    third=candidate(db,'2026-10-02T12:02:00+09:00')
    history.publish_temporary(db,second)
    with pytest.raises(ResearchError,match='HEAD_CHANGED'):
        history.publish_temporary(db,third)
    before=counts(db)
    later=candidate(db,'2026-10-02T12:03:00+09:00')
    db.execute("UPDATE portfolio_etf SET price=price+1 WHERE date='2026-10-01'");db.commit()
    with pytest.raises(ResearchError,match='SOURCE_CHANGED'):
        history.publish_temporary(db,later)
    assert counts(db)==before and not db.in_transaction


@pytest.mark.parametrize('table',schema.TABLES)
@pytest.mark.parametrize('op',['UPDATE','DELETE','REPLACE'])
def test_all_publication_history_is_immutable(db,table,op):
    history.publish_temporary(db,candidate(db))
    before=counts(db)
    if op=='REPLACE':
        sql=f'INSERT OR REPLACE INTO {table} SELECT * FROM {table}'
    elif op=='UPDATE':
        sql=f'UPDATE {table} SET sha256=sha256'
    else:
        sql=f'DELETE FROM {table}'
    with pytest.raises(sqlite3.DatabaseError):
        db.execute(sql)
    db.rollback()
    assert counts(db)==before


def test_missing_schema_or_altered_guard_refuses_reads(db):
    db.execute('DROP TRIGGER annex_shadow_publication_no_delete');db.commit()
    with pytest.raises(ResearchError,match='SCHEMA_UNAVAILABLE'):
        audit(db)


def test_external_pin_rejects_rewrite_and_truncation(db):
    history.publish_temporary(db,candidate(db))
    trusted=pin(audit(db)['receipt'])
    bad={**trusted,'sha256':'a'*64}
    with pytest.raises(ResearchError,match='PIN_MISMATCH'):
        audit(db,bad)
    with pytest.raises(ResearchError,match='TRUNCATED'):
        audit(db,{**trusted,'sequence':2})
    # A privileged offline restoration can reinstate correct schema guards, yet
    # changing a self-consistent publication must still fail the external pin.
    db.execute('DROP TRIGGER annex_shadow_publication_no_update')
    row=db.execute('SELECT sha256,checkpoint_sha256,payload_json FROM annex_shadow_publication').fetchone()
    import json
    body=json.loads(row[2]);body['published_at']=LATER
    db.execute('UPDATE annex_shadow_publication SET sha256=?,payload_json=?',(digest(body),encode(body).decode()))
    statement=next(s for s in schema.STATEMENTS if s.startswith('CREATE TRIGGER annex_shadow_publication_no_update '))
    db.execute(statement);db.commit()
    assert audit(db)['checkpoint']  # Replayed source/state alone cannot detect this receipt rewrite.
    with pytest.raises(ResearchError,match='PIN_MISMATCH'):
        audit(db,trusted)


def test_rehashed_state_is_recomputed_even_without_external_pin(db):
    history.publish_temporary(db,candidate(db))
    db.execute('DROP TRIGGER annex_shadow_checkpoint_no_update')
    row=db.execute('SELECT payload_json FROM annex_shadow_checkpoint').fetchone()
    import json
    body=json.loads(row[0]);body['market_state']='Red'
    db.execute('UPDATE annex_shadow_checkpoint SET sha256=?,payload_json=?',(digest(body),encode(body).decode()))
    db.execute(next(s for s in schema.STATEMENTS if s.startswith('CREATE TRIGGER annex_shadow_checkpoint_no_update ')))
    db.commit()
    with pytest.raises(ResearchError,match='REPLAY_MISMATCH'):
        audit(db)


def test_migration_10_is_optional_v9_unchanged_and_explicit(temp_db,monkeypatch,tmp_path):
    path=tmp_path/'v9.db';sqlite3.connect(path).close()
    monkeypatch.setattr(database,'DB_PATH',str(path));database.init_db()
    apply_migrations(backup=False,migrations=MIGRATIONS[:9])
    before=path.read_bytes()
    con=sqlite3.connect(path)
    status=inspect_schema(con)
    assert status.compatible and status.current_version==9 and status.pending_versions==(10,11,12,13,14,15,16,17,18)
    assert not schema.installed(con)
    old=con.execute('SELECT * FROM schema_migrations ORDER BY version').fetchall()
    con.close();assert path.read_bytes()==before
    result=apply_migrations(backup=False,migrations=MIGRATIONS[:10])
    assert result.current_version==10 and result.pending_versions==()
    con=sqlite3.connect(path)
    assert old==con.execute('SELECT * FROM schema_migrations WHERE version<=9 ORDER BY version').fetchall()
    assert not schema.validate(con) and counts(con)==[0,0,0,0,0]
    assert con.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    con.close()


def test_migration_1_through_9_checksums_are_frozen():
    # Freeze against the already deployed registry rather than regenerating a baseline.
    expected=['dfcf86a6d936c65d941f4f7739da601cd0fd24d9b39283c895d928b63c910d0b', 'ddf2c9d635270333a23f12c01c2ee47c573c2e90a64861b13f613e6f814bec21', '5c2a585e2afa33bf10b14ae29457438596b786be8d1d800b4e2bebf2c5a90758', '8bc214d640c4c0d0a63d5b5ff448851ded5be6fa12f056a6d538d311662c0cda', '6dbbce9f8918467fc1cd8e80b9b140f686a02dceeec181523a86de98a939e6f6', 'ab1b0f9b9f4f8f3cca1e31938b434e918b5dc494d097d3bbbbc3a599b5fa53de', 'c0838af44b7bf0be72db48fa0d89071fd089296330b74190004863681a6feeea', '5b668f421976f0c407cb5073fd4e8a4afd838cc62bfd9c67787e0c3e6161af4f', '5c567a5851a78bc319ff94682bbd9eb489523895366c62c07bed22f69cd9bc2a']
    assert [m.checksum for m in MIGRATIONS[:9]]==expected


def test_temporary_profile_and_registered_history_can_coexist(temp_db):
    con=sqlite3.connect(temp_db.path);con.execute('BEGIN IMMEDIATE')
    prototype.apply_temporary(con);con.commit()
    assert not prototype.validate(con) and not schema.validate(con)
    assert inspect_schema(con).compatible
    con.close()


@pytest.fixture
def lease_db(temp_db,monkeypatch):
    # Copy fixed source rows into a fully bootstrapped, registered temporary DB.
    src=sqlite3.connect(':memory:');seed(src)
    con=sqlite3.connect(temp_db.path)
    for table,columns in sources.COLUMNS.items():
        rows=src.execute(f"SELECT {','.join(columns)} FROM {table}").fetchall()
        if table=='collection_run':
            columns=(*columns,'source','hostname','pid','db_path','lease_status','exit_code')
            rows=[(*r,'test',socket.gethostname(),os.getpid(),temp_db.path,'acquired',0) for r in rows]
        con.executemany(f"INSERT INTO {table}({','.join(columns)}) VALUES({','.join('?' for _ in columns)})",rows)
    src.close();con.commit()
    monkeypatch.setattr(collect_lease,'expected_writer_host',socket.gethostname)
    token=collect_lease.acquire_collect_lease(source='test',run_id='run-1',now=datetime(2026,10,2,9,0,1,tzinfo=timezone(timedelta(hours=9))),ttl_sec=4*3600)
    monkeypatch.setattr(writer,'_now',lambda:datetime.fromisoformat(LATER))
    yield con,token
    con.close()


def test_real_lease_guard_publication_and_noop_without_lease_mutation(lease_db):
    con,token=lease_db;first=candidate(con)
    lease_before=con.execute('SELECT * FROM collect_lease').fetchall()
    checkpoint=writer.publish_shadow(con,first,token)
    assert checkpoint==first['checkpoint']
    before=counts(con)
    assert writer.publish_shadow(con,first,token)==checkpoint and counts(con)==before
    assert con.execute('SELECT * FROM collect_lease').fetchall()==lease_before
    result=audit(con)
    assert result['receipt']['payload']['scope']=='FULL_SHADOW_REPLAY_ONLY'
    import json
    publication=json.loads(con.execute('SELECT payload_json FROM annex_shadow_publication').fetchone()[0])
    assert publication['writer']['owner_id']==token.owner_id and publication['writer']['run_id']=='run-1'
    assert publication['production_connected'] is False


@pytest.mark.parametrize('mutation,error',[
    ("UPDATE collect_lease SET owner_id='other'",'LEASE_LOST'),
    ("UPDATE collect_lease SET expires_at='2026-10-02T12:00:00+09:00'",'LEASE_LOST'),
    ("UPDATE collect_lease SET heartbeat_at='2026-10-02T12:02:00+09:00'",'LEASE_LOST'),
    ("UPDATE collection_run SET finished_at='2026-10-02T12:01:00+09:00'",'UNFINISHED_OR_FUTURE'),
    ("UPDATE collection_run SET run_id='other'",'RUN_CHANGED'),
    ("UPDATE schema_migrations SET checksum='wrong' WHERE version=10",'MIGRATION_REQUIRED'),
    ("UPDATE collection_run SET hostname='other'",'RUN_IDENTITY'),
    ("UPDATE collection_run SET source='scheduler'",'RUN_IDENTITY'),
    ("UPDATE collection_run SET db_path='other.db'",'RUN_IDENTITY'),
])
def test_writer_rejects_lease_run_and_migration_drift_atomically(lease_db,mutation,error):
    con,token=lease_db
    con.execute(mutation);con.commit()
    # Finished-run drift is carried in the sealed candidate, not merely caught as source change.
    first=candidate(con)
    before=counts(con)
    with pytest.raises(ResearchError,match=error):
        writer.publish_shadow(con,first,token)
    assert counts(con)==before and not con.in_transaction


def test_writer_expiry_after_replay_rolls_back_every_table(lease_db,monkeypatch):
    con,token=lease_db;first=candidate(con)
    moments=iter([datetime.fromisoformat(LATER),datetime.fromisoformat('2026-10-02T13:01:00+09:00')])
    monkeypatch.setattr(writer,'_now',lambda:next(moments))
    before=counts(con)
    with pytest.raises(ResearchError,match='LEASE_LOST'):
        writer.publish_shadow(con,first,token)
    assert counts(con)==before and not con.in_transaction


def test_writer_secondary_and_wrong_connection_reject(lease_db,db,monkeypatch):
    con,token=lease_db
    with pytest.raises(ResearchError,match='WRITER_TARGET'):
        writer.publish_shadow(db,candidate(db),token)
    monkeypatch.setenv('CHRONOS_FORCE_READ_ONLY','1')
    with pytest.raises(collect_lease.WriterHostMismatch):
        writer.publish_shadow(con,candidate(con),token)
    assert counts(con)==[0,0,0,0,0]


def test_writer_attached_database_cannot_publish(lease_db,tmp_path):
    con,token=lease_db;first=candidate(con)
    # The suite authorizer can verify literal paths before SQLite opens them.
    attached = str(tmp_path/'extra.db').replace("'", "''")
    con.execute(f"ATTACH DATABASE '{attached}' AS extra")
    with pytest.raises(ResearchError,match='WRITER_TARGET'):
        writer.publish_shadow(con,first,token)
    assert counts(con)==[0,0,0,0,0]


def test_501_event_replay_exceeds_old_limit_without_aggregate_payload_capture(tmp_path):
    con=sqlite3.connect(tmp_path/'long.db');seed(con)
    # Quality-blocked synthetic history tests storage/replay capacity, not real OOS.
    con.execute('DELETE FROM market_indicators');con.execute('DELETE FROM indicator_meta');con.execute('DELETE FROM portfolio_etf')
    con.execute("INSERT INTO indicator_meta VALUES('2026-10-01','ICSA','fixture','ICSA','2026-09-26','2026-10-02T09:00:00+09:00','run-1','failed',NULL,?)",('x'*23000,))
    con.commit();con.execute('BEGIN IMMEDIATE');schema.apply_temporary(con);con.commit()
    con.execute('BEGIN')
    raw=sources.capture_raw(con,AT);con.rollback()
    previous=None
    con.execute('BEGIN IMMEDIATE')
    for index in range(501):
        at=(datetime.fromisoformat(AT)+timedelta(seconds=index)).isoformat()
        batch=sources.build_batch(raw,at,LIMITS)
        checkpoint=project(previous,batch['payload']['snapshot']);p=checkpoint['payload']
        # Bulk fixture construction avoids O(n squared) candidate publication.
        for r in batch['records']:
            history._insert(con,'annex_shadow_record',(r['sha256'],r['kind'],encode(r['payload']).decode()))
        history._insert(con,'annex_shadow_batch',(batch['sha256'],at,batch['payload']['source_sha256'],encode(history.pack(batch)).decode()))
        history._insert(con,'annex_shadow_checkpoint',(checkpoint['sha256'],p['rules_sha256'],p['sequence'],at,p['previous_sha256'],batch['sha256'],encode(p).decode()))
        publication={'contract':history.PUBLICATION_CONTRACT,'checkpoint_sha256':checkpoint['sha256'],'batch_sha256':batch['sha256'],'writer':{'mode':'TEMP_TEST',**dict.fromkeys(('owner_id','run_id','source','hostname','pid','acquired_at'))},'published_at':at,'scope':'SHADOW_ONLY','execution_authority':False,'production_connected':False}
        history._insert(con,'annex_shadow_publication',(digest(publication),checkpoint['sha256'],encode(publication).decode()))
        if previous:
            con.execute('UPDATE annex_shadow_head SET sha256=?,sequence=?',(checkpoint['sha256'],p['sequence']))
        else:
            con.execute('INSERT INTO annex_shadow_head VALUES(?,?,?)',(p['rules_sha256'],checkpoint['sha256'],1))
        previous=checkpoint
    con.commit()
    before=con.total_changes
    con.execute('PRAGMA query_only=ON')
    result=audit(con)
    assert result['checkpoint']==previous and result['receipt']['payload']['sequence']==501
    assert result['receipt']['payload']['replayed_batch_bytes'] > 8_000_000
    assert result['receipt']['payload']['stored_event_bytes'] < 8_000_000
    assert counts(con)[0]==4 and con.total_changes==before
    assert result['checkpoint']['payload']['market_state']=='BLOCKED_DATA'
    assert audit(con,pin(result['receipt']))==result
    con.close()


def test_normalized_batch_parent_guard_and_publication_link_work_with_foreign_keys_off(db):
    b=candidate(db)['batch']
    packed=history.pack(b)
    with pytest.raises(sqlite3.DatabaseError,match='SOURCE_RECORD_MISSING'):
        db.execute('INSERT INTO annex_shadow_batch VALUES(?,?,?,?)',(b['sha256'],AT,b['payload']['source_sha256'],encode(packed).decode()))
    db.rollback()
    with pytest.raises(sqlite3.DatabaseError,match='PUBLICATION_LINK'):
        db.execute('INSERT INTO annex_shadow_publication VALUES(?,?,?)',('b'*64,'a'*64,'{}'))
    db.rollback();assert counts(db)==[0,0,0,0,0]


def test_writer_uses_same_registered_shared_target_contract_in_isolation(lease_db,tmp_path,monkeypatch):
    con,_=lease_db
    root=tmp_path/'chronos-fleet-db';root.mkdir()
    isolated=root/'chronos.db';isolated.write_bytes(Path(database.DB_PATH).read_bytes())
    monkeypatch.setattr(database,'DB_PATH',str(isolated))
    shared=sqlite3.connect(isolated)
    # Remove only this test fixture's old local test lease.
    shared.execute('DELETE FROM collect_lease')
    shared.execute("UPDATE collection_run SET source='cli_manual',db_path=?",(str(isolated),));shared.commit()
    token=collect_lease.acquire_collect_lease(source='cli_manual',run_id='run-1',now=datetime(2026,10,2,9,0,1,tzinfo=timezone(timedelta(hours=9))),ttl_sec=4*3600)
    first=candidate(shared)
    with pytest.raises(ResearchError,match='TEMP_DATABASE_ONLY'):
        history.publish_temporary(shared,first)
    assert writer.publish_shadow(shared,first,token)==first['checkpoint']
    assert audit(shared)['checkpoint']==first['checkpoint']
    shared.close()


def test_two_connections_cannot_publish_a_stale_head(db):
    second=sqlite3.connect(db.execute('PRAGMA database_list').fetchone()[2])
    first=candidate(db);stale=candidate(second,LATER)
    history.publish_temporary(db,first)
    before=counts(db)
    with pytest.raises(ResearchError,match='HEAD_CHANGED'):
        history.publish_temporary(second,stale)
    assert counts(db)==before and not second.in_transaction
    second.close()


def test_registry_ddl_failure_rolls_back_and_v9_stays_compatible(temp_db,monkeypatch,tmp_path):
    from schema_migrations import Migration
    path=tmp_path/'failed-v10.db';sqlite3.connect(path).close()
    monkeypatch.setattr(database,'DB_PATH',str(path));database.init_db()
    apply_migrations(backup=False,migrations=MIGRATIONS[:9])
    before=path.read_bytes()
    def broken(con):
        schema.apply(con)
        raise RuntimeError('injected migration failure')
    bad=Migration(10,schema.NAME,schema.SQL,broken,schema.validate,required_for_runtime=False)
    with pytest.raises(RuntimeError,match='injected migration failure'):
        apply_migrations(backup=False,migrations=(*MIGRATIONS[:9],bad))
    con=sqlite3.connect(path)
    assert inspect_schema(con).compatible and inspect_schema(con).pending_versions==(10,11,12,13,14,15,16,17,18)
    assert not schema.installed(con)
    assert con.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    con.close();assert path.read_bytes()==before


def test_source_producer_change_rejects_old_history_instead_of_reseeding(db,monkeypatch):
    history.publish_temporary(db,candidate(db))
    identity=sources.producer_identity()
    identity['code']['annex_sources.py']='a'*64
    monkeypatch.setattr(sources,'producer_identity',lambda:identity)
    with pytest.raises(ResearchError,match='SOURCE_BATCH_MISMATCH'):
        audit(db)


def test_query_only_audit_and_preparation_do_not_write(db):
    history.publish_temporary(db,candidate(db))
    before=db.total_changes;db.execute('PRAGMA query_only=ON')
    result=audit(db)
    assert result['checkpoint']
    assert candidate(db,LATER)['checkpoint']['payload']['sequence']==2
    assert db.total_changes==before


def test_cli_readonly_compact_receipt_no_private_raw_export(db,tmp_path):
    import audit_annex_history as cli
    path=Path(db.execute('PRAGMA database_list').fetchone()[2])
    history.publish_temporary(db,candidate(db))
    before=path.read_bytes()
    result=cli.run(path)
    assert result['state']=='VERIFIED' and result['writes'] is False
    assert 'raw' not in str(result) and 'schemas' not in str(result)
    output=tmp_path/'receipt.json'
    assert cli.main(['--database',str(path),'--write-receipt',str(output)])==0
    saved=output.read_bytes()
    assert cli.main(['--database',str(path),'--write-receipt',str(output)])==1
    assert output.read_bytes()==saved and path.read_bytes()==before
    trusted=tmp_path/'trusted-pin.json';trusted.write_bytes(encode(pin(result['receipt'])))
    assert cli.run(path,trusted)==result


def test_cli_missing_database_does_not_create_it(tmp_path):
    import audit_annex_history as cli
    missing=tmp_path/'absent.db'
    assert cli.main(['--database',str(missing)])==1
    assert not missing.exists()



def cursor(con):
    con.execute('BEGIN')
    try:
        return history.verified_cursor(con)
    finally:
        con.rollback()


def with_cursor(con,at,verified):
    con.execute('BEGIN')
    try:
        return history.prepare(con,at,LIMITS,verified=verified)
    finally:
        con.rollback()


def test_verified_cursor_only_issues_after_full_audit_and_owned_commits_match_full_replay(db,monkeypatch):
    with pytest.raises(ResearchError,match='CURSOR_ISSUER'):
        history.VerifiedCursor(None,db,{})
    verified=cursor(db)
    real=history.audit
    def no_old_replay(*args,**kwargs):
        raise AssertionError('verified same-connection prefix should not be replayed again')
    monkeypatch.setattr(history,'audit',no_old_replay)
    for at in (AT,LATER,'2026-10-02T12:02:00+09:00'):
        item=with_cursor(db,at,verified)
        assert history.publish_temporary(db,item,verified=verified)==item['checkpoint']
    monkeypatch.setattr(history,'audit',real)
    assert verified.receipt==audit(db)['receipt']
    returned=verified.receipt;returned['payload']['sequence']=999
    assert verified.receipt['payload']['sequence']==3


def test_verified_cursor_external_write_or_local_rollback_requires_reaudit(db):
    history.publish_temporary(db,candidate(db))
    verified=cursor(db)
    other=sqlite3.connect(db.execute('PRAGMA database_list').fetchone()[2])
    other.execute("UPDATE preserved SET x='changed'");other.commit();other.close()
    with pytest.raises(ResearchError,match='CURSOR_STALE'):
        with_cursor(db,LATER,verified)
    verified=cursor(db)
    db.execute("UPDATE preserved SET x='rolledback'");db.rollback()
    with pytest.raises(ResearchError,match='CURSOR_STALE'):
        with_cursor(db,LATER,verified)


def test_verified_cursor_cannot_move_to_other_connection_or_import_self_hash(db):
    verified=cursor(db)
    other=sqlite3.connect(db.execute('PRAGMA database_list').fetchone()[2])
    with pytest.raises(ResearchError,match='CURSOR_STALE'):
        with_cursor(other,AT,verified)
    other.close()
    with pytest.raises(ResearchError,match='CURSOR_ISSUER'):
        with_cursor(db,AT,{'receipt':verified.receipt})


def test_failed_publication_does_not_certify_cursor_advance(lease_db,monkeypatch):
    con,token=lease_db;verified=cursor(con)
    first=with_cursor(con,AT,verified)
    moments=iter([datetime.fromisoformat(LATER),datetime.fromisoformat('2026-10-02T13:01:00+09:00')])
    monkeypatch.setattr(writer,'_now',lambda:next(moments))
    with pytest.raises(ResearchError,match='LEASE_LOST'):
        writer.publish_shadow(con,first,token,verified=verified)
    assert verified.receipt is None and counts(con)==[0,0,0,0,0]
    with pytest.raises(ResearchError,match='CURSOR_STALE'):
        with_cursor(con,AT,verified)


def test_lease_writer_owned_prefix_certificate_matches_full_audit(lease_db):
    con,token=lease_db;verified=cursor(con)
    first=with_cursor(con,AT,verified)
    writer.publish_shadow(con,first,token,verified=verified)
    assert verified.receipt==audit(con)['receipt']
    # A current endpoint pin can be checked without importing arbitrary older trust.
    con.execute('BEGIN')
    try:
        history.prepare(con,LATER,LIMITS,pin(verified.receipt),verified=verified)
        with pytest.raises(ResearchError,match='PIN_REAUDIT'):
            history.prepare(con,LATER,LIMITS,{'sequence':1,'sha256':'a'*64},verified=verified)
    finally:
        con.rollback()



def test_verified_cursor_configuration_drift_requires_full_reaudit(db,monkeypatch):
    verified=cursor(db)
    identity=sources.producer_identity();identity['quality_policy_sha256']='a'*64
    monkeypatch.setattr(sources,'producer_identity',lambda:identity)
    with pytest.raises(ResearchError,match='CURSOR_STALE'):
        with_cursor(db,AT,verified)


def test_postcommit_cache_failure_keeps_successful_publication_explicit(db,monkeypatch):
    verified=cursor(db);first=with_cursor(db,AT,verified)
    real=history._stamp
    calls=0
    def fail_last(con):
        nonlocal calls
        calls+=1
        if calls>=2:
            raise sqlite3.OperationalError('injected cache error')
        return real(con)
    monkeypatch.setattr(history,'_stamp',fail_last)
    assert history.publish_temporary(db,first,verified=verified)==first['checkpoint']
    assert counts(db)[2:]==[1,1,1] and verified.receipt is None
    monkeypatch.setattr(history,'_stamp',real)
    assert audit(db)['checkpoint']==first['checkpoint']
    with pytest.raises(ResearchError,match='CURSOR_STALE'):
        with_cursor(db,LATER,verified)
