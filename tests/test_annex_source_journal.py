"""Phase117: current-knowledge source lineage, atomic shadow journal and binding."""
from copy import deepcopy
from datetime import date, timedelta
import json
import sqlite3
from pathlib import Path

import pytest
from research_observations import ResearchError, digest, encode
from analyzers.execution_lineage import _is_xnys_session, finalize_execution_plan, validate_execution_plan_identity
from advisor.contracts import validate_decision_packet, compute_packet_hash
import annex_sources as sources
import annex_journal as journal
import annex_journal_schema as schema
import annex_binding as binding

AT = '2026-10-02T12:00:00+09:00'
LATER = '2026-10-02T12:01:00+09:00'
LIMITS = {'NFCI_LEVERAGE': 14, 'INDEED_POSTINGS': 14}  # Explicit synthetic research assumption.


def seed(con):
    types = {
        'market_indicators': 'id INTEGER PRIMARY KEY,date TEXT,keyword TEXT,value REAL',
        'indicator_meta': 'date TEXT,keyword TEXT,source TEXT,source_series TEXT,observation_date TEXT,retrieved_at TEXT,run_id TEXT,fetch_status TEXT,derivation_version TEXT,inputs_json TEXT,PRIMARY KEY(date,keyword)',
        'portfolio_etf': 'id INTEGER PRIMARY KEY,date TEXT,ticker TEXT,price REAL,price_asof TEXT',
        'collection_run': 'run_id TEXT PRIMARY KEY,materialization_date TEXT,started_at TEXT,finished_at TEXT,status TEXT,missing_keys_json TEXT',
        'collection_stage': 'run_id TEXT,name TEXT,status TEXT,critical INTEGER,rows_written INTEGER',
    }
    for table, columns in types.items():
        con.execute(f'CREATE TABLE {table}({columns})')
    def indicator(name, observed, value, materialized=None):
        mdate = materialized or observed
        con.execute('INSERT INTO market_indicators(date,keyword,value) VALUES(?,?,?)', (mdate,name,value))
        con.execute('INSERT INTO indicator_meta VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (mdate,name,'fixture',name,observed,'2026-10-02T09:00:00+09:00','run-1','ok',None,None))
    last = date(2026,9,26)
    for i in range(53):
        d=(last-timedelta(weeks=52-i)).isoformat()
        indicator('INDEED_POSTINGS',d,100+i/10)
        if i:
            indicator('ICSA',d,210000+i*100)
        if i>=50:
            indicator('NFCI_LEVERAGE',d,-.4+(i-50)*.04)
    current=date(2025,10,1)
    index=0
    while current<=date(2026,10,1):
        if _is_xnys_session(current):
            d=current.isoformat()
            for name,value in [('VIX',10+(index%3)/10),('VIX3M',12+(index%3)/10),('MOVE',90+index%3),('HY_SPREAD',4+(index%3)/100)]:
                indicator(name,d,value)
            con.execute("INSERT INTO portfolio_etf(date,ticker,price,price_asof) VALUES(?,'QQQ',?,?)",(d,100+index/10,d))
            index+=1
        current+=timedelta(days=1)
    indicator('SAHM_RULE','2026-09-01',.2)
    con.execute("INSERT INTO collection_run VALUES('run-1','2026-10-02','2026-10-02T09:00:00+09:00','2026-10-02T09:01:00+09:00','ok','[]')")
    con.execute("INSERT INTO collection_stage VALUES('run-1','portfolio_etf','ok',1,1)")
    con.execute('CREATE TABLE preserved(x TEXT)')
    con.execute("INSERT INTO preserved VALUES('original')")
    con.commit()


@pytest.fixture
def db(tmp_path):
    con=sqlite3.connect(tmp_path/'annex.db')
    seed(con)
    con.execute('BEGIN IMMEDIATE')
    schema.apply_temporary(con)
    con.commit()
    yield con
    con.close()


def prepare(con, at=AT):
    con.execute('BEGIN')
    try:
        return journal.prepare(con,at,LIMITS)
    finally:
        con.rollback()


def read(con, at=AT):
    con.execute('BEGIN')
    try:
        return binding.capture_reference(con,at)
    finally:
        con.rollback()


def raw(con):
    con.execute('BEGIN')
    try:
        return sources.capture_raw(con,AT)
    finally:
        con.rollback()


def counts(con):
    return [con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in schema.TABLES]


def test_complete_source_measures_and_checkpoint_match_canonical_thresholds(db):
    candidate=prepare(db)
    s=candidate['batch']['payload']['snapshot']
    assert set(s['quality'].values())=={'VALID'}
    assert s['measurements']['nfci_leverage']=={'trigger_count':0,'release_count':2}
    assert s['measurements']['qqq_sma120']=={'trigger_count':0,'release_count':10}
    c=journal.publish_temporary(db,candidate)
    assert c['payload']['market_state']=='Green' and set(c['payload']['latched'].values())=={'INACTIVE'}
    assert read(db)['state']=='MATCH'
    b=candidate['batch']['payload']
    assert b['released_at'] is None and b['vintage'] is None and b['availability_model']=='OPERATIONAL_KNOWN_AT'
    assert db.execute('SELECT x FROM preserved').fetchone()[0]=='original'


def test_read_never_creates_schema_or_mutates_source(tmp_path):
    con=sqlite3.connect(tmp_path/'reader.db')
    seed(con)
    before=con.total_changes
    con.execute('PRAGMA query_only=ON')
    con.execute('BEGIN')
    assert binding.capture_reference(con,AT) is None
    b=sources.build_batch(sources.capture_raw(con,AT),AT,LIMITS)
    assert set(b['payload']['snapshot']['quality'].values())=={'VALID'}
    assert con.total_changes==before and not schema.installed(con)
    con.rollback()
    con.close()


def test_weekly_policy_unset_is_explicit_without_invented_defaults(db):
    result=sources.derive(raw(db),AT)
    assert result['snapshot']['quality']['nfci_leverage']=='FAILED'
    assert result['snapshot']['quality']['indeed']=='FAILED'
    assert 'WEEKLY_AGE_POLICY_UNSET' in result['diagnostics']['NFCI_LEVERAGE']


@pytest.mark.parametrize('name,signal',[('ICSA','icsa'),('NFCI_LEVERAGE','nfci_leverage'),('INDEED_POSTINGS','indeed'),('SAHM_RULE','sahm'),('HY_SPREAD','hy'),('MOVE','move'),('VIX','vix_term'),('VIX3M','vix_term')])
@pytest.mark.parametrize('column,value',[('observation_date',None),('retrieved_at','2026-10-03T00:00:00+09:00'),('retrieved_at','2026-10-02T09:00:00'),('fetch_status','failed'),('source','unknown')])
def test_latest_lineage_failure_cannot_fallback_to_old_success(db,name,signal,column,value):
    db.execute(f'UPDATE indicator_meta SET {column}=? WHERE keyword=? AND date=(SELECT MAX(date) FROM indicator_meta WHERE keyword=?)',(value,name,name))
    db.commit()
    s=sources.derive(raw(db),AT,LIMITS)['snapshot']
    assert s['quality'][signal]=='FAILED' and s['measurements'][signal] is None


def test_repeated_materialization_counts_observation_weeks_once(db):
    for n in range(5):
        d=(date(2026,9,27)+timedelta(days=n)).isoformat()
        db.execute("INSERT INTO market_indicators(date,keyword,value) VALUES(?,'NFCI_LEVERAGE',.1)",(d,))
        db.execute("INSERT INTO indicator_meta VALUES(?,'NFCI_LEVERAGE','fixture','NFCI','2026-09-26','2026-10-02T09:00:00+09:00','run-1','ok',NULL,NULL)",(d,))
    db.execute("UPDATE market_indicators SET value=.1 WHERE keyword='NFCI_LEVERAGE'")
    db.execute("DELETE FROM indicator_meta WHERE keyword='NFCI_LEVERAGE' AND observation_date='2026-09-12'")
    db.commit()
    s=sources.derive(raw(db),AT,LIMITS)['snapshot']
    assert s['quality']['nfci_leverage']=='GAP'
    # Even many rereads cannot replace the missing third distinct observation.
    for _ in range(10):
        assert sources.derive(raw(db),AT,LIMITS)['snapshot']==s


@pytest.mark.parametrize('name,signal',[('ICSA','icsa'),('INDEED_POSTINGS','indeed'),('NFCI_LEVERAGE','nfci_leverage')])
def test_missing_week_breaks_coverage(db,name,signal):
    db.execute('DELETE FROM indicator_meta WHERE keyword=? AND observation_date=?',(name,'2026-09-19'))
    db.commit()
    s=sources.derive(raw(db),AT,LIMITS)['snapshot']
    assert s['quality'][signal]=='GAP'


@pytest.mark.parametrize('name,signal',[('VIX','vix_term'),('VIX3M','vix_term'),('MOVE','move'),('HY_SPREAD','hy')])
def test_daily_staleness_blocks_value_even_if_today_materialized(db,name,signal):
    db.execute('DELETE FROM market_indicators WHERE keyword=? AND date=?',(name,'2026-10-01'))
    db.execute('DELETE FROM indicator_meta WHERE keyword=? AND date=?',(name,'2026-10-01'))
    db.commit()
    assert sources.derive(raw(db),AT,LIMITS)['snapshot']['quality'][signal]=='STALE'


@pytest.mark.parametrize('name',['VIX','VIX3M','MOVE'])
def test_recent_flatline_cannot_be_called_valid(db,name):
    db.execute('UPDATE market_indicators SET value=100 WHERE keyword=?',(name,))
    db.commit()
    result=sources.derive(raw(db),AT,LIMITS)
    assert 'FLATLINE' in result['diagnostics'][name]
    assert result['snapshot']['quality']['move' if name=='MOVE' else 'vix_term']=='FAILED'


@pytest.mark.parametrize('change',["UPDATE collection_run SET status='failed'", "UPDATE collection_run SET finished_at='2026-10-03T00:00:00+09:00'", "UPDATE collection_stage SET name='indicators',status='failed'", "UPDATE collection_run SET missing_keys_json='[\"HY_SPREAD\"]'"])
def test_latest_collection_failure_masks_old_ok_rows(db,change):
    db.execute(change)
    db.commit()
    s=sources.derive(raw(db),AT,LIMITS)['snapshot']
    assert s['quality']['hy']=='FAILED'


@pytest.mark.parametrize('change,expected',[("UPDATE portfolio_etf SET price_asof=NULL WHERE date='2026-10-01'",'FAILED'),("DELETE FROM portfolio_etf WHERE date='2026-10-01'",'STALE'),("DELETE FROM portfolio_etf WHERE date='2026-09-30'",'GAP')])
def test_price_asof_and_complete_session_grid_are_required(db,change,expected):
    db.execute(change)
    db.commit()
    s=sources.derive(raw(db),AT,LIMITS)['snapshot']
    assert s['quality']['qqq_sma120']==expected and s['price_layer']['qqq_mdd'] is None


def test_neutral_hy_and_failed_source_hold_previous_active_state(db):
    db.execute("UPDATE market_indicators SET value=6.5 WHERE keyword='HY_SPREAD' AND date='2026-10-01'")
    db.commit()
    c1=journal.publish_temporary(db,prepare(db))
    assert c1['payload']['latched']['hy']=='ACTIVE'
    db.execute("UPDATE market_indicators SET value=5.5 WHERE keyword='HY_SPREAD' AND date='2026-10-01'")
    db.execute("UPDATE indicator_meta SET fetch_status='failed' WHERE keyword='HY_SPREAD' AND date='2026-10-01'")
    db.commit()
    c2=journal.publish_temporary(db,prepare(db,LATER))
    assert c2['payload']['latched']['hy']=='ACTIVE' and c2['payload']['effective']['hy']=='UNKNOWN'
    assert c2['payload']['market_state']=='BLOCKED_DATA'
    db.execute("UPDATE indicator_meta SET fetch_status='ok' WHERE keyword='HY_SPREAD' AND date='2026-10-01'")
    db.commit()
    c3=journal.publish_temporary(db,prepare(db,'2026-10-02T12:02:00+09:00'))
    assert c3['payload']['latched']['hy']=='ACTIVE' and c3['payload']['market_state']=='Green'
    assert c3['payload']['single_confirmation_watch'] is True


def test_duplicate_publication_is_exact_noop_and_new_cutoff_hash_links(db):
    candidate=prepare(db)
    first=journal.publish_temporary(db,candidate)
    before=counts(db)
    assert journal.publish_temporary(db,candidate)==first and counts(db)==before
    assert journal.publish_temporary(db,prepare(db))==first and counts(db)==before
    second=journal.publish_temporary(db,prepare(db,LATER))
    assert second['payload']['previous_sha256']==first['sha256'] and second['payload']['sequence']==2
    assert counts(db)[0]==before[0]  # Content-addressed source rows deduplicated.


@pytest.mark.parametrize('table',schema.TABLES[:3])
@pytest.mark.parametrize('op',['UPDATE','DELETE','REPLACE'])
def test_sql_guards_block_edit_delete_and_replace_even_without_recursive_triggers(db,table,op):
    journal.publish_temporary(db,prepare(db))
    row=db.execute(f'SELECT * FROM {table} LIMIT 1').fetchone()
    with pytest.raises(sqlite3.IntegrityError):
        if op=='UPDATE':
            db.execute(f'UPDATE {table} SET payload_json=payload_json WHERE sha256=?',(row[0],))
        elif op=='DELETE':
            db.execute(f'DELETE FROM {table} WHERE sha256=?',(row[0],))
        else:
            db.execute(f"INSERT OR REPLACE INTO {table} VALUES({','.join('?' for _ in row)})",row)
    db.rollback()


@pytest.mark.parametrize('sql',["DELETE FROM annex_state_head","UPDATE annex_state_head SET sequence=sequence+1","UPDATE annex_state_head SET sha256='fake'","INSERT OR REPLACE INTO annex_state_head SELECT * FROM annex_state_head"])
def test_head_can_only_advance_to_linked_checkpoint(db,sql):
    journal.publish_temporary(db,prepare(db))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(sql)
    db.rollback()


def test_source_and_head_races_leave_no_partial_records(db):
    candidate=prepare(db)
    before=counts(db)
    db.execute("UPDATE market_indicators SET value=value+.1 WHERE keyword='HY_SPREAD' AND date='2026-10-01'")
    db.commit()
    with pytest.raises(ResearchError,match='SOURCE_CHANGED'):
        journal.publish_temporary(db,candidate)
    assert counts(db)==before
    a,b=prepare(db),prepare(db,LATER)
    journal.publish_temporary(db,a)
    before=counts(db)
    with pytest.raises(ResearchError,match='HEAD_CHANGED'):
        journal.publish_temporary(db,b)
    assert counts(db)==before


def test_failure_at_checkpoint_insert_rolls_back_all_tables(db):
    candidate=prepare(db)
    db.execute("CREATE TRIGGER fail_publish BEFORE INSERT ON annex_state_checkpoint BEGIN SELECT RAISE(ABORT,'injected'); END")
    db.commit()
    with pytest.raises(sqlite3.IntegrityError,match='injected'):
        journal.publish_temporary(db,candidate)
    assert counts(db)==[0,0,0,0]
    assert db.execute('SELECT x FROM preserved').fetchone()[0]=='original'


def test_rehashed_candidate_cannot_invent_a_measurement_or_state(db):
    candidate=prepare(db)
    candidate['batch']['payload']['snapshot']['measurements']['hy']['value']=9
    candidate['batch']['sha256']=digest(candidate['batch']['payload'])
    with pytest.raises(ResearchError,match='BATCH_MISMATCH'):
        journal.publish_temporary(db,candidate)
    assert counts(db)==[0,0,0,0]
    candidate=prepare(db)
    candidate['checkpoint']['payload']['latched']['hy']='ACTIVE'
    candidate['checkpoint']['sha256']=digest(candidate['checkpoint']['payload'])
    with pytest.raises(ResearchError,match='CANDIDATE_MISMATCH'):
        journal.publish_temporary(db,candidate)
    assert counts(db)==[0,0,0,0]


def test_guard_tampering_is_rejected_on_read(db):
    journal.publish_temporary(db,prepare(db))
    db.execute('DROP TRIGGER annex_source_record_no_update')
    db.commit()
    with pytest.raises(ResearchError,match='SCHEMA_UNAVAILABLE'):
        read(db)


def test_rehashed_stored_checkpoint_is_recomputed_instead_of_trusted(db):
    c=journal.publish_temporary(db,prepare(db))
    db.execute('DROP TRIGGER annex_state_checkpoint_no_update')
    body=deepcopy(c['payload'])
    body['latched']['hy']='ACTIVE'
    db.execute('UPDATE annex_state_checkpoint SET payload_json=?',(encode(body).decode(),))
    statement=next(s for s in schema.STATEMENTS if s.startswith('CREATE TRIGGER annex_state_checkpoint_no_update '))
    db.execute(statement)
    db.commit()
    with pytest.raises(ResearchError,match='REPLAY_MISMATCH'):
        read(db)


def test_temp_guard_prevents_shared_or_workspace_storage(tmp_path,monkeypatch):
    con=sqlite3.connect(tmp_path/'boundary.db')
    monkeypatch.setattr(schema.tempfile,'gettempdir',lambda:str(Path.cwd()))
    try:
        with pytest.raises(ResearchError,match='TEMP_DATABASE_ONLY'):
            schema.apply_temporary(con)
    finally:
        con.close()


def test_state_reference_is_readonly_and_source_drift_is_visible(db):
    assert read(db)['state']=='EMPTY'
    journal.publish_temporary(db,prepare(db))
    before=counts(db)
    ref=read(db)
    assert ref['state']=='MATCH' and ref['production_state_alignment_certified'] is False
    assert counts(db)==before
    db.execute("UPDATE market_indicators SET value=value+.1 WHERE keyword='HY_SPREAD' AND date='2026-10-01'")
    db.commit()
    assert read(db)['state']=='SOURCE_CHANGED' and counts(db)==before


def test_plan_identity_includes_same_reference_and_forbids_authority_upgrade(db):
    journal.publish_temporary(db,prepare(db))
    ref=read(db)
    context=binding.attach_to_planning({'as_of_matrix':{},'cash_usd':17},ref)
    original={'state':'BLOCKED_DATA','orders':[]}
    plan=finalize_execution_plan(original,context)
    assert plan['annex_shadow']==ref and context['cash_usd']==17 and plan['state']=='BLOCKED_DATA'
    assert validate_execution_plan_identity(plan)['valid']
    ref['execution_authority']=True
    with pytest.raises(ResearchError,match='REFERENCE_CONTRACT'):
        binding.attach_to_planning({},ref)


def test_existing_evidence_freezes_packet_plan_binding_and_replays_without_db(temp_db,monkeypatch):
    import database
    import decision_journal as decisions
    import decision_evidence as evidence
    from datetime import datetime
    monkeypatch.setattr(decisions,'_clock',lambda:datetime.fromisoformat(AT))
    con=sqlite3.connect(temp_db.path)
    con.execute('BEGIN IMMEDIATE')
    schema.apply_temporary(con)
    con.commit()
    con.execute('BEGIN')
    candidate=journal.prepare(con,AT)
    con.rollback()
    journal.publish_temporary(con,candidate)
    con.close()
    event=decisions.record_decision(decision_date='2026-10-02',intention='HOLD',timing='CONTEMPORANEOUS',topic='process_outcome',thesis='임시 근거 연결',capture_evidence=True)
    with temp_db.conn() as owner:
        saved=evidence.read(owner,event)
    packet=saved['payload']['packet']
    assert packet['annex_shadow']['state']=='BLOCKED_DATA'
    assert saved['payload']['inputs']['planning']['annex_shadow']==packet['annex_shadow']
    validate_decision_packet(packet)
    monkeypatch.setattr(database,'get_connection',lambda:pytest.fail('offline replay read DB'))
    assert evidence.replay(saved)['state']=='MATCH'
    broken=deepcopy(packet)
    broken['annex_shadow']['production_connected']=True
    broken['identity']['packet_hash']=compute_packet_hash(broken)
    broken['identity']['packet_id']='dp_'+broken['identity']['packet_hash'][:16]
    with pytest.raises(ValueError,match='invalid packet annex'):
        validate_decision_packet(broken)


def test_account_publication_failure_does_not_erase_valid_core_source(db):
    db.execute("INSERT INTO collection_stage VALUES('run-1','indicators','ok',1,1)")
    db.execute("INSERT INTO collection_stage VALUES('run-1','portfolio_snapshot','failed',1,0)")
    db.execute("UPDATE collection_run SET status='failed'")
    db.commit()
    s=sources.derive(raw(db),AT,LIMITS)['snapshot']
    assert set(s['quality'].values())=={'VALID'}
    c=journal.publish_temporary(db,prepare(db))
    assert c['payload']['market_state']=='Green'
    assert c['payload']['execution_authority'] is False


def test_source_and_price_failures_are_scoped_independently(db):
    db.execute("INSERT INTO collection_stage VALUES('run-1','indicators','ok',1,1)")
    db.execute("UPDATE collection_stage SET status='failed' WHERE name='portfolio_etf'")
    db.execute("UPDATE collection_run SET status='failed'")
    db.commit()
    s=sources.derive(raw(db),AT,LIMITS)['snapshot']
    assert s['quality']['icsa']=='VALID' and s['quality']['qqq_sma120']=='FAILED'
    c=journal.publish_temporary(db,prepare(db))
    assert c['payload']['latched']['icsa']=='INACTIVE' and c['payload']['market_state']=='BLOCKED_DATA'


def test_unrecorded_collection_cannot_reuse_previous_run_success(db):
    db.execute("UPDATE indicator_meta SET run_id='new-unfinished-run' WHERE keyword='HY_SPREAD' AND date='2026-10-01'")
    db.commit()
    result=sources.derive(raw(db),AT,LIMITS)
    assert result['snapshot']['quality']['hy']=='FAILED'
    assert 'SOURCE_RUN_NOT_CURRENT' in result['diagnostics']['HY_SPREAD']


def test_separate_sqlite_connections_compete_for_one_head(db):
    path=db.execute('PRAGMA database_list').fetchone()[2]
    other=sqlite3.connect(path)
    try:
        a=prepare(db)
        b=prepare(other,LATER)
        journal.publish_temporary(db,a)
        before=counts(db)
        with pytest.raises(ResearchError,match='HEAD_CHANGED'):
            journal.publish_temporary(other,b)
        assert counts(other)==before
        assert read(other)['checkpoint_sha256']==a['checkpoint']['sha256']
    finally:
        other.close()


def test_packet_and_plan_bind_same_reference_and_reject_reattachment(db):
    from tests.test_decision_packet import _regime,_operations,_planning
    from advisor.context_builder import assemble_decision_packet
    journal.publish_temporary(db,prepare(db))
    ref=read(db)
    context=binding.attach_to_planning(_planning(),ref)
    plan=finalize_execution_plan({'kind':'ORDER','state':'READY','quantity':2,'orders':[]},context)
    packet=assemble_decision_packet('임시 수량 검토',regime=_regime(),operations_snapshot=_operations(),planning_context=context,
                                   intent={'kind':'ORDER','ticker':'QLD','amount_krw':100000},execution_plan=plan,built_at=AT)
    validate_decision_packet(packet)
    assert packet['annex_shadow']==packet['execution']['plan']['annex_shadow']==ref
    original_state=packet['execution']['state']
    other_ref=deepcopy(ref);other_ref['batch_sha256']='a'*64
    wrong_context=binding.attach_to_planning(_planning(),other_ref)
    with pytest.raises(ValueError,match='shadow reference mismatch'):
        assemble_decision_packet('임시 검토',regime=_regime(),operations_snapshot=_operations(),planning_context=wrong_context,
                                 execution_plan=packet['execution']['plan'],built_at=AT)
    corrupted=deepcopy(packet)
    corrupted['annex_shadow']=other_ref
    corrupted['identity']['packet_hash']=compute_packet_hash(corrupted)
    corrupted['identity']['packet_id']='dp_'+corrupted['identity']['packet_hash'][:16]
    with pytest.raises(ValueError,match='packet/plan annex'):
        validate_decision_packet(corrupted)
    assert original_state=='READY'


def test_negative_sahm_is_valid_release_evidence_not_a_source_error(db):
    db.execute("UPDATE market_indicators SET value=-.08 WHERE keyword='SAHM_RULE'")
    db.commit()
    s=sources.derive(raw(db),AT,LIMITS)['snapshot']
    assert s['quality']['sahm']=='VALID' and s['measurements']['sahm']['value']==-.08
    assert journal.publish_temporary(db,prepare(db))['payload']['latched']['sahm']=='INACTIVE'


def test_missing_run_and_naive_run_times_remain_explicit_blockers(db):
    db.execute("UPDATE collection_run SET started_at='2026-10-02 09:00:00',finished_at='2026-10-02 09:01:00'")
    db.commit()
    s=sources.derive(raw(db),AT,LIMITS)['snapshot']
    assert set(s['quality'].values())=={'FAILED'}
    db.execute('DELETE FROM collection_run');db.commit()
    result=sources.derive(raw(db),AT,LIMITS)
    assert set(result['snapshot']['quality'].values())=={'FAILED'}
    assert 'COLLECTION_RUN_UNAVAILABLE' in result['diagnostics']['ICSA']


def test_future_collection_logs_preserve_timezone_without_legacy_backfill(tmp_path,monkeypatch):
    import collect_all as collect
    from datetime import datetime
    monkeypatch.setattr(collect,'__file__',str(tmp_path/'collect_all.py'))
    monkeypatch.setattr(collect,'_collection_now',lambda:datetime.fromisoformat(AT))
    saved={}
    monkeypatch.setattr(collect,'record_collection_run',lambda run,stages:saved.update(run=run,stages=stages))
    identity=collect.CollectRunIdentity(run_id='temp-run',source='test',hostname='TEST',pid=17,
                                      db_path=str(tmp_path/'temporary.db'),lease_status='acquired')
    collect._write_run_log('2026-10-02',collect.CollectResult(),started_at='2026-10-02T11:58:00+09:00',identity=identity,persist_db=True)
    payload=json.loads(next((tmp_path/'logs'/'collect_runs').glob('*.json')).read_text(encoding='utf-8'))
    assert payload['finished_at']==saved['run']['finished_at']==AT
    assert payload['started_at']==saved['run']['started_at']=='2026-10-02T11:58:00+09:00'
    assert payload['duration_sec']==120.0
    assert collect._collection_now().tzinfo is not None


def test_reference_reading_does_not_advance_period_counts(db):
    first=journal.publish_temporary(db,prepare(db))
    before=counts(db)
    for _ in range(10):
        assert read(db,LATER)['checkpoint_sha256']==first['sha256']
    assert counts(db)==before


def test_no_lookahead_and_no_silent_rules_reset(db,monkeypatch):
    import config
    journal.publish_temporary(db,prepare(db))
    with pytest.raises(ResearchError,match='REFERENCE_FUTURE'):
        read(db,'2026-10-02T11:59:00+09:00')
    with pytest.raises(ResearchError,match='OUT_OF_ORDER'):
        prepare(db,'2026-10-02T11:59:00+09:00')
    t=deepcopy(config.LAYER1_THRESHOLDS)
    t['hy']['release']=4.8
    monkeypatch.setattr(config,'LAYER1_THRESHOLDS',t)
    with pytest.raises(ResearchError,match='RULES_CHANGED'):
        read(db)


def test_source_batch_offline_replay_requires_no_database_or_network(db,monkeypatch):
    import socket
    batch=prepare(db)['batch']
    monkeypatch.setattr(sqlite3,'connect',lambda *a,**k:pytest.fail('offline source opened DB'))
    monkeypatch.setattr(socket,'create_connection',lambda *a,**k:pytest.fail('offline source used network'))
    assert sources.validate_batch(batch)==batch


def test_release_uses_two_nfci_weeks_and_three_term_sessions(db):
    db.execute("DELETE FROM indicator_meta WHERE keyword='NFCI_LEVERAGE' AND observation_date='2026-09-12'")
    db.execute("DELETE FROM indicator_meta WHERE keyword IN ('VIX','VIX3M') AND observation_date<'2026-09-29'")
    db.commit()
    s=sources.derive(raw(db),AT,LIMITS)['snapshot']
    assert s['quality']['nfci_leverage']==s['quality']['vix_term']=='VALID'
    assert s['measurements']['nfci_leverage']['release_count']==2
    assert s['measurements']['vix_term']['release_count']==3


def test_optional_prototype_does_not_change_registered_migrations(temp_db):
    from schema_migrations import inspect_schema,MIGRATIONS
    c=sqlite3.connect(temp_db.path)
    before=c.execute('SELECT version,name,checksum FROM schema_migrations ORDER BY version').fetchall()
    c.execute('BEGIN IMMEDIATE');schema.apply_temporary(c);c.commit()
    assert c.execute('SELECT version,name,checksum FROM schema_migrations ORDER BY version').fetchall()==before
    state=inspect_schema(c)
    assert state.current_version==9 and state.pending_versions==() and all(m.version!=10 for m in MIGRATIONS)
    assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    c.close()


def test_sealed_plan_reference_cannot_be_rebound_outside_packet_assembly(db):
    journal.publish_temporary(db,prepare(db))
    ref=read(db)
    context=binding.attach_to_planning({'as_of_matrix':{}},ref)
    plan=finalize_execution_plan({'state':'READY','quantity':2},context)
    other=deepcopy(ref);other['read_at']=LATER
    with pytest.raises(ValueError,match='shadow reference mismatch'):
        finalize_execution_plan(plan,binding.attach_to_planning({'as_of_matrix':{}},other))
    with pytest.raises(ValueError,match='shadow reference mismatch'):
        finalize_execution_plan(plan,{'as_of_matrix':{}})
    assert finalize_execution_plan(plan,context)==plan
