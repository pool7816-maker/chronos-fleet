"""Plans/parsing and early rejection without modifying OS tasks or real storage."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile

import pytest

ROOT=Path(__file__).resolve().parents[1]
pytestmark=pytest.mark.skipif(os.name!='nt',reason='Windows task/provisioning contracts')


def invoke(script,*arguments):
    return subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',str(script),*arguments],
                          capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=20,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))


@pytest.mark.parametrize('role',['SERVER','COLLECTOR','BACKUP','MONITOR'])
def test_default_task_plan_never_registers_or_starts(role):
    result=invoke(ROOT/'setup_server_unattended.ps1','-Role',role)
    assert result.returncode==0,result.stderr
    value=json.loads(result.stdout)
    assert not value['register'] and not value['start'] and not value['unattendedCertified']
    assert value['userSid']=='S-1-5-19' and value['logon']=='ServiceAccount' and value['runLevel']=='Limited'


def test_storage_plan_creates_no_directory_and_rejects_checkout_target(tmp_path):
    # pytest's private temp may live inside the checkout. Storage must not.
    with tempfile.TemporaryDirectory(prefix='chronos-storage-fixture-',dir=ROOT.parent) as directory:
        target=Path(directory)/'new-private'
        result=invoke(ROOT/'provision_server_storage.ps1','-StorageRoot',str(target))
        assert result.returncode==0,result.stderr
        assert not target.exists() and not json.loads(result.stdout)['permissionsChanged']
    blocked=invoke(ROOT/'provision_server_storage.ps1','-StorageRoot',str(ROOT/'data'))
    assert blocked.returncode!=0


def test_frozen_collection_is_rejected_before_runtime_or_registration(tmp_path):
    script=tmp_path/'setup_server_unattended.ps1'
    shutil.copyfile(ROOT/script.name,script)
    settings={'schema_version':3,'database_role':'PRODUCTION','host_role':'PRIMARY','writer_host':socket.gethostname(),
              'write_policy':'FROZEN','db_path':str(tmp_path/'absent.db')}
    (tmp_path/'chronos.local.json').write_text(json.dumps(settings),encoding='utf-8')
    result=invoke(script,'-Role','COLLECTOR','-Apply')
    assert result.returncode!=0 and 'FROZEN' in result.stderr
    assert not (tmp_path/'absent.db').exists()


def test_startup_monitor_powershell_parses_without_actions():
    names=['run_server_pilot.ps1','run_unattended.ps1','setup_server_unattended.ps1','inspect_server_environment.ps1',
           'run_server_notifications.ps1','setup_server_notifications.ps1']
    paths=','.join("'"+str(ROOT/name).replace("'","''")+"'" for name in names)
    code="$ErrorActionPreference='Stop'; foreach($path in @("+paths+")) { $tokens=$null; $errors=$null; [System.Management.Automation.Language.Parser]::ParseFile($path,[ref]$tokens,[ref]$errors) | Out-Null; if($errors.Count){throw 'PowerShell parse failed'} }; 'PARSED'"
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],capture_output=True,text=True,timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    assert result.returncode==0 and 'PARSED' in result.stdout,result.stderr


def test_default_notification_plan_never_registers_sends_or_starts():
    result=invoke(ROOT/'setup_server_notifications.ps1')
    assert result.returncode==0,result.stderr
    value=json.loads(result.stdout)
    assert not value['register'] and not value['start'] and not value['networkExecuted']
    assert value['userSid']=='S-1-5-19' and value['repeatMinutes']==1 and value['startup']
