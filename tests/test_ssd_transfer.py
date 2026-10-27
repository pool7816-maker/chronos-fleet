"""Transfer preparation uses synthetic facts, local credential placeholders and exact review hashes."""
import json
from pathlib import Path
import socket
import sqlite3
from types import SimpleNamespace

import pytest

import host_config
import schema_migrations
import server_cutover as transfer


@pytest.fixture
def environment(tmp_path,monkeypatch):
    root=tmp_path/'checkout';root.mkdir()
    source=tmp_path/'drive'/'chronos.db';source.parent.mkdir()
    with sqlite3.connect(source) as con:
        con.execute('CREATE TABLE facts(value)');con.execute('INSERT INTO facts VALUES(42)')
        con.execute('CREATE TABLE schema_migrations(version,name,checksum)')
        con.execute("INSERT INTO schema_migrations VALUES(11,'preserved','hash')")
        con.execute('CREATE TABLE collect_lease(lease_name,expires_at)')
    (source.parent/'secrets.json').write_text('{"FRED_API_KEY":"fixture"}',encoding='utf-8')
    research=tmp_path/'research';research.mkdir();(research/'empty').mkdir()
    (research/'note.txt').write_text('한글 original',encoding='utf-8')
    advisor=tmp_path/'advisor';(advisor/'.codex').mkdir(parents=True)
    (advisor/'.codex/config.toml').write_text('[mcp_servers.chronos]\ncwd = '+json.dumps(str(root))+'\n',encoding='utf-8')
    target=tmp_path/'ssd'/'db'/'chronos.db';target.parent.mkdir(parents=True)
    new_research=tmp_path/'ssd'/'research'
    monkeypatch.setattr(schema_migrations,'inspect_schema',lambda con: SimpleNamespace(compatible=True,current_version=11))
    monkeypatch.setattr(host_config,'ROOT',root)
    for name in ('CHRONOS_DB_PATH','CHRONOS_WRITER_HOST','CHRONOS_RESEARCH_ROOT'):
        monkeypatch.delenv(name,raising=False)
    plan=transfer.make_plan(source,target,root=root,research_source=research,research_target=new_research,advisor_root=advisor)
    def freeze():
        settings={'schema_version':3,'database_role':'PRODUCTION','host_role':'PRIMARY',
            'writer_host':socket.gethostname(),'write_policy':'FROZEN','db_path':str(source),
            'advisor_root':str(advisor),'research_root':str(research)}
        (root/'chronos.local.json').write_text(json.dumps(settings),encoding='utf-8')
    return plan,freeze,source,target,research,new_research


def test_plan_does_not_modify_or_activate(environment,tmp_path):
    plan,_,source,target,_,new_research=environment
    assert not target.exists() and not new_research.exists()
    assert plan['activated'] is False and plan['automatic_migration'] is False
    assert plan['research_files']['empty']['kind']=='directory'
    assert 'fixture' not in json.dumps(plan)
    assert plan['contract']=='chronos.ssd_transfer.plan.v1'
    assert 'research_mode' not in plan
    assert plan['frozen_target_settings']['research_root']==str(new_research)


def _keep_source(plan):
    return transfer.make_plan(plan['source_db'],plan['target_db'],root=plan['root'],
        research_source=plan['research_source'],research_target=plan['research_target'],
        advisor_root=plan['advisor_root'],research_mode='KEEP_SOURCE')


def test_keep_source_archives_copy_without_forking_live_research(environment,tmp_path):
    old,freeze,source,target,research,archive=environment
    plan=_keep_source(old)
    assert plan['contract']=='chronos.ssd_transfer.plan.v2'
    assert plan['plan_sha256']!=old['plan_sha256']
    assert plan['frozen_target_settings']['research_root']==str(research)
    freeze()
    prepared=transfer.prepare(plan,plan['plan_sha256'],backup_directory=tmp_path/'backups')
    assert prepared['research_copy_role']=='RECOVERY_ARCHIVE'
    assert prepared['live_research_root']==str(research)
    assert not prepared['activated'] and not prepared['migration_applied']
    preserved=(archive/'note.txt').read_bytes()
    (research/'note.txt').write_text('new Drive revision',encoding='utf-8')
    # New source material is still selected by the actual installed host loader;
    # the recovery archive remains at the reviewed version.
    (host_config.ROOT/'chronos.local.json').write_text(json.dumps(plan['frozen_target_settings']),encoding='utf-8')
    assert host_config.configured('research_root','CHRONOS_RESEARCH_ROOT')==str(research)
    from chronos_mcp.research import ResearchCatalog,ResearchUnavailable
    assert ResearchCatalog().root()==research
    assert (archive/'note.txt').read_bytes()==preserved
    research.rename(research.with_name('disconnected-source'))
    with pytest.raises(ResearchUnavailable):
        ResearchCatalog().root()


