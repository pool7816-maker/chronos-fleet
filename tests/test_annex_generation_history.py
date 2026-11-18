"""Generation isolation, complete replay, normalized bytes and crash-safe writer."""
from copy import deepcopy
from datetime import datetime,timedelta
from pathlib import Path
import json
import sqlite3
import time
import pytest
import annex_generation as calculation
import annex_generation_history as history
import annex_generation_schema as schema
import annex_generation_runtime as runtime
from research_observations import ResearchError,digest,encode
from tests.test_annex_source_journal import seed,AT,LATER,LIMITS
from tests.test_annex_history_writer import lease_db

@pytest.fixture
def db(tmp_path):
    con=sqlite3.connect(tmp_path/'generations.db');seed(con)
    con.execute("UPDATE indicator_meta SET source_series='IHLIDXUS',observation_date=date(observation_date,'-1 day') WHERE keyword='INDEED_POSTINGS'")
    con.commit();con.execute('BEGIN');schema.apply_temporary(con);con.commit()
    yield con
    con.close()

@pytest.fixture
def generation():return history.descriptor(LIMITS)

RUNTIME='a'*64  # Explicit fixture manifest; live writer requires a real frozen capsule.

def candidate(con,g,at=AT,manifest=RUNTIME,verified=None):
    con.execute('BEGIN')
    try:return history.prepare(con,at,g,manifest,verified=verified)
    finally:con.rollback()

def audit(con,g,manifest=RUNTIME,pin=None,**kwargs):
    con.execute('BEGIN')
    try:return history.audit(con,g,manifest,pin,**kwargs)
    finally:con.rollback()

def counts(con):return [con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in schema.TABLES]

def pin(r):return {'sequence':r['payload']['sequence'],'sha256':r['sha256']}

def cursor(con,g,manifest=RUNTIME,p=None):
    con.execute('BEGIN')
    try:return history.verified_cursor(con,g,manifest,p)
    finally:con.rollback()


def test_normalized_generation_replay_unknown_and_duplicate_reception(db,generation):
    c=candidate(db,generation);r=history.publish_temporary(db,c)
    assert r==audit(db,generation) and r['checkpoint']==c['checkpoint']
    expected=calculation.batch(c['batch']['payload']['raw'],AT,generation['payload']['calculation_generation'])
    expected['payload']['generation']=generation['sha256'];expected['sha256']=digest(expected['payload'])
    assert r['batch']==expected
    before=counts(db)
    assert history.publish_temporary(db,candidate(db,generation,LATER))==r
    assert counts(db)==before
    assert '"raw":' not in db.execute('SELECT payload FROM agop_batch').fetchone()[0]
    assert db.execute('SELECT x FROM preserved').fetchone()[0]=='original'
    assert r['receipt']['payload']['stored_event_bytes']<r['receipt']['payload']['replayed_batch_bytes']
    unset=history.descriptor(v1_anchor={'sequence':1,'sha256':'b'*64})
    result=history.publish_temporary(db,candidate(db,unset))
    assert result['checkpoint']['payload']['latched']['indeed']=='UNKNOWN'
    assert result['checkpoint']['payload']['sequence']==1
    assert result['checkpoint']['payload']['market_state']=='BLOCKED_DATA'
    assert counts(db)[-1]==2 and audit(db,generation)==r


@pytest.mark.parametrize('table,key',[(t,'id' if t=='agop_generation' else 'generation' if t=='agop_head' else 'sha') for t in schema.TABLES])
@pytest.mark.parametrize('op',['DELETE','REPLACE','UPDATE'])
def test_append_only_guards_and_head_cas(db,generation,table,key,op):
    history.publish_temporary(db,candidate(db,generation));before=counts(db)
    sql=f'DELETE FROM {table}' if op=='DELETE' else f'UPDATE {table} SET {key}={key}' if op=='UPDATE' else f'INSERT OR REPLACE INTO {table} SELECT * FROM {table}'
    with pytest.raises(sqlite3.DatabaseError):db.execute(sql)
    db.rollback();assert counts(db)==before


