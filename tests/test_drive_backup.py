"""Provider ACK must be backed by immutable copies and independent metadata read-back."""
import json
from pathlib import Path
import sqlite3

import pytest

import drive_backup as delivery
import server_backup as backup


@pytest.fixture
def bundle(tmp_path):
    source=tmp_path/'source.db'
    with sqlite3.connect(source) as con:
        con.execute('CREATE TABLE facts(value)');con.execute('INSERT INTO facts VALUES(42)')
    return backup.create_backup(source,tmp_path/'backups')


def fake_provider(*,wrong_hash=False,fail_manifest=False):
    copied={};payloads={};calls=[]
    def runner(config,argv):
        calls.append(argv)
        if argv[0]=='copyto':
            if argv[1].startswith(config['remote_name']+':'):
                Path(argv[2]).write_bytes(payloads[argv[1]])
                return ''
            path=Path(argv[1])
            if fail_manifest and path.suffix=='.json': raise delivery.DeliveryError('offline')
            assert '--immutable' in argv and '--checksum' in argv
            copied[argv[2]]={'IsDir':False,'Size':path.stat().st_size,'ID':'provider-id',
                           'Hashes':{'md5':'bad' if wrong_hash else delivery.md5(path)}}
            payloads[argv[2]]=path.read_bytes()
            return ''
        assert argv[0]=='lsjson' and '--stat' in argv and '--hash' in argv
        return json.dumps(copied[argv[1]])
    return runner,calls


def test_cloud_ack_includes_both_provider_objects_and_original_snapshot_time(bundle):
    runner,calls=fake_provider()
    config={'remote_name':'fixture','root_folder_id':'root-folder'}
    ack=delivery.upload(bundle,config,runner=runner)
    assert ack['cloud_verified'] and not ack['full_restore_certified']
    assert len(ack['provider_objects'])==2 and len(calls)==4
    assert ack['captured_at']==backup.verify(bundle)[0]['captured_at']


@pytest.mark.parametrize('kwargs',[{'wrong_hash':True},{'fail_manifest':True}])
def test_no_ack_on_mismatch_or_partial_upload(bundle,kwargs):
    runner,_=fake_provider(**kwargs)
    with pytest.raises(delivery.DeliveryError):
        delivery.upload(bundle,{'remote_name':'fixture','root_folder_id':'root-folder'},runner=runner)
    backup.verify(bundle)


def test_downloaded_cloud_bundle_is_verified_without_activating_or_overwriting(bundle,tmp_path):
    runner,_=fake_provider()
    config={'remote_name':'fixture','root_folder_id':'root-folder'}
    delivery.upload(bundle,config,runner=runner)
    target=tmp_path/'recovered'
    proof=delivery.recover(bundle.name,config,target,runner=runner)
    assert proof['cloud_download_verified'] and not proof['activated']
    assert not proof['full_restore_certified']
    with backup.readonly(proof['database']) as con:
        assert con.execute('SELECT * FROM facts').fetchall()==[(42,)]
    with pytest.raises(delivery.DeliveryError,match='Absent'):
        delivery.recover(bundle.name,config,target,runner=runner)


@pytest.mark.parametrize('name',['../chronos_bad.json','fixture:chronos_bad.json','chronos_a.json/evil','not-a-bundle.json'])
def test_recovery_rejects_remote_paths_before_network_or_local_creation(name,tmp_path):
    def forbidden(*_): raise AssertionError('must not contact provider')
    with pytest.raises(delivery.DeliveryError):
        delivery.recover(name,{},tmp_path/'new',runner=forbidden)
    assert not (tmp_path/'new').exists()


def test_private_config_requires_own_client_and_never_grants_all_drive_access(tmp_path,monkeypatch):
    for name in tuple(__import__('os').environ):
        if name.startswith('RCLONE_'): monkeypatch.delenv(name)
    binary=tmp_path/'rclone.exe';binary.write_bytes(b'fixture helper')
    credentials=tmp_path/'private.ini'
    config=tmp_path/'delivery.json'
    config.write_text(json.dumps({'schema_version':1,'rclone_exe':str(binary),
        'rclone_sha256':backup.sha256(binary),'rclone_config':str(credentials),
        'remote_name':'fixture','root_folder_id':'fixture-root-folder'}),encoding='utf-8')
    base='[fixture]\ntype = drive\nscope = drive.file\nroot_folder_id = fixture-root-folder\ntoken = {"refresh_token":"fixture"}\n'
    credentials.write_text(base,encoding='utf-8')
    with pytest.raises(delivery.DeliveryError,match='Dedicated Google'):
        delivery.load(config)
    own='client_id = fixture.apps.googleusercontent.com\nclient_secret = fixture\n'
    credentials.write_text(base+own,encoding='utf-8')
    assert delivery.load(config)['remote_name']=='fixture'
    credentials.write_text((base+own).replace('drive.file','drive'),encoding='utf-8')
    with pytest.raises(delivery.DeliveryError,match='app-file'): delivery.load(config)
    credentials.write_text(base+own,encoding='utf-8')
    monkeypatch.setenv('RCLONE_CONFIG','unexpected')
    with pytest.raises(delivery.DeliveryError,match='overrides'): delivery.load(config)


def test_malformed_credential_error_does_not_print_token_line(tmp_path,monkeypatch,capsys,bundle):
    sentinel='private-never-print-this'
    def malformed(_):
        import configparser
        raise configparser.ParsingError(sentinel)
    monkeypatch.setattr(delivery,'load',malformed)
    assert delivery.main(['--config',str(tmp_path/'private.json'),'--manifest',str(bundle)])==1
    assert sentinel not in capsys.readouterr().out
