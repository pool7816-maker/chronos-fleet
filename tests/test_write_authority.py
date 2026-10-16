"""Installed routing enforces readonly SQLite, not just hidden buttons."""
import json
import os
import socket
import sqlite3
from contextvars import copy_context
from threading import Thread

import pytest

import database
import host_config
import write_authority as authority


@pytest.fixture
def installed(tmp_path, monkeypatch):
    root = tmp_path / 'checkout'
    root.mkdir()
    db = tmp_path / 'storage' / 'chronos.db'
    db.parent.mkdir()
    with sqlite3.connect(db) as con:
        con.execute('CREATE TABLE facts(value)')
        con.execute('INSERT INTO facts VALUES(1)')
    for name in ('CHRONOS_DB_PATH','CHRONOS_ALLOW_LOCAL_DB','CHRONOS_FORCE_READ_ONLY','CHRONOS_WRITER_HOST','CHRONOS_RESEARCH_ROOT'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(host_config, 'ROOT', root)
    settings = {'schema_version':3,'database_role':'PRODUCTION','host_role':'PRIMARY',
        'writer_host':socket.gethostname(),'db_path':str(db),'advisor_root':str(tmp_path/'advisor'),
        'research_root':str(tmp_path/'research'),'write_policy':'API_ONLY'}
    def save(**changes):
        settings.update(changes)
        (root/'chronos.local.json').write_text(json.dumps(settings), encoding='utf-8')
    save()
    return db,save


def insert(value):
    with database.db_session(write=True) as con:
        con.execute('INSERT INTO facts VALUES(?)', (value,))


def test_api_only_default_and_fake_environment_cannot_write(installed, monkeypatch):
    db,_=installed
    monkeypatch.setenv('CHRONOS_SERVICE_CHANNEL','API')
    con=database.get_connection()
    try:
        assert con.execute('PRAGMA query_only').fetchone() == (1,)
        con.execute('PRAGMA query_only=OFF')
        with pytest.raises(sqlite3.OperationalError):
            con.execute('DELETE FROM facts')
    finally:
        con.close()
    assert sqlite3.connect(db).execute('SELECT * FROM facts').fetchall() == [(1,)]


@pytest.mark.parametrize('channel', ['API','COLLECTOR','MIGRATION'])
def test_explicit_trusted_channels_can_write_and_reset(installed, channel):
    with authority.service_scope(channel):
        insert(2)
    with pytest.raises(sqlite3.OperationalError):
        insert(3)


@pytest.mark.parametrize('channel', ['API','COLLECTOR'])
def test_frozen_denies_nonmigration_channels(installed, channel):
    _,save=installed
    save(write_policy='FROZEN')
    with authority.service_scope(channel), pytest.raises(sqlite3.OperationalError):
        insert(2)
    with authority.service_scope('MIGRATION'):
        insert(3)


def test_legacy_interface_cannot_grant_nested_service_scope(installed):
    with authority.legacy_interface():
        assert not authority.permitted('API')
        with pytest.raises(PermissionError), authority.service_scope('API'):
            insert(2)
        with pytest.raises(sqlite3.OperationalError):
            insert(3)


def test_force_ro_and_secondary_beat_trusted_scope(installed, monkeypatch):
    _,save=installed
    with authority.service_scope('API'):
        save(host_role='READ_ONLY')
        with pytest.raises(sqlite3.OperationalError):
            insert(2)
        save(host_role='PRIMARY')
        monkeypatch.setenv('CHRONOS_FORCE_READ_ONLY','1')
        with pytest.raises(sqlite3.OperationalError):
            insert(2)


def test_copied_context_is_available_to_lease_heartbeat_thread(installed):
    seen=[]
    with authority.service_scope('COLLECTOR'):
        thread=Thread(target=copy_context().run,args=(lambda: seen.append(authority.permitted()),))
        thread.start();thread.join()
    assert seen == [True]
    assert not authority.permitted()


def test_retirement_marker_blocks_stale_alias_and_no_fallback(installed, monkeypatch):
    db,_=installed
    (db.parent/(db.name+'.retired.json')).write_text('even malformed', encoding='utf-8')
    with pytest.raises(database.DatabaseUnavailable, match='Retired'):
        database.get_connection()
    with pytest.raises(database.DatabaseUnavailable, match='Retired'):
        database.resolve_database_target(candidate_paths=[str(db)])


def test_schema3_installer_preserves_frozen_policy(installed):
    _,save=installed
    save(write_policy='FROZEN')
    import setup_chronos
    value=setup_chronos.choose_paths(host_config.ROOT,None,None,False)
    assert value['schema_version']==3 and value['write_policy']=='FROZEN'


def test_invalid_policy_and_decorator_failure_reset(installed):
    _,save=installed
    save(write_policy='INVALID')
    with pytest.raises(host_config.HostConfigurationError):
        authority.permitted()
    save(write_policy='API_ONLY')
    @authority.service_writer('API')
    def failure():
        raise RuntimeError('expected')
    with pytest.raises(RuntimeError):
        failure()
    assert not authority.permitted()
