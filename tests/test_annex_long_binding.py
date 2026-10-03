"""v10 compact provenance, source diagnostics and unchanged execution meaning."""
from copy import deepcopy
from datetime import datetime,timedelta
import json,sqlite3
import pytest
import annex_binding as binding
import annex_long_binding as long
import annex_history as history
import annex_sources as sources
import annex_history_schema as schema
import annex_quality_report as quality
import annex_comparison as comparison
import decision_evidence as evidence
from decision_snapshot import capture_reads,verified_history_reader,SnapshotError
from research_observations import ResearchError,digest,encode
from tests.test_annex_history_writer import db,lease_db,candidate,audit,counts
from tests.test_annex_source_journal import AT,LATER,LIMITS


def read(con,at=AT,**kwargs):
    con.execute('BEGIN')
    try:
        return long.capture_reference(con,at,**kwargs)
    finally:
        con.rollback()


def report(con,at=AT):
    con.execute('BEGIN')
    try:
        return quality.capture(con,at)
    finally:
        con.rollback()


def test_registered_empty_head_is_explicit_and_no_source_or_mutation(db):
    before=counts(db)
    ref=read(db)
    assert ref['state']=='EMPTY' and ref['audit_sha256'] is None
    assert ref['scope']=='LONG_SHADOW_REFERENCE_ONLY'
    assert counts(db)==before


def test_long_head_match_full_audit_and_anchor_are_compact(db):
    item=candidate(db);history.publish_temporary(db,item)
    receipt=audit(db)['receipt'];trusted={'sequence':1,'sha256':receipt['sha256']}
    ref=read(db,pin=trusted)
    assert ref['state']=='MATCH' and ref['audit_sha256']==receipt['sha256']
    assert len(encode(ref))<2000 and ref['checkpoint_sha256']==item['checkpoint']['sha256']
    assert ref['history_authenticated'] is ref['production_connected'] is ref['execution_authority'] is False
    bad=read(db,pin={**trusted,'sha256':'f'*64})
    assert bad['state']=='UNAVAILABLE' and bad['checkpoint_sha256'] is None


def test_default_quality_block_is_metadata_and_not_execution_gate(db):
    db.execute('BEGIN');item=history.prepare(db,AT);db.rollback()
    history.publish_temporary(db,item)
    ref=read(db)
    assert ref['state']=='BLOCKED_DATA'
    assert binding.validate_reference(ref)==ref
    assert counts(db)[1:]==[1]*4


def test_current_source_drift_does_not_reuse_head_as_current(db):
    history.publish_temporary(db,candidate(db))
    db.execute("UPDATE preserved SET x='irrelevant'");db.commit()
    assert read(db)['state']=='MATCH'
    db.execute("UPDATE market_indicators SET value=value+.3 WHERE keyword='HY_SPREAD'");db.commit()
    ref=read(db)
    assert ref['state']=='SOURCE_CHANGED' and ref['reason_code']=='CURRENT_SOURCE_DIFFERS'


@pytest.mark.parametrize('case',['future','budget','guard','producer'])
def test_unverified_history_has_no_reusable_head(db,monkeypatch,case):
    history.publish_temporary(db,candidate(db))
    kwargs={};at=AT
    if case=='future':
        at='2026-10-02T11:59:59+09:00'
    elif case=='budget':
        kwargs['budget_seconds']=0
    elif case=='guard':
        db.execute('DROP TRIGGER annex_shadow_record_no_update');db.commit()
    else:
        changed=sources.producer_identity();changed['code']['annex_sources.py']='f'*64
        monkeypatch.setattr(sources,'producer_identity',lambda:changed)
    ref=read(db,at,**kwargs)
    assert ref['state']=='UNAVAILABLE'
    assert all(ref[k] is None for k in (*long.HASHES,'sequence','checkpoint_at'))


@pytest.mark.parametrize('field,value',[
    ('execution_authority',True),('production_connected',True),('production_state_alignment_certified',True),
    ('history_authenticated',True),('sequence',100001),('audit_sha256','invalid'),
    ('checkpoint_at','2026-10-03T12:00:00+09:00'),('reason_code','AUDIT_BUDGET_EXCEEDED')])
def test_long_reference_cannot_upgrade_authority_or_forge_shape(db,field,value):
    history.publish_temporary(db,candidate(db))
    ref=read(db);ref[field]=value
    with pytest.raises(ResearchError):
        binding.validate_reference(ref)


