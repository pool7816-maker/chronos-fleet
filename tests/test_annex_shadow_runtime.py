"""Real leases and registered temp DB; no source API or operational writes."""
from dataclasses import replace
from datetime import datetime
import json
import sqlite3
import threading
import time

import pytest

import annex_history as history
import annex_shadow_runtime as runtime
import annex_writer as writer
import apply_annex_shadow as cli
import collect_lease
import database
from research_observations import ResearchError
from tests.test_annex_history_writer import lease_db, candidate, counts, audit, cursor
from tests.test_annex_source_journal import AT, LATER


@pytest.mark.parametrize('acquired', ['2026-10-02T09:00:00+09:00', '2026-10-02T09:00:01+09:00', '2026-10-02T09:00:59+09:00'])
def test_attempt_start_before_lease_and_wait_is_accepted(lease_db, acquired):
    con, token = lease_db
    token = replace(token, acquired_at=acquired)
    con.execute('UPDATE collect_lease SET acquired_at=?,heartbeat_at=?', (acquired, acquired));con.commit()
    assert writer.publish_shadow(con, candidate(con), token)['payload']['sequence'] == 1


@pytest.mark.parametrize('started,finished', [
    ('2026-10-02T09:00:02+09:00', '2026-10-02T09:01:00+09:00'),
    ('2026-10-02T09:00:00+09:00', '2026-10-02T09:00:00+09:00'),
    ('2026-10-02T09:02:00+09:00', '2026-10-02T09:01:00+09:00'),
    ('2026-10-02T09:00:00', '2026-10-02T09:01:00+09:00'),
])
def test_invalid_attempt_lease_completion_times_stay_closed(lease_db, started, finished):
    con, token = lease_db
    con.execute('UPDATE collection_run SET started_at=?,finished_at=?', (started,finished));con.commit()
    with pytest.raises(ResearchError):
        writer.publish_shadow(con, candidate(con), token)
    assert counts(con) == [0]*5


def clock(monkeypatch):
    monkeypatch.setattr(runtime, '_decision_now', lambda: AT)


def test_operational_publish_audits_before_write_and_never_inside_it(lease_db, monkeypatch):
    con, token = lease_db;clock(monkeypatch)
    real = history.audit;seen=[]
    def checked(active, *args, **kwargs):
        # No reserved write lock: another connection can start writing here.
        other = sqlite3.connect(database.DB_PATH, timeout=.1)
        other.execute('BEGIN IMMEDIATE');other.rollback();other.close()
        seen.append(True)
        return real(active, *args, **kwargs)
    monkeypatch.setattr(history, 'audit', checked)
    result = runtime.publish_existing(token)
    assert seen == [True] and result['status'] == 'PUBLISHED'
    assert result['receipt'] == audit(con)['receipt']


def test_diagnostic_preserves_naive_old_run_and_uses_distinct_event(lease_db, monkeypatch):
    con, old = lease_db;clock(monkeypatch)
    con.execute("UPDATE collection_run SET started_at='2026-10-02 09:00:00',finished_at='2026-10-02 09:01:00'");con.commit()
    before = con.execute('SELECT * FROM collection_run').fetchall()
    collect_lease.release_collect_lease(old)
    token = collect_lease.acquire_collect_lease(source='test',run_id='shadow-diagnostic-1',now=datetime.fromisoformat(AT))
    try:
        result = runtime.publish_existing(token, diagnostic=True)
        publication = json.loads(con.execute('SELECT payload_json FROM annex_shadow_publication').fetchone()[0])
        assert result['market_state'] == 'BLOCKED_DATA'
        assert publication['writer']['run_id'] == 'shadow-diagnostic-1'
        assert publication['writer']['source_run_id'] == 'run-1'
        assert publication['writer']['mode'] == 'MANUAL_DIAGNOSTIC'
        assert result['production_connected'] is result['execution_authority'] is False
        assert con.execute('SELECT * FROM collection_run').fetchall() == before
        assert audit(con)['receipt'] == result['receipt']
        with pytest.raises(ResearchError,match='INITIAL_BLOCKED_ONLY'):
            runtime.publish_existing(token, diagnostic=True)
        assert counts(con)[1:] == [1,1,1,1]
    finally:
        collect_lease.release_collect_lease(token)


