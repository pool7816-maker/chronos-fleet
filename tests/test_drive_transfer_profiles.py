"""Bounded helper invocations; no live helper/network/credentials."""
import json
import subprocess
from types import SimpleNamespace

import pytest

import drive_backup as drive


@pytest.fixture
def config(tmp_path,monkeypatch):
    import os
    for key in tuple(os.environ):
        if key.startswith('RCLONE_'):monkeypatch.delenv(key)
    helper=tmp_path/'rclone.exe';helper.write_bytes(b'fixture helper')
    return {'rclone_exe':str(helper),'rclone_sha256':drive.sha256(helper),
            'rclone_config':str(tmp_path/'private.ini'),'remote_name':'fixture'}


@pytest.mark.parametrize('profile,operation,idle,wall,chunk',[
    ('periodic','copyto','30s',90,False),('recovery_large','copyto','120s',600,True),
    ('recovery_large','lsjson','30s',90,False),('periodic','lsjson','30s',90,False)])
def test_finite_command_budget_and_tls_defaults(config,monkeypatch,profile,operation,idle,wall,chunk,tmp_path):
    local=tmp_path/'file';local.write_bytes(b'fixture')
    calls=[]
    def run(command,**kwargs):
        calls.append((command,kwargs));return SimpleNamespace(returncode=0,stdout='[]',stderr='')
    monkeypatch.setattr(drive.subprocess,'run',run)
    args=([operation,str(local),'fixture:file','--immutable','--checksum'] if operation=='copyto'
          else [operation,'fixture:file','--stat','--hash'])
    drive.runner_for(profile)(config,args)
    command,kw=calls[0]
    assert kw['timeout']==wall and command[command.index('--timeout')+1]==idle
    assert command[command.index('--contimeout')+1]=='10s' and '--no-check-certificate' not in command
    assert ('--drive-chunk-size' in command)==chunk
    if chunk:assert command[command.index('--drive-chunk-size')+1]=='1Mi'
    assert '--retries' in command and command[command.index('--retries')+1]=='1'


@pytest.mark.parametrize('failure,code,kind',[
    ('process','PROCESS_TIMEOUT','PROCESS'),('network','NETWORK_TIMEOUT','CONNECT_OR_IDLE'),
    ('helper','HELPER_FAILED',None),('os','HELPER_UNAVAILABLE',None)])
def test_errors_contain_only_safe_diagnostics(config,monkeypatch,failure,code,kind,tmp_path):
    secret='NEVER_PRINT_PRIVATE_TOKEN_OR_LOCATOR'
    local=tmp_path/'bundle';local.write_bytes(b'data')
    def run(command,**kwargs):
        if failure=='process':raise subprocess.TimeoutExpired([secret],600,output=secret,stderr=secret)
        if failure=='os':raise OSError(secret)
        return SimpleNamespace(returncode=1,stdout=secret,stderr=secret+(' i/o timeout' if failure=='network' else ' failed'))
    monkeypatch.setattr(drive.subprocess,'run',run)
    with pytest.raises(drive.DeliveryError) as caught:
        drive.runner_for('recovery_large')(config,['copyto',str(local),'fixture:'+secret,'--immutable','--checksum'])
    error=caught.value
    assert error.diagnostic['code']==code and error.diagnostic['timeout_kind']==kind
    assert error.diagnostic['stage']=='copy' and error.diagnostic['bytes']==4
    assert secret not in str(error) + json.dumps(error.diagnostic)
    assert error.__cause__ is None and error.__suppress_context__


def test_helper_change_and_environment_override_rejected_before_launch(config,monkeypatch):
    def forbidden(*a,**kw):raise AssertionError('must not launch helper')
    monkeypatch.setattr(drive.subprocess,'run',forbidden)
    monkeypatch.setenv('RCLONE_CONFIG','private override')
    with pytest.raises(drive.DeliveryError,match='overrides'):drive._run(config,['lsjson','fixture:'])
    monkeypatch.delenv('RCLONE_CONFIG')
    config['rclone_sha256']='0'*64
    with pytest.raises(drive.DeliveryError,match='binary changed'):drive._run(config,['lsjson','fixture:'])