def test_canonical_plan_and_packet_bind_long_ref_without_quantity_change(db):
    from tests.test_decision_packet import _regime,_operations,_planning
    from analyzers.execution_lineage import finalize_execution_plan,validate_execution_plan_identity
    from advisor.context_builder import assemble_decision_packet
    from advisor.contracts import validate_decision_packet
    item=candidate(db);history.publish_temporary(db,item)
    plain=_planning();ref=read(db)
    context=binding.attach_to_planning(plain,ref)
    body={'kind':'ORDER','state':'READY','quantity':2,'orders':[]}
    ordinary=finalize_execution_plan(body,plain);plan=finalize_execution_plan(body,context)
    for key in ('state','quantity','orders'):
        assert ordinary[key]==plan[key]
    assert ordinary['plan_hash']!=plan['plan_hash'] and validate_execution_plan_identity(plan)['valid']
    packet=assemble_decision_packet('long ref',regime=_regime(),operations_snapshot=_operations(),planning_context=context,
        intent={'kind':'ORDER','ticker':'QLD','amount_krw':100000},execution_plan=plan,built_at=AT)
    validate_decision_packet(packet)
    assert packet['annex_shadow']==packet['execution']['plan']['annex_shadow']==ref
    result=comparison.compare_packet(packet,checkpoint=item['checkpoint'])
    assert result['comparison_state']=='SAME_STATE' and result['production_state_alignment_certified'] is False
    bad=deepcopy(item['checkpoint']);bad['payload']['market_state']='Red'
    with pytest.raises(ResearchError,match='CHECKPOINT_BINDING'):
        comparison.compare_packet(packet,checkpoint=bad)


def test_comparison_blocks_quality_and_source_disparity(db):
    from tests.test_decision_packet import _regime,_operations,_planning
    from advisor.context_builder import assemble_decision_packet
    db.execute('BEGIN');item=history.prepare(db,AT);db.rollback();history.publish_temporary(db,item)
    context=binding.attach_to_planning(_planning(),read(db))
    packet=assemble_decision_packet('blocked',regime=_regime(),operations_snapshot=_operations(),planning_context=context,built_at=AT)
    result=comparison.compare_packet(packet,checkpoint=item['checkpoint'])
    assert result['comparison_state']=='NOT_COMPARABLE_BLOCKED_DATA'


def test_source_quality_reports_aware_run_and_does_not_promote_unset_policy(db):
    before=counts(db);reporting=report(db)['payload']
    assert reporting['run_time_state']=='AWARE_COMPLETED'
    assert reporting['policy_status']=={'NFCI_LEVERAGE':'UNSET','INDEED_POSTINGS':'UNSET'}
    assert reporting['indicators']['INDEED_POSTINGS']['declared_source_frequency']=='DAILY_7_DAY'
    assert reporting['indicators']['ICSA']['latest_belongs_to_current_run']
    assert counts(db)==before
    db.execute("UPDATE collection_run SET started_at='2026-10-02 09:00:00'");db.commit()
    assert report(db)['payload']['run_time_state']=='TIMEZONE_UNKNOWN_OR_INVALID'


def test_daily_indeed_cadence_is_not_silently_a_weekly_yoy(db):
    db.execute("INSERT INTO market_indicators(date,keyword,value) VALUES('2026-09-25','INDEED_POSTINGS',111)")
    db.execute("INSERT INTO indicator_meta VALUES('2026-09-25','INDEED_POSTINGS','fixture','IHLIDXUS','2026-09-25','2026-10-02T09:00:00+09:00','run-1','ok',NULL,NULL)")
    db.commit()
    codes=report(db)['payload']['indicators']['INDEED_POSTINGS']['next_work_codes']
    assert 'DAILY_SOURCE_REQUIRES_VERSIONED_WEEKLY_SAMPLING' in codes


def test_price_unknown_lineage_stays_unknown_and_reports_coverage(db):
    db.execute("UPDATE portfolio_etf SET price_asof=NULL WHERE date='2025-10-01'");db.commit()
    reporting=report(db)['payload']['qqq_price']
    assert reporting['unknown_or_invalid_price_asof_rows']==1
    assert db.execute("SELECT price_asof FROM portfolio_etf WHERE date='2025-10-01'").fetchone()[0] is None


