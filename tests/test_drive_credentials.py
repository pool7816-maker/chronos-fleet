import json
from pathlib import Path
from types import SimpleNamespace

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


def test_secret_is_stdin_only_original_is_preserved_and_new_private_config_is_not_overwritten(tmp_path,monkeypatch):
    source=client(tmp_path);original=source.read_bytes()
    directory=tmp_path/'private';directory.mkdir()
    config={'rclone_config':str(directory/'rclone.conf'),'rclone_exe':'fixture-helper','rclone_sha256':'a'*64}
    monkeypatch.setattr(setup,'private_directory',lambda _: None)
    def obscure(command,**kwargs):
        assert 'private-secret-fixture' not in ' '.join(command)
        assert kwargs['input']=='private-secret-fixture'
        return SimpleNamespace(returncode=0,stdout='obscured_fixture')
    monkeypatch.setattr(setup.subprocess,'run',obscure)
    assert setup.prepare(source,config)['prepared']
    assert 'private-secret-fixture' not in Path(config['rclone_config']).read_text(encoding='utf-8')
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