def test_pin_truncation_tamper_missing_schema_and_generation_change(db,generation):
    r=history.publish_temporary(db,candidate(db,generation));p=pin(r['receipt'])
    assert audit(db,generation,pin=p)==r
    with pytest.raises(ResearchError,match='PIN_MISMATCH'):audit(db,generation,pin={**p,'sha256':'f'*64})
    with pytest.raises(ResearchError,match='TRUNCATED'):audit(db,generation,pin={**p,'sequence':2})
    wrong=deepcopy(generation);wrong['payload']['scope']='PRODUCTION';wrong['sha256']=digest(wrong['payload'])
    with pytest.raises(ResearchError,match='GENERATION_CHANGED'):audit(db,wrong)
    with pytest.raises(ResearchError,match='DESCRIPTOR_MISMATCH'):audit(db,generation,manifest='b'*64)
    with pytest.raises(ResearchError,match='BUDGET'):audit(db,generation,deadline=time.monotonic()-1)
    db.execute('DROP TRIGGER agop_record_update');db.commit()
    with pytest.raises(ResearchError,match='SCHEMA_UNAVAILABLE'):audit(db,generation)


def test_source_head_conflict_forged_candidate_and_stale_cursor_are_atomic(db,generation):
    c=candidate(db,generation);v=cursor(db,generation)
    first=history.publish_temporary(db,c,verified=v)
    db.execute("UPDATE market_indicators SET value=value+.01 WHERE keyword='MOVE'");db.commit()
    stale=candidate(db,generation,LATER)
    bad=deepcopy(stale);bad['checkpoint']['payload']['market_state']='Red';bad['checkpoint']['sha256']=digest(bad['checkpoint']['payload'])
    before=counts(db)
    with pytest.raises(ResearchError,match='CANDIDATE_MISMATCH'):history.publish_temporary(db,bad)
    assert counts(db)==before
    with pytest.raises(ResearchError,match='CURSOR_STALE'):history.publish_temporary(db,stale,verified=v)
    second=history.publish_temporary(db,stale)
    assert second['checkpoint']['payload']['sequence']==2
    db.execute("UPDATE market_indicators SET value=value+.01 WHERE keyword='MOVE'");db.commit()
    another=candidate(db,generation,'2026-10-02T12:02:00+09:00')
    another['expected_head']=first['event']['sha256']
    with pytest.raises(ResearchError,match='HEAD_CHANGED'):history.publish_temporary(db,another)
    current=candidate(db,generation,'2026-10-02T12:02:00+09:00')
    db.execute("UPDATE market_indicators SET value=value+.01 WHERE keyword='MOVE'");db.commit()
    with pytest.raises(ResearchError,match='SOURCE_CHANGED'):history.publish_temporary(db,current)
    assert counts(db)[3:]==[2,2,1]
    assert not db.in_transaction


def test_cursor_restart_requires_whole_audit_and_rejects_other_connection(db,generation):
    r=history.publish_temporary(db,candidate(db,generation));v=cursor(db,generation)
    path=db.execute('PRAGMA database_list').fetchone()[2]
    other=sqlite3.connect(path)
    try:
        with pytest.raises(ResearchError,match='CURSOR_STALE'):history.publish_temporary(other,candidate(other,generation,LATER),verified=v)
        assert audit(other,generation,pin=pin(r['receipt']))==r
        other.execute("UPDATE preserved SET x='other'");other.commit()
        with pytest.raises(ResearchError,match='CURSOR_STALE'):history.publish_temporary(db,candidate(db,generation,LATER),verified=v)
    finally:other.close()


def test_short_write_never_replays_inside_write_lock(db,generation,monkeypatch):
    c=candidate(db,generation);v=cursor(db,generation)
    monkeypatch.setattr(history,'audit',lambda *_a,**_k:(_ for _ in ()).throw(AssertionError('replay inside write')))
    r=history.publish_temporary(db,c,verified=v)
    assert r['receipt']==v.receipt
    assert history.publish_temporary(db,candidate(db,generation,LATER,verified=v),verified=v)==r