def test_full_history_over_8mb_has_compact_owner_readset_and_same_snapshot(db):
    # A large blocked fixture tests representation/capture, not an OOS episode.
    db.execute('DELETE FROM market_indicators');db.execute('DELETE FROM indicator_meta');db.execute('DELETE FROM portfolio_etf')
    db.execute("INSERT INTO indicator_meta VALUES('2026-10-01','ICSA','fixture','ICSA','2026-09-26','2026-10-02T09:00:00+09:00','run-1','failed',NULL,?)",('x'*620000,))
    db.commit();db.execute('BEGIN');raw=sources.capture_raw(db,AT);db.rollback()
    previous=None;db.execute('BEGIN IMMEDIATE')
    for index in range(16):
        at=(datetime.fromisoformat(AT)+timedelta(seconds=index)).isoformat()
        batch=sources.build_batch(raw,at);cp=__import__('analyzers.annex_state',fromlist=['project']).project(previous,batch['payload']['snapshot']);p=cp['payload']
        for record in batch['records']:
            history._insert(db,'annex_shadow_record',(record['sha256'],record['kind'],encode(record['payload']).decode()))
        history._insert(db,'annex_shadow_batch',(batch['sha256'],at,batch['payload']['source_sha256'],encode(history.pack(batch)).decode()))
        history._insert(db,'annex_shadow_checkpoint',(cp['sha256'],p['rules_sha256'],p['sequence'],at,p['previous_sha256'],batch['sha256'],encode(p).decode()))
        pub={'contract':history.PUBLICATION_CONTRACT,'checkpoint_sha256':cp['sha256'],'batch_sha256':batch['sha256'],
             'writer':{'mode':'TEMP_TEST',**dict.fromkeys(('owner_id','run_id','source','hostname','pid','acquired_at'))},
             'published_at':at,'scope':'SHADOW_ONLY','execution_authority':False,'production_connected':False}
        history._insert(db,'annex_shadow_publication',(digest(pub),cp['sha256'],encode(pub).decode()))
        if previous:
            db.execute('UPDATE annex_shadow_head SET sha256=?,sequence=?',(cp['sha256'],p['sequence']))
        else:
            db.execute('INSERT INTO annex_shadow_head VALUES(?,?,?)',(p['rules_sha256'],cp['sha256'],1))
        previous=cp
    db.commit();before=counts(db);db.execute('BEGIN')
    with capture_reads(db) as scope:
        ref=long.capture_reference(scope.connection,at,budget_seconds=20)
        assert ref['state']=='BLOCKED_DATA' and ref['sequence']==16
        entries=deepcopy(scope.queries)
    db.rollback()
    attested=[entry for entry in entries if entry.get('kind')=='VERIFIED_SHADOW_REPLAY_DIGEST']
    assert len(attested)==1 and attested[0]['rows'][0][2]==ref['audit_sha256']
    assert len(encode(entries))<1_000_000
    assert audit(db)['receipt']['payload']['replayed_batch_bytes']>8_000_000
    assert counts(db)==before


def test_unrecorded_history_reader_keeps_owner_read_authorizer(db):
    db.execute('BEGIN')
    with pytest.raises(SnapshotError,match='FORBIDDEN'):
        with capture_reads(db) as scope:
            with verified_history_reader(scope.connection) as raw:
                with pytest.raises(sqlite3.DatabaseError):
                    raw.execute("UPDATE preserved SET x='forbidden'")
    db.rollback()
    assert db.execute('SELECT x FROM preserved').fetchone()[0]=='original'


def test_saved_long_evidence_replays_without_db_and_does_not_copy_prefix(lease_db,monkeypatch):
    con,_=lease_db;history.publish_temporary(con,candidate(con))
    con.execute('BEGIN IMMEDIATE')
    saved=evidence.capture(con,event_id='fixture-long',question='long evidence',captured_at=AT)
    con.rollback()
    ref=saved['payload']['packet']['annex_shadow']
    assert ref['contract']==long.CONTRACT
    assert saved['payload']['inputs']['planning']['annex_shadow']==ref
    assert any(q.get('kind')=='VERIFIED_SHADOW_REPLAY_DIGEST' for q in saved['payload']['source_readset'])
    monkeypatch.setattr(__import__('database'),'get_connection',lambda:pytest.fail('offline replay read DB'))
    assert evidence.replay(saved)['state']=='MATCH'


def test_default_planning_consumer_uses_readonly_long_ref(lease_db,monkeypatch):
    con,_=lease_db;history.publish_temporary(con,candidate(con))
    monkeypatch.setattr(binding,'capture_reference',lambda active,at:long.capture_reference(active,AT))
    context={'built_at':AT,'quantity':9,'state':'READY'}
    result=binding.attach_available_to_planning(context)
    assert result['annex_shadow']['contract']==long.CONTRACT and result['quantity']==9
    assert 'annex_shadow' not in context


def test_partial_v10_never_falls_back_or_returns_an_empty_verified_head(db):
    db.execute('DROP TABLE annex_shadow_publication');db.commit();db.execute('BEGIN')
    ref=binding.capture_reference(db,AT);db.rollback()
    assert ref['state']=='UNAVAILABLE' and ref['sequence'] is None


def test_existing_v10_wins_over_legacy_prototype(db):
    import annex_journal_schema as prototype
    history.publish_temporary(db,candidate(db))
    db.execute('BEGIN IMMEDIATE');prototype.apply_temporary(db);db.commit()
    db.execute('BEGIN');ref=binding.capture_reference(db,AT);db.rollback()
    assert ref['contract']==long.CONTRACT and ref['sequence']==1