def test_keep_source_rejects_silent_archive_promotion(environment):
    old,*_=environment
    plan=_keep_source(old)
    plan['frozen_target_settings']['research_root']=plan['research_target']
    payload={k:v for k,v in plan.items() if k!='plan_sha256'}
    plan['plan_sha256']=transfer.digest(payload)
    with pytest.raises(ValueError,match='Live research source'):
        transfer.validate_plan(plan,plan['plan_sha256'])


def test_research_mode_requires_v2_and_stable_choice(environment):
    plan,*_=environment
    with pytest.raises(ValueError,match='Unknown research'):
        transfer.make_plan(plan['source_db'],plan['target_db'],root=plan['root'],
            research_source=plan['research_source'],research_target=plan['research_target'],
            advisor_root=plan['advisor_root'],research_mode='GUESS')
    plan['research_mode']='KEEP_SOURCE'
    payload={k:v for k,v in plan.items() if k!='plan_sha256'}
    plan['plan_sha256']=transfer.digest(payload)
    with pytest.raises(ValueError,match='Version 1 research'):
        transfer.validate_plan(plan,plan['plan_sha256'])


def test_prepare_requires_frozen_and_preserves_original_everything(environment,tmp_path):
    plan,freeze,source,target,research,new_research=environment
    before=source.read_bytes()
    with pytest.raises(ValueError,match='FROZEN'):
        transfer.prepare(plan,plan['plan_sha256'],backup_directory=tmp_path/'backups')
    freeze()
    result=transfer.prepare(plan,plan['plan_sha256'],backup_directory=tmp_path/'backups')
    assert not result['activated'] and not result['migration_applied']
    assert source.read_bytes()==before
    with sqlite3.connect(target) as con:
        assert con.execute('SELECT * FROM facts').fetchall()==[(42,)]
        assert con.execute('SELECT * FROM schema_migrations').fetchall()==[(11,'preserved','hash')]
    assert (new_research/'empty').is_dir()
    assert (new_research/'note.txt').read_bytes()==(research/'note.txt').read_bytes()
    assert (target.parent/'secrets.json').read_bytes()==(source.parent/'secrets.json').read_bytes()
    with pytest.raises(ValueError,match='target'):
        transfer.prepare(plan,plan['plan_sha256'],backup_directory=tmp_path/'backups')


@pytest.mark.parametrize('mutation',['plan','secret','advisor','research','same_size_research','settings','lease'])
def test_changed_review_and_active_lease_fail_before_target_creation(environment,tmp_path,mutation):
    plan,freeze,source,target,research,_=environment
    freeze()
    if mutation=='plan': plan['target_db']=str(tmp_path/'unexpected.db')
    elif mutation=='secret': (source.parent/'secrets.json').write_text('changed')
    elif mutation=='advisor': (Path(plan['advisor_root'])/'.codex/config.toml').write_text('changed')
    elif mutation=='research': (research/'new.txt').write_text('new')
    elif mutation=='same_size_research': (research/'note.txt').write_bytes(b'x'*(research/'note.txt').stat().st_size)
    elif mutation=='settings':
        settings=host_config.load();settings['advisor_root']=str(tmp_path/'unexpected-advisor')
        (host_config.ROOT/'chronos.local.json').write_text(json.dumps(settings),encoding='utf-8')
    else:
        with sqlite3.connect(source) as con:
            con.execute("INSERT INTO collect_lease VALUES('collect_all','2999-01-01T00:00:00+00:00')")
    with pytest.raises(ValueError):
        transfer.prepare(plan,plan['plan_sha256'],backup_directory=tmp_path/'backups')
    assert not target.exists()