def test_late_guard_failure_rolls_back_all_normalized_tables(db,generation):
    c=candidate(db,generation);before=counts(db);calls=[]
    def guard(con,b,deadline):
        calls.append(1)
        if len(calls)==2:raise ResearchError('AGOP_FIXTURE_LEASE_EXPIRED')
        return {'mode':'TEMP_TEST',**dict.fromkeys(('owner_id','run_id','source','hostname','pid','acquired_at'))},AT
    with pytest.raises(ResearchError,match='LEASE_EXPIRED'):history._publish(db,c,guard)
    assert counts(db)==before and not db.in_transaction


def test_frozen_archive_replays_selected_version_in_fresh_readonly_process(db,generation,tmp_path,monkeypatch):
    pack=runtime.create_temporary_bundle(tmp_path/'capsule',generation)
    r=history.publish_temporary(db,candidate(db,generation,manifest=pack['sha256']))
    dbfile=Path(db.execute('PRAGMA database_list').fetchone()[2]);before=dbfile.read_bytes()
    # The current checkout's calculator cannot be used for the archived version.
    monkeypatch.setattr(history,'descriptor',lambda *_a,**_k:(_ for _ in ()).throw(AssertionError('current calculator')))
    report=runtime.audit_bundle(tmp_path/'capsule',pack['sha256'],dbfile,pin(r['receipt']),timeout_seconds=8)
    assert report['payload']['generation_sha256']==generation['sha256']
    assert report['payload']['audit_sha256']==r['receipt']['sha256']
    assert report['payload']['db_writes'] is False and dbfile.read_bytes()==before
    (tmp_path/'capsule'/'config.py').write_text('# modified',encoding='utf-8')
    with pytest.raises(ResearchError,match='CODE_CHANGED'):runtime.audit_bundle(tmp_path/'capsule',pack['sha256'],dbfile,pin(r['receipt']),timeout_seconds=8)


def test_registered_v11_lease_writer_and_precommit_expiry(lease_db,tmp_path,monkeypatch):
    import annex_generation_writer as writer
    import annex_writer as old_writer
    con,token=lease_db
    g=history.descriptor(LIMITS);pack=runtime.create_temporary_bundle(tmp_path/'writer-capsule',g)
    c=candidate(con,g,manifest=pack['sha256']);before_lease=con.execute('SELECT * FROM collect_lease').fetchall()
    # This case tests lease identity/expiry and atomic rollback, not disk speed.
    # Two complete capsule checks can exceed the production 3s on Windows.
    # Keep that production budget unchanged; use the explicit test deadline.
    r=writer.publish_shadow(con,c,token,tmp_path/'writer-capsule',deadline=time.monotonic()+30)
    assert audit(con,g,manifest=pack['sha256'])==r
    assert con.execute('SELECT * FROM collect_lease').fetchall()==before_lease
    con.execute("UPDATE market_indicators SET value=value+.01 WHERE keyword='MOVE'");con.commit()
    c=candidate(con,g,LATER,pack['sha256']);before=counts(con)
    moments=iter([datetime.fromisoformat(LATER),datetime.fromisoformat('2026-10-02T13:01:00+09:00')])
    monkeypatch.setattr(old_writer,'_now',lambda:next(moments))
    with pytest.raises(ResearchError,match='LEASE_LOST'):writer.publish_shadow(con,c,token,tmp_path/'writer-capsule',deadline=time.monotonic()+30)
    assert counts(con)==before and not con.in_transaction


def test_default_three_second_writer_keeps_hash_guards_without_reparsing(lease_db,tmp_path,monkeypatch):
    import ast
    import annex_generation_writer as writer
    con,token=lease_db
    g=history.descriptor(LIMITS);pack=runtime.create_temporary_bundle(tmp_path/'budget-capsule',g)
    c=candidate(con,g,manifest=pack['sha256'])
    parse=ast.parse
    def outside_write(*args,**kwargs):
        assert not con.in_transaction, 'dependency parsing inside write transaction'
        return parse(*args,**kwargs)
    monkeypatch.setattr(ast,'parse',outside_write)
    assert history.WRITE_SECONDS==3.0
    result=writer.publish_shadow(con,c,token,tmp_path/'budget-capsule')
    assert result['event']['payload']['sequence']==1 and not con.in_transaction