def test_missing_database_never_creates_file_or_breaks_planning(tmp_path,monkeypatch):
    import database
    missing=tmp_path/'absent.db'
    monkeypatch.setattr(database,'require_database_path',lambda:str(missing))
    result=binding.attach_available_to_planning({'built_at':AT,'quantity':7})
    assert result['annex_shadow']['state']=='UNAVAILABLE' and result['quantity']==7
    assert not missing.exists()


def test_quality_does_not_show_old_valid_observation_as_latest_failed_age(db):
    db.execute("UPDATE indicator_meta SET fetch_status='failed' WHERE keyword='ICSA' AND date=(SELECT MAX(date) FROM market_indicators WHERE keyword='ICSA')")
    db.commit()
    result=report(db)['payload']['indicators']['ICSA']
    assert result['latest_fetch_status']=='failed' and result['latest_age_calendar_days'] is None
    assert result['latest_known_observation'] is not None


def test_real_comparison_capture_uses_owner_snapshot_and_writes_nothing(lease_db):
    con,_=lease_db;history.publish_temporary(con,candidate(con));before=con.total_changes
    con.execute('BEGIN');result=comparison.capture(con,AT);con.rollback()
    assert result['payload']['comparison']['shadow_reference']['contract']==long.CONTRACT
    assert result['payload']['writes'] is False and con.total_changes==before
    assert digest(result['payload'])==result['sha256']


def test_blocked_saved_order_keeps_reference_without_reusing_quantity(lease_db,monkeypatch):
    con,_=lease_db;history.publish_temporary(con,candidate(con));con.execute('BEGIN')
    saved=evidence.capture(con,event_id='long-order',question='구조화 매수 검토',captured_at=AT,
        request={'kind':'ORDER','ticker':'QLD','amount_krw':100000,'action':'BUY','funding_source':'EXISTING_CASH'})
    con.rollback()
    packet=saved['payload']['packet'];ref=packet['annex_shadow']
    assert packet['execution']['plan'] is None
    assert packet['execution']['quantity_authority'] is None
    assert saved['payload']['inputs']['planning']['annex_shadow']==ref
    monkeypatch.setattr(__import__('database'),'get_connection',lambda:pytest.fail('offline replay used DB'))
    assert evidence.replay(saved)['state']=='MATCH'


def test_comparison_reports_disagreement_without_changing_authority(db):
    from tests.test_decision_packet import _regime,_operations,_planning
    from advisor.context_builder import assemble_decision_packet
    item=candidate(db);history.publish_temporary(db,item)
    regime=_regime();regime['annex_d_4tier']['tier']='Red'
    operations=_operations();operations['market_context']['market_state']='Red'
    context=binding.attach_to_planning(_planning(),read(db))
    packet=assemble_decision_packet('difference',regime=regime,operations_snapshot=operations,planning_context=context,built_at=AT)
    before=deepcopy(packet)
    result=comparison.compare_packet(packet,checkpoint=item['checkpoint'])
    assert result['comparison_state']=='DIFFERENT_STATE' and result['production_connected'] is False
    assert packet==before


def test_readonly_inspector_has_no_ddl_or_file_mutation(lease_db,monkeypatch,tmp_path):
    import inspect_annex_shadow as inspector
    from pathlib import Path
    con,_=lease_db;history.publish_temporary(con,candidate(con))
    path=Path(con.execute('PRAGMA database_list').fetchone()[2]);before=path.read_bytes()
    result=inspector.run(path)
    assert result['payload']['writes'] is False and path.read_bytes()==before
    absent=tmp_path/'absent.db'
    with pytest.raises(FileNotFoundError):
        inspector.run(absent)
    assert not absent.exists()
    output=tmp_path/'report.json';output.write_text('preserve',encoding='utf-8')
    monkeypatch.setattr(inspector,'run',lambda database:result)
    assert inspector.main(['--write-report',str(output)])==1
    assert output.read_text(encoding='utf-8')=='preserve'


def test_active_history_reader_rejects_a_different_real_connection(db):
    other=sqlite3.connect(':memory:');other.execute('BEGIN');db.execute('BEGIN')
    try:
        with capture_reads(db):
            with pytest.raises(SnapshotError,match='OWNER_SNAPSHOT'):
                with verified_history_reader(other):
                    pytest.fail('another snapshot was allowed')
    finally:
        db.rollback();other.close()


def test_unknown_source_never_counts_as_trusted_latest_observation(db):
    latest=db.execute("SELECT MAX(date) FROM market_indicators WHERE keyword='ICSA'").fetchone()[0]
    before=report(db)['payload']['indicators']['ICSA']['known_observations']
    db.execute("UPDATE indicator_meta SET source='unknown' WHERE keyword='ICSA' AND date=?",(latest,));db.commit()
    result=report(db)['payload']['indicators']['ICSA']
    assert result['known_observations']==before-1
    assert result['latest_age_calendar_days'] is None