def test_diagnostic_cannot_promote_healthy_or_future_lease(lease_db):
    con, token = lease_db;item=candidate(con);verified=cursor(con)
    assert item['checkpoint']['payload']['market_state'] != 'BLOCKED_DATA'
    with pytest.raises(ResearchError,match='INITIAL_BLOCKED_ONLY'):
        writer.publish_diagnostic(con,item,token,verified=verified)
    assert counts(con) == [0]*5


def test_preview_and_cli_default_never_acquire_backup_or_write(lease_db, monkeypatch):
    con,_=lease_db;clock(monkeypatch);before=con.total_changes
    def forbidden(*args,**kwargs):
        raise AssertionError('preview mutation')
    monkeypatch.setattr(cli,'backup_db',forbidden)
    monkeypatch.setattr(collect_lease,'collection_lease',forbidden)
    assert cli.main([]) == 0 and counts(con) == [0]*5 and con.total_changes == before
    with pytest.raises(SystemExit):
        cli.main(['--apply'])
    with pytest.raises(ResearchError,match='SOURCE_CHANGED'):
        cli.apply_initial('a'*64)


def test_read_budget_defers_without_unaudited_fallback(lease_db, monkeypatch):
    con,token=lease_db;clock(monkeypatch)
    monkeypatch.setattr(runtime,'READ_BUDGET_SECONDS',0)
    result=runtime.after_collect(token)
    assert result['status']=='DEFERRED' and 'BUDGET' in result['reason']
    assert counts(con)==[0]*5


def test_write_budget_after_inserts_rolls_back_all_rows(lease_db, monkeypatch):
    con,token=lease_db;clock(monkeypatch)
    real=writer._writer_guard;calls=[]
    def guard(active,batch,tok,**kwargs):
        calls.append(True)
        if len(calls)==2:
            kwargs['deadline']=time.monotonic()-1
        return real(active,batch,tok,**kwargs)
    monkeypatch.setattr(writer,'_writer_guard',guard)
    result=runtime.after_collect(token)
    assert result['status']=='DEFERRED' and 'BUDGET' in result['reason']
    assert counts(con)==[0]*5


def test_heartbeat_between_audit_and_write_defers_stale_cursor(lease_db, monkeypatch):
    con,token=lease_db;clock(monkeypatch)
    real=runtime._prepare
    def prepare(active,at):
        result=real(active,at)
        collect_lease.heartbeat_collect_lease(token,now=datetime.fromisoformat(LATER))
        return result
    monkeypatch.setattr(runtime,'_prepare',prepare)
    result=runtime.after_collect(token)
    assert result['status']=='DEFERRED' and 'CURSOR_STALE' in result['reason']
    assert counts(con)==[0]*5


def test_heartbeat_waits_for_short_publication_and_then_succeeds(lease_db, monkeypatch):
    con,token=lease_db;clock(monkeypatch)
    real=writer._writer_guard;threads=[];errors=[];ready=threading.Event()
    def beat():
        ready.set()
        try:
            collect_lease.heartbeat_collect_lease(token,now=datetime.fromisoformat(LATER))
        except Exception as exc:
            errors.append(exc)
    def guard(active,batch,tok,**kwargs):
        result=real(active,batch,tok,**kwargs)
        if not threads:
            t=threading.Thread(target=beat);threads.append(t);t.start()
            assert ready.wait(1)
            time.sleep(.05)
        return result
    monkeypatch.setattr(writer,'_writer_guard',guard)
    result=runtime.publish_existing(token)
    threads[0].join(2)
    assert not threads[0].is_alive() and not errors
    assert result['status']=='PUBLISHED' and audit(con)['receipt']==result['receipt']


def test_competing_writer_fails_fast_without_collection_contamination(lease_db, monkeypatch):
    con,token=lease_db;clock(monkeypatch)
    blocker=sqlite3.connect(database.DB_PATH);blocker.execute('BEGIN IMMEDIATE')
    started=time.monotonic()
    try:
        result=runtime.after_collect(token)
        assert result['status']=='DEFERRED' and 'locked' in result['reason']
        assert time.monotonic()-started < 2
    finally:
        blocker.rollback();blocker.close()
    assert counts(con)==[0]*5