def test_501_events_stream_from_unknown_reuse_records_and_preserve_external_pin(tmp_path):
    con=sqlite3.connect(tmp_path/'long-generations.db');seed(con)
    for table in ('market_indicators','indicator_meta','portfolio_etf'):con.execute(f'DELETE FROM {table}')
    con.execute("INSERT INTO indicator_meta VALUES('2026-10-01','ICSA','fixture','ICSA','2026-09-26','2026-10-02T09:00:00+09:00','run-1','failed',NULL,?)",('x'*23000,))
    con.commit();con.execute('BEGIN');schema.apply_temporary(con);con.commit()
    g=history.descriptor();con.execute('BEGIN');raw=history.sources.capture_raw(con,AT);con.rollback()
    previous=None;event=None;con.execute('BEGIN IMMEDIATE')
    history._put(con,'agop_generation',(g['sha256'],RUNTIME,encode(g['payload']).decode()),'id')
    for i in range(501):
        at=(datetime.fromisoformat(AT)+timedelta(seconds=i)).isoformat();b=history._batch(raw,at,g)
        cp=history.project(previous,b['payload']['snapshot']);e=history._event(g,b,cp,event)
        for rec in b['records']:history._put(con,'agop_record',(rec['sha256'],rec['kind'],encode(rec['payload']).decode()))
        history._put(con,'agop_batch',(b['sha256'],g['sha256'],at,b['payload']['raw_sha256'],encode(history.pack(b)).decode()))
        history._put(con,'agop_event',(e['sha256'],g['sha256'],i+1,event,b['sha256'],encode(e['payload']).decode()))
        p={'contract':history.PUBLICATION,'generation':g['sha256'],'event':e['sha256'],'batch':b['sha256'],'writer':{'mode':'TEMP_TEST',**dict.fromkeys(('owner_id','run_id','source','hostname','pid','acquired_at'))},'published_at':at,'production_connected':False,'execution_authority':False}
        history._put(con,'agop_publication',(digest(p),e['sha256'],g['sha256'],encode(p).decode()))
        if event:con.execute('UPDATE agop_head SET sha=?,sequence=? WHERE generation=?',(e['sha256'],i+1,g['sha256']))
        else:con.execute('INSERT INTO agop_head VALUES(?,?,?)',(g['sha256'],e['sha256'],1))
        previous,event=cp,e['sha256']
    con.commit();before=con.total_changes;con.execute('PRAGMA query_only=ON');started=time.monotonic()
    r=audit(con,g);elapsed=time.monotonic()-started
    assert r['event']['sha256']==event and r['receipt']['payload']['sequence']==501
    assert r['receipt']['payload']['replayed_batch_bytes']>8_000_000
    assert r['receipt']['payload']['stored_event_bytes']<8_000_000
    assert counts(con)[1]==4 and con.total_changes==before and elapsed<history.READ_SECONDS
    assert audit(con,g,pin=pin(r['receipt']))==r
    print(json.dumps({'fixture_events':501,'replay_seconds':elapsed,'receipt':r['receipt']['payload']},ensure_ascii=False))
    con.close()


