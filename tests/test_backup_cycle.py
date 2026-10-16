import json
import sqlite3
from pathlib import Path

import pytest

import backup_cycle
import database
import server_backup as backup


def test_unchanged_snapshot_reuses_database_but_preserves_old_manifest(tmp_path):
    source=tmp_path/'source.db'
    with sqlite3.connect(source) as con:
        con.execute('CREATE TABLE facts(value)');con.execute('INSERT INTO facts VALUES(1)')
    directory=tmp_path/'backups'
    first=backup.create_backup(source,directory)
    original=first.read_bytes()
    second=backup.create_backup(source,directory,reuse_manifest=first)
    v1,db1=backup.verify(first);v2,db2=backup.verify(second)
    assert first!=second and db1==db2 and v2['reused_database']
    assert v2['captured_at']>v1['captured_at']
    assert first.read_bytes()==original and len(list(directory.glob('*.db')))==1
    with sqlite3.connect(source) as con: con.execute('INSERT INTO facts VALUES(2)')
    third=backup.create_backup(source,directory,reuse_manifest=second)
    v3,db3=backup.verify(third)
    assert db3!=db2 and not v3['reused_database']
    assert v3['inventory']['tables']['facts']['rows']==2


def test_failed_delivery_never_creates_new_ack_and_success_is_separate_from_manifest(tmp_path,monkeypatch):
    source=tmp_path/'source.db'
    with sqlite3.connect(source) as con: con.execute('CREATE TABLE facts(value)')
    monkeypatch.setattr(database,'require_database_path',lambda: str(source))
    monkeypatch.setattr(backup_cycle,'load_delivery',lambda _: {})
    config={'db_path':str(source),'backup_directory':str(tmp_path/'backups'),'delivery_config':str(tmp_path/'private.json')}
    def failure(*_): raise RuntimeError('offline')
    with pytest.raises(RuntimeError): backup_cycle.run(config,uploader=failure)
    assert not list((tmp_path/'backups').glob('ack_*.json'))
    assert backup.status(tmp_path/'backups')['available']
    def success(manifest,delivery):
        value,_=backup.verify(manifest)
        return {'contract':'chronos.drive_backup.ack.v1','cloud_verified':True,'manifest_file':manifest.name,
                'manifest_sha256':backup.sha256(manifest),'database_sha256':value['database_sha256'],
                'captured_at':value['captured_at'],'source_path':str(source),'root_folder_id':delivery.get('root_folder_id')}
    result=backup_cycle.run(config,uploader=success)
    assert result['cloud_verified']
    assert Path(result['ack']).exists()
    assert backup.status(tmp_path/'backups')['invalid_newer_bundles']==[]
    with pytest.raises(ValueError,match='snapshot'):
        backup_cycle.run(config,uploader=lambda *_: {'cloud_verified':True})