@pytest.mark.parametrize('enabled,broken', [(False,False),(True,False),(True,True)])
def test_collection_hook_after_completed_log_inside_original_lease(temp_db, monkeypatch,enabled,broken):
    import collect_all as collector
    monkeypatch.setattr(collect_lease,'expected_writer_host',__import__('socket').gethostname)
    monkeypatch.setattr(database,'record_writer_stamp',lambda:None)
    def body(save,today,cr,identity):
        cr.stages.append(collector.StageResult('fixture','ok',False,0))
        return {'collect_ok':True,'fixture':True}
    monkeypatch.setattr(collector,'_collect_all_body',body)
    called=[]
    def after(token):
        con=sqlite3.connect(temp_db.path)
        row=con.execute('SELECT started_at,finished_at,status FROM collection_run WHERE run_id=?',(token.run_id,)).fetchone()
        lease=con.execute('SELECT run_id FROM collect_lease').fetchone();con.close()
        assert row and row[1] and row[2]=='ok' and lease[0]==token.run_id
        assert datetime.fromisoformat(row[0]) <= datetime.fromisoformat(token.acquired_at) <= datetime.fromisoformat(row[1])
        called.append(True)
        if broken:
            raise RuntimeError('isolated optional failure')
        return {'status':'PUBLISHED','writes':True}
    monkeypatch.setattr(runtime,'after_collect',after)
    result=collector.collect_all(source='test',shadow=enabled)
    assert result['collect_ok'] and result['fixture'] and called==([True] if enabled else [])
    if broken:
        assert result['annex_shadow']['status']=='DEFERRED'
    con=sqlite3.connect(temp_db.path)
    assert con.execute('SELECT count(*) FROM collect_lease').fetchone()[0]==0
    assert con.execute('SELECT status FROM collection_run').fetchall()==[('ok',)]
    con.close()


def test_real_optional_hook_publishes_completed_run_in_same_lease(temp_db, monkeypatch):
    import collect_all as collector
    monkeypatch.setattr(collect_lease,'expected_writer_host',__import__('socket').gethostname)
    monkeypatch.setattr(database,'record_writer_stamp',lambda:None)
    def body(save,today,cr,identity):
        cr.stages.append(collector.StageResult('fixture','ok',False,0))
        return {'collect_ok':True}
    monkeypatch.setattr(collector,'_collect_all_body',body)
    result=collector.collect_all(source='test',shadow=True)
    assert result['collect_ok'] and result['annex_shadow']['status']=='PUBLISHED'
    assert result['annex_shadow']['market_state']=='BLOCKED_DATA'
    con=sqlite3.connect(temp_db.path)
    publication=json.loads(con.execute('SELECT payload_json FROM annex_shadow_publication').fetchone()[0])
    run=con.execute('SELECT run_id,status FROM collection_run').fetchone()
    assert publication['writer']['mode']=='LEASE_GUARDED_SHADOW'
    assert publication['writer']['run_id']==run[0] and run[1]=='ok'
    assert con.execute('SELECT count(*) FROM collect_lease').fetchone()[0]==0
    assert audit(con)['receipt']==result['annex_shadow']['receipt']
    con.close()


def test_manual_diagnostic_future_cutoff_and_source_impersonation_rejected(lease_db,monkeypatch):
    con,old=lease_db
    con.execute("UPDATE collection_run SET started_at='2026-10-02 09:00:00'");con.commit()
    collect_lease.release_collect_lease(old)
    token=collect_lease.acquire_collect_lease(source='test',run_id='shadow-diagnostic-2',now=datetime.fromisoformat(LATER))
    clock(monkeypatch)
    with pytest.raises(ResearchError,match='DIAGNOSTIC_BOUNDARY'):
        runtime.publish_existing(token,diagnostic=True)
    assert counts(con)==[0]*5
    collect_lease.release_collect_lease(token)


def test_sqlite_budget_interrupt_rolls_back_partial_publication(lease_db,monkeypatch):
    con,token=lease_db;clock(monkeypatch)
    real=history._insert
    calls=[]
    def insert(active,table,values):
        real(active,table,values)
        if not calls:
            calls.append(True)
            active.set_progress_handler(lambda:1,1)
            active.execute('SELECT count(*) FROM market_indicators')
    monkeypatch.setattr(history,'_insert',insert)
    result=runtime.after_collect(token)
    assert result['status']=='DEFERRED' and 'interrupted' in result['reason']
    assert counts(con)==[0]*5
