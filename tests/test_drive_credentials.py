import configparser
import json
import os
import subprocess
from pathlib import Path

import pytest

import setup_drive_credentials as setup


def client(tmp_path, **changes):
    value={'client_id':'fixture.apps.googleusercontent.com','client_secret':'private-secret-fixture',
           'auth_uri':'https://accounts.google.com/o/oauth2/auth','token_uri':'https://oauth2.googleapis.com/token'}
    path=tmp_path/'downloaded.json';path.write_text(json.dumps({'installed':{**value,**changes}}),encoding='utf-8')
    return path


@pytest.mark.parametrize('changes',[{'auth_uri':'https://example.com/auth'}, {'token_uri':'http://oauth2.googleapis.com/token'},
                                  {'client_id':'not-google'}, {'client_secret':''}])
def test_only_google_desktop_client_is_accepted(tmp_path,changes):
    with pytest.raises(ValueError): setup.desktop_client(client(tmp_path,**changes))


def test_secret_is_native_private_file_only_original_is_preserved_and_config_is_not_overwritten(tmp_path,monkeypatch):
    source=client(tmp_path);original=source.read_bytes()
    directory=tmp_path/'private';directory.mkdir()
    config={'rclone_config':str(directory/'rclone.conf'),'rclone_exe':'fixture-helper','rclone_sha256':'a'*64}
    monkeypatch.setattr(setup,'private_directory',lambda _: None)
    def unexpected_process(*args,**kwargs):
        raise AssertionError('Preparing native Drive credentials must not pass secrets to a subprocess')
    monkeypatch.setattr(setup.subprocess,'run',unexpected_process)
    result=setup.prepare(source,config)
    assert result['prepared'] and 'private-secret-fixture' not in json.dumps(result)
    saved=configparser.ConfigParser(interpolation=None);saved.read(config['rclone_config'],encoding='utf-8')
    assert saved['chronos-backup']['client_secret']=='private-secret-fixture'
    assert source.read_bytes()==original
    with pytest.raises(ValueError,match='overwritten'): setup.prepare(source,config)


def test_finalize_reuses_known_folder_after_interrupted_pin_without_nested_creation(tmp_path,monkeypatch):
    folder='fixture-folder-id'
    (tmp_path/'rclone.conf').write_text('[chronos-backup]\nclient_id = fixture.apps.googleusercontent.com\n'
        'token = {"refresh_token":"fixture"}\nroot_folder_id = '+folder+'\n',encoding='utf-8')
    (tmp_path/'folder-intent.json').write_text(json.dumps({'folder_name':'known-folder'}))
    (tmp_path/'folder-provider-id.json').write_text(json.dumps({'folder_name':'known-folder','root_folder_id':folder}))
    config={'rclone_config':str(tmp_path/'rclone.conf'),'remote_name':'chronos-backup'}
    monkeypatch.setattr(setup,'private_directory',lambda _: None)
    monkeypatch.setattr(setup,'load_delivery',lambda _: {})
    calls=[]
    def runner(_,arguments): calls.append(arguments);return ''
    result=setup.finalize(config,runner=runner)
    assert result['root_folder_id']==folder and not result['database_uploaded']
    assert len(calls)==1 and calls[0][0]=='config' and 'false' in calls[0]


def test_broker_setup_requires_dedicated_directory_and_reconciles_existing_remote_folder(tmp_path, monkeypatch):
    import broker_review_store
    from server_backup import sha256

    root = tmp_path/'broker-backup'
    directory = root/'drive-credentials'
    directory.mkdir(parents=True)
    helper = tmp_path/'rclone.exe'
    helper.write_bytes(b'fixture helper')
    monkeypatch.setattr(setup, 'BACKUP_ROOT', root)
    with pytest.raises(ValueError):
        setup.settings(helper, sha256(helper), tmp_path, purpose='broker-recovery')
    with pytest.raises(ValueError):
        setup.settings(helper, sha256(helper), directory)
    config = setup.settings(helper, sha256(helper), directory, purpose='broker-recovery')
    monkeypatch.setattr(setup, 'private_directory', lambda _: None)
    setup.prepare(client(tmp_path), config)
    native = Path(config['rclone_config'])
    assert native.read_text().splitlines()[0] == '[chronos-broker-recovery]'
    with native.open('a') as stream:
        stream.write('token = {"refresh_token":"fixture"}\n')
    (directory/'folder-intent.json').write_text(json.dumps({'folder_name':'existing-broker-folder'}))
    monkeypatch.setattr(setup, 'load_delivery', lambda _: {})
    protected, calls = [], []
    monkeypatch.setattr(broker_review_store, '_secure_new', lambda path, **_: protected.append(path))

    def runner(_, arguments):
        calls.append(arguments)
        if arguments[0] == 'lsjson':
            return json.dumps([{'Name':'existing-broker-folder', 'IsDir':True, 'ID':'isolated-folder-id'}])
        return ''

    assert setup.finalize(config, runner=runner)['root_folder_id'] == 'isolated-folder-id'
    assert [call[0] for call in calls] == ['lsjson', 'config']
    assert protected == [directory/'drive-delivery.json']


def test_windows_acl_check_survives_foreign_powershell_module_path_and_rejects_inherited_acl(tmp_path,monkeypatch):
    if os.name != 'nt':
        pytest.skip('Windows ACL integration')
    import ctypes
    if not ctypes.windll.shell32.IsUserAnAdmin():
        pytest.skip('Protected Admins/System/LocalService fixture needs an elevated Windows account')
    directory=tmp_path/'private';directory.mkdir()
    shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    environment={**os.environ,'CHRONOS_TEST_PRIVATE_DIRECTORY':str(directory),
                 'PSModulePath':str(shell.parent/'Modules')}
    script="""$ErrorActionPreference='Stop';
    $a=New-Object System.Security.AccessControl.DirectorySecurity;
    $a.SetAccessRuleProtection($true,$false);
    foreach($sid in @('S-1-5-18','S-1-5-32-544','S-1-5-19')){
      $s=New-Object System.Security.Principal.SecurityIdentifier($sid);
      $r=New-Object System.Security.AccessControl.FileSystemAccessRule($s,'FullControl','ContainerInherit,ObjectInherit','None','Allow');
      $a.AddAccessRule($r)
    };Set-Acl -LiteralPath $env:CHRONOS_TEST_PRIVATE_DIRECTORY -AclObject $a
    """
    subprocess.run([str(shell),'-NoProfile','-NonInteractive','-Command',script],env=environment,
                   capture_output=True,check=True,timeout=15,
                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    monkeypatch.setenv('PSModulePath',str(tmp_path/'foreign-modules'))
    setup.private_directory(directory)
    inherited=tmp_path/'inherited';inherited.mkdir()
    with pytest.raises(ValueError,match='Protected'):
        setup.private_directory(inherited)