def test_optional_v11_preserves_v10_checksums_and_rollback(temp_db,tmp_path,monkeypatch):
    import database
    from schema_migrations import MIGRATIONS,Migration,apply_migrations,inspect_schema
    path=tmp_path/'v10-to-v11.db';sqlite3.connect(path).close()
    monkeypatch.setattr(database,'DB_PATH',str(path));database.init_db()
    apply_migrations(backup=False,migrations=MIGRATIONS[:10])
    con=sqlite3.connect(path);con.execute('BEGIN')
    status=inspect_schema(con)
    assert status.compatible and status.current_version==10 and status.pending_versions==(11,12,13,14,15,16,17,18)
    old=con.execute('SELECT * FROM schema_migrations ORDER BY version').fetchall()
    assert not schema.installed(con)
    con.rollback();con.close();before=path.read_bytes()
    assert MIGRATIONS[9].checksum=='4c9c5c00f3324ebd8d8694302f88eabc353757276f65314262380f4d7e602d89'
    def fail(c):
        schema.apply(c);raise RuntimeError('injected v11 failure')
    broken=Migration(11,schema.NAME,schema.SQL,fail,schema.validate,required_for_runtime=False)
    with pytest.raises(RuntimeError,match='injected v11 failure'):
        apply_migrations(backup=False,migrations=(*MIGRATIONS[:10],broken))
    assert path.read_bytes()==before
    result=apply_migrations(backup=False)
    assert result.compatible and result.current_version==MIGRATIONS[-1].version and result.pending_versions==()
    con=sqlite3.connect(path)
    assert con.execute('SELECT * FROM schema_migrations WHERE version<=10 ORDER BY version').fetchall()==old
    assert not schema.validate(con) and counts(con)==[0]*6
    assert con.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    con.close()


def test_durable_archive_dry_run_atomic_storage_and_exact_manifest(tmp_path,monkeypatch,generation):
    import annex_generation_archive as archive
    pack,_=runtime.manifest(generation)
    monkeypatch.setattr(archive,'ROOT',tmp_path/'private-archives')
    dry=archive.archive_generation(generation,pack['sha256'])
    assert dry['filesystem_writes'] is False and not archive.ROOT.exists()
    with pytest.raises(ResearchError,match='MANIFEST_CHANGED'):archive.archive_generation(generation,'b'*64,apply=True)
    saved=archive.archive_generation(generation,pack['sha256'],apply=True)
    assert runtime.verify_bundle(saved['target'],pack['sha256'])==pack
    again=archive.archive_generation(generation,pack['sha256'],apply=True)
    assert again['filesystem_writes'] is False


def test_equal_calculator_different_operating_version_has_separate_batch_key(db,generation):
    db.execute('BEGIN')
    try:raw=history.sources.capture_raw(db,AT)
    finally:db.rollback()
    # Two archived storage versions may have the same calculator/raw/time.
    other=deepcopy(generation);other['payload']['storage_code']['annex_generation_history.py']='f'*64
    other['sha256']=digest(other['payload'])
    a=history._batch(raw,AT,generation);b=history._batch(raw,AT,other)
    assert a['sha256']!=b['sha256'] and a['records']==b['records']
    assert a['payload']['snapshot']==b['payload']['snapshot']
    with pytest.raises(ResearchError,match='GENERATION_CHANGED'):audit(db,other)


@pytest.mark.parametrize('reuse',[False,True])
def test_verified_prefix_pin_survives_later_events_without_trusting_unknown_pin(db,generation,reuse):
    first=history.publish_temporary(db,candidate(db,generation));trusted=pin(first['receipt'])
    db.execute("UPDATE market_indicators SET value=value+.01 WHERE keyword='MOVE'");db.commit()
    history.publish_temporary(db,candidate(db,generation,LATER))
    db.execute("UPDATE market_indicators SET value=value+.01 WHERE keyword='MOVE'");db.commit()
    c=candidate(db,generation,'2026-10-02T12:02:00+09:00')
    v=cursor(db,generation,p=trusted) if reuse else None
    third=history.publish_temporary(db,c,pin=trusted,verified=v)
    assert third['receipt']['payload']['sequence']==3
    assert audit(db,generation,pin=trusted)==third
    if reuse:
        # No-op still accepts the already certified older prefix, not an unknown
        # pin. Neither latest-head replacement nor skipping prior replay occurs.
        assert history.publish_temporary(db,c,pin=trusted,verified=v)==third
        unknown={**trusted,'sha256':'f'*64}
        with pytest.raises(ResearchError,match='PIN_REAUDIT'):history.publish_temporary(db,c,pin=unknown,verified=v)
    else:
        with pytest.raises(ResearchError,match='PIN_MISMATCH'):history.publish_temporary(db,c,pin={**trusted,'sha256':'f'*64})
    assert counts(db)[3:]==[3,3,1]
