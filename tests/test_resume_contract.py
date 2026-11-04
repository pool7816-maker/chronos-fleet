"""Resume definitions and pinned updates, with no changes to Windows tasks."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows task contracts')


def powershell(script):
    env = dict(os.environ)
    env['PSModulePath'] = str(Path(env.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/Modules')
    return subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                           '-File', str(script)], capture_output=True, text=True, encoding='utf-8', errors='replace',
                          timeout=30, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


FIXTURE = r'''
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'unattended_task_contract.ps1')
$repoRoot=$PSScriptRoot
$boot=[pscustomobject]@{CimClass=@{CimClassName='MSFT_TaskBootTrigger'};Enabled=$true}
$repeat=[pscustomobject]@{CimClass=@{CimClassName='MSFT_TaskTimeTrigger'};Enabled=$true;Repetition=@{Interval='PT2M'}}
$action=[pscustomobject]@{Execute=(Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe');
    Arguments=('-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "'+(Join-Path $repoRoot 'run_unattended.ps1')+'" -Role BACKUP');WorkingDirectory=$repoRoot}
$global:fixtureTask=[pscustomobject]@{Actions=@($action);Principal=@{UserId='S-1-5-19';LogonType='ServiceAccount';RunLevel='Limited'};
    Settings=@{MultipleInstances=2;StartWhenAvailable=$true;WakeToRun=$false};Triggers=@($boot,$repeat);State='Ready'}
$task=$global:fixtureTask
$global:fixtureSets=0
function Get-ScheduledTask { param($TaskName,$TaskPath) if($TaskName -eq 'ChronosFleet_Unattended_BACKUP'){return $global:fixtureTask} }
function Export-ScheduledTask { param($TaskName,$TaskPath) return '<Task>reviewed fixture</Task>' }
function Set-ScheduledTask { param($TaskName,$TaskPath,$Trigger) if($TaskPath -cne '\'){throw 'Wrong task folder'}; $global:fixtureSets++;$global:fixtureTask.Triggers=$Trigger }
function Register-ScheduledTask { throw 'Registration forbidden' }
function Start-ScheduledTask { throw 'Starting forbidden' }
function Get-TimeZone { return @{Id='Korea Standard Time'} }
'''


def prepare(tmp_path, code):
    for name in ('unattended_task_contract.ps1', 'setup_server_unattended.ps1'):
        shutil.copyfile(ROOT / name, tmp_path / name)
    config = {'schema_version': 3, 'write_policy': 'API_ONLY', 'host_role': 'PRIMARY',
              'database_role': 'PRODUCTION', 'writer_host': os.environ['COMPUTERNAME'],
              'db_path': str(tmp_path / 'absent.db')}
    (tmp_path / 'chronos.local.json').write_text(json.dumps(config), encoding='utf-8')
    script = tmp_path / 'fixture.ps1'
    script.write_text(FIXTURE + code, encoding='utf-8')
    return powershell(script)


@pytest.mark.parametrize('mutation,status,bound', [
    ('', 'PENDING', True),
    ('$task.Triggers+=New-ChronosResumeTrigger', 'READY', True),
    ('$event=New-ChronosResumeTrigger;$event.Subscription="wrong";$task.Triggers+=$event', 'INVALID', False),
    ('$task.Triggers+=New-ChronosResumeTrigger;$task.Triggers+=New-ChronosResumeTrigger', 'INVALID', False),
    ('$event=New-ChronosResumeTrigger;$event.Enabled=$false;$task.Triggers+=$event', 'INVALID', False),
    ('$event=New-ChronosResumeTrigger;$event.Delay="PT1M";$task.Triggers+=$event', 'INVALID', False),
    ('$task.Settings.WakeToRun=$true', 'PENDING', False),
    ('$task.Settings.MultipleInstances=0', 'PENDING', False),
])
def test_legacy_ready_and_unsafe_definitions(tmp_path, mutation, status, bound):
    result = prepare(tmp_path, mutation + '\nGet-ChronosTaskBinding $task BACKUP $repoRoot | ConvertTo-Json -Compress')
    assert result.returncode == 0, result.stderr
    actual = json.loads(result.stdout)
    assert actual == {'bound': bound, 'resume_status': status}
    assert not (tmp_path / 'absent.db').exists()


@pytest.mark.parametrize('changed_hash,ready,expected_sets', [(False, False, 1), (True, False, 0), (False, True, 0)])
def test_pinned_resume_update_modifies_only_triggers(tmp_path, changed_hash, ready, expected_sets):
    code = ('$task.Triggers+=New-ChronosResumeTrigger\n' if ready else '') + r'''
$sha=Get-ChronosTaskXmlHash (Export-ScheduledTask)
''' + ('$sha="' + '0'*64 + '"\n' if changed_hash else '') + r'''
try { & (Join-Path $PSScriptRoot 'setup_server_unattended.ps1') -Role BACKUP -AddResumeTrigger -ExpectedTaskSha256 $sha -Apply }
catch { if($_.Exception.Message -notlike '*definition changed*'){throw} }
@{sets=$global:fixtureSets;binding=(Get-ChronosTaskBinding $task BACKUP $repoRoot);triggers=@($task.Triggers).Count} |
    ConvertTo-Json -Depth 5 -Compress | Set-Content -LiteralPath (Join-Path $PSScriptRoot 'result.json') -Encoding UTF8
'''
    result = prepare(tmp_path, code)
    assert result.returncode == 0, result.stderr
    actual = json.loads((tmp_path / 'result.json').read_text(encoding='utf-8-sig'))
    assert actual['sets'] == expected_sets and actual['binding']['bound']
    assert actual['triggers'] == (2 if changed_hash else 3)
    assert actual['binding']['resume_status'] == ('PENDING' if changed_hash else 'READY')
    assert not (tmp_path / 'absent.db').exists()


def test_resume_query_matches_only_system_wake_event(tmp_path):
    code = r'''
[xml]$query=Get-ChronosResumeSubscription
$xpath=$query.QueryList.Query.Select.InnerText
$events=@(
    '<Event><System><Provider Name="Microsoft-Windows-Power-Troubleshooter"/><EventID>1</EventID></System></Event>',
    '<Event><System><Provider Name="Microsoft-Windows-Kernel-Power"/><EventID>1</EventID></System></Event>',
    '<Event><System><Provider Name="Microsoft-Windows-Power-Troubleshooter"/><EventID>42</EventID></System></Event>')
$matches=@($events | ForEach-Object { [xml]$event=$_; $null -ne $event.SelectSingleNode($xpath) })
@{matches=$matches;path=$query.QueryList.Query.Select.Path;sets=$global:fixtureSets} | ConvertTo-Json -Compress
'''
    result = prepare(tmp_path, code)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {'matches': [True, False, False], 'path': 'System', 'sets': 0}


def test_real_cim_inheritance_satisfies_scheduler_parameter_binding_without_registration(tmp_path):
    code = r'''
function Assert-TypedTrigger {
    param([PSTypeName('Microsoft.Management.Infrastructure.CimInstance#MSFT_TaskTrigger')]
          [Microsoft.Management.Infrastructure.CimInstance[]]$Trigger)
    if(@($Trigger).Count -ne 1 -or $Trigger[0].CimClass.CimClassName -cne 'MSFT_TaskEventTrigger'){throw 'Wrong trigger'}
    @{typed=$true;sets=$global:fixtureSets}|ConvertTo-Json -Compress
}
Assert-TypedTrigger -Trigger (New-ChronosResumeTrigger)
'''
    result = prepare(tmp_path, code)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {'typed': True, 'sets': 0}
