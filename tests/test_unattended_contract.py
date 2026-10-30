"""Plans/parsing and early rejection without modifying OS tasks or real storage."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import shlex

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
    shutil.copyfile(ROOT/'unattended_task_contract.ps1',tmp_path/'unattended_task_contract.ps1')
    settings={'schema_version':3,'database_role':'PRODUCTION','host_role':'PRIMARY','writer_host':socket.gethostname(),
              'write_policy':'FROZEN','db_path':str(tmp_path/'absent.db')}
    (tmp_path/'chronos.local.json').write_text(json.dumps(settings),encoding='utf-8')
    result=invoke(script,'-Role','COLLECTOR','-Apply')
    assert result.returncode!=0 and 'FROZEN' in result.stderr
    assert not (tmp_path/'absent.db').exists()


def test_startup_monitor_powershell_parses_without_actions():
    names=['run_server_pilot.ps1','run_unattended.ps1','setup_server_unattended.ps1','inspect_server_environment.ps1',
           'run_server_notifications.ps1','setup_server_notifications.ps1','unattended_task_contract.ps1']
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


@pytest.mark.parametrize('installer,role',[
    ('setup_server_unattended.ps1','SERVER'),('setup_server_notifications.ps1',None)])
def test_planned_bootstrap_runs_only_fixture_with_inherited_restricted_policy(tmp_path,installer,role):
    extra=('-Role',role) if role else ()
    plan=invoke(ROOT/installer,*extra)
    assert plan.returncode==0,plan.stderr
    value=json.loads(plan.stdout)
    assert value['executionPolicy']=='Bypass' and value['executionPolicyScope']=='Process'
    fixture=tmp_path/'local fixture.ps1'
    fixture.write_text('param([string]$Role)\n$ErrorActionPreference="Stop"\n@{policy=[string](Get-ExecutionPolicy);role=$Role;fixture=$true}|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $PSScriptRoot "bootstrap-result.json") -Encoding utf8\n',encoding='utf-8')
    arguments=[part[1:-1] if part.startswith('"') and part.endswith('"') else part
               for part in shlex.split(value['arguments'],posix=False)]
    # Substitute only the file; retain the actual installer's remaining launch
    # arguments. No real runner, registry policy, task or database is touched.
    arguments[arguments.index('-File')+1]=str(fixture)
    environment=dict(os.environ,PSExecutionPolicyPreference='Restricted')
    # The service starts Windows PowerShell 5.1 with its own modules; do not
    # inherit the development parent's PowerShell 7 module search path.
    environment['PSModulePath']=str(Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/Modules')
    blocked=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',str(fixture)],
        env=environment,capture_output=True,timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    assert blocked.returncode!=0
    result=subprocess.run(['powershell.exe',*arguments],env=environment,capture_output=True,
        text=True,encoding='utf-8',errors='replace',timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    assert result.returncode==0,result.stderr
    # Verify durable execution as well as exit status; a nonterminating
    # PowerShell error must never be accepted as successful execution.
    observed=json.loads((tmp_path/'bootstrap-result.json').read_text(encoding='utf-8-sig'))
    assert observed['fixture'] and observed['policy']=='Bypass' and observed['role']==(role or '')
    assert environment['PSExecutionPolicyPreference']=='Restricted'


def test_monitor_inspector_runs_under_inherited_restricted_policy(tmp_path,monkeypatch):
    import server_monitor
    fixture=tmp_path/'inspect_server_environment.ps1'
    fixture.write_text('@{contract="chronos.server_environment.v1";policy=[string](Get-ExecutionPolicy);fixture=$true}|ConvertTo-Json\n',encoding='utf-8')
    monkeypatch.setenv('PSExecutionPolicyPreference','Restricted')
    observed=server_monitor.inspect_environment(tmp_path)
    assert observed['fixture'] and observed['policy']=='Bypass'
    assert os.environ['PSExecutionPolicyPreference']=='Restricted'
