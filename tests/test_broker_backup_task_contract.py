from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows Task Scheduler plan')
SCRIPT = Path(__file__).resolve().parents[1] / 'setup_broker_backup_task.ps1'


def _powershell():
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    return [str(shell), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass']


def _run(*arguments, script=SCRIPT):
    return subprocess.run([*_powershell(), '-File', str(script), *arguments], capture_output=True, timeout=15)


def test_unpinned_task_plan_is_read_only_and_keeps_backup_separate():
    result = _run()
    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')
    value = json.loads(result.stdout.decode('utf-8-sig'))
    assert value['status'] == 'PLAN_ONLY' and value['planSha256'] is None
    assert value['register'] is value['start'] is value['networkExecuted'] is False
    plan = value['plan']
    assert plan['taskName'] == 'ChronosFleet_BrokerRecovery_Backup_Daily'
    assert plan['registrationMode'] == 'CreateOnly'
    assert plan['userSid'] == 'S-1-5-19' and plan['logonType'] == 'ServiceAccount'
    assert plan['runLevel'] == 'Limited' and plan['executionTimeLimit'] == 'PT20M'
    assert plan['startWhenAvailable'] and not plan['wakeToRun']
    assert plan['multipleInstances'] == 'IgnoreNew' and plan['restartCount'] == 0
    assert plan['startBoundary'].endswith('T11:10:00+09:00') and plan['daysInterval'] == 1
    start = datetime.fromisoformat(plan['startBoundary'])
    assert datetime.now(timezone.utc) < start < datetime.now(timezone.utc) + timedelta(days=1, minutes=3)
    assert plan['execute'] == r'D:\chronos-fleet\venv\Scripts\python.exe'
    assert plan['arguments'] == (
        r'-B -E -s -X utf8 "D:\chronos-fleet\broker_backup_worker.py"'
        r' --config "D:\chronos-data\broker-backup\config.json"'
        ' --expected-config-sha256 [review-required] --apply'
    )


@pytest.mark.parametrize(('arguments', 'error'), [
    (('-Apply',), 'BROKER_BACKUP_TASK_REVIEWED_PLAN_REQUIRED'),
    (('-ExpectedInstalledHead', 'a' * 40), 'BROKER_BACKUP_TASK_INSTALLATION_PINS_REQUIRED'),
    (('-ExpectedConfigSha256', 'b' * 64), 'BROKER_BACKUP_TASK_INSTALLATION_PINS_REQUIRED'),
    (('-ExpectedPlanSha256', 'c' * 64), 'BROKER_BACKUP_TASK_APPLY_REQUIRED'),
])
def test_missing_or_misplaced_pins_fail_before_using_scheduler(arguments, error):
    result = _run(*arguments)
    assert result.returncode != 0
    assert error.encode() in result.stderr


def test_apply_from_another_path_is_refused_before_installation_probe(tmp_path):
    copied = tmp_path / SCRIPT.name
    shutil.copyfile(SCRIPT, copied)
    result = _run('-Apply', '-ExpectedInstalledHead', 'a' * 40,
                  '-ExpectedConfigSha256', 'b' * 64, '-ExpectedPlanSha256', 'c' * 64, script=copied)
    assert result.returncode != 0
    assert b'BROKER_BACKUP_TASK_INSTALLED_SCRIPT_REQUIRED' in result.stderr


@pytest.mark.parametrize(('network_executed', 'accepted'), [(False, True), (True, False), ('false', False)])
def test_preflight_requires_plan_only_without_network_and_redacts_output(tmp_path, network_executed, accepted):
    worker = tmp_path / 'offline_worker.py'
    result = json.dumps({'status': 'PLAN_ONLY', 'network_executed': network_executed})
    worker.write_text(f"import sys\nprint('private output', file=sys.stderr)\nprint({result!r})\n", encoding='utf-8')
    script = r"""
$ErrorActionPreference = 'Stop'
$ast = [Management.Automation.Language.Parser]::ParseFile($env:CHRONOS_TEST_BACKUP_TASK_SCRIPT, [ref]$null, [ref]$null)
$fn = $ast.Find({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and
    $node.Name -ceq 'Test-BrokerBackupWorkerConfig'}, $false)
. ([scriptblock]::Create($fn.Extent.Text))
$pythonPath = $env:CHRONOS_TEST_BACKUP_PYTHON
$repoRoot = Split-Path -Parent $env:CHRONOS_TEST_BACKUP_WORKER
Test-BrokerBackupWorkerConfig ('-B -E -s -X utf8 "' + $env:CHRONOS_TEST_BACKUP_WORKER + '"')
"""
    checked = subprocess.run([*_powershell(), '-Command', script], capture_output=True, timeout=15,
                             env={**os.environ, 'CHRONOS_TEST_BACKUP_TASK_SCRIPT': str(SCRIPT),
                                  'CHRONOS_TEST_BACKUP_PYTHON': sys.executable,
                                  'CHRONOS_TEST_BACKUP_WORKER': str(worker)})
    assert (checked.returncode == 0) is accepted
    assert b'private output' not in checked.stdout + checked.stderr
    if not accepted:
        assert b'BROKER_BACKUP_TASK_PREFLIGHT_FAILED' in checked.stderr


def test_detached_definition_rejects_task_readback_drift():
    # Only build an in-memory Windows COM definition. No registration call is evaluated.
    script = r"""
$ErrorActionPreference = 'Stop'
$ast = [Management.Automation.Language.Parser]::ParseFile($env:CHRONOS_TEST_BACKUP_TASK_SCRIPT, [ref]$null, [ref]$null)
foreach ($name in @('New-BrokerBackupDefinition','Test-BrokerBackupRegistration')) {
    $fn = $ast.Find({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq $name}, $false)
    . ([scriptblock]::Create($fn.Extent.Text))
}
$scheduler = New-Object -ComObject 'Schedule.Service'
$scheduler.Connect()
$plan = @{
    userSid = 'S-1-5-19'
    taskName = 'ChronosFleet_BrokerRecovery_Backup_Daily'
    startBoundary = '2026-11-10T11:10:00+09:00'
    executionTimeLimit = 'PT20M'
    execute = 'C:\Windows\System32\cmd.exe'
    arguments = '/c exit 0'
    workingDirectory = 'C:\Windows\System32'
}
$definition = New-BrokerBackupDefinition $scheduler $plan
$task = [pscustomobject]@{Definition=$definition; Enabled=$true; Path=('\' + $plan.taskName)}
if (-not (Test-BrokerBackupRegistration $task $plan)) { throw 'Valid detached task was refused' }
$definition.Actions.Item(1).Arguments = '/c exit 1'
if (Test-BrokerBackupRegistration $task $plan) { throw 'Wrong action accepted' }
$definition.Actions.Item(1).Arguments = $plan.arguments
$definition.Settings.WakeToRun = $true
if (Test-BrokerBackupRegistration $task $plan) { throw 'Wrong wake condition accepted' }
$definition.Settings.WakeToRun = $false
$definition.Triggers.Item(1).StartBoundary = '2026-11-10T10:20:00+09:00'
if (Test-BrokerBackupRegistration $task $plan) { throw 'Wrong daily schedule accepted' }
$definition.Triggers.Item(1).StartBoundary = $plan.startBoundary
$null = $definition.Triggers.Create(8)
if (Test-BrokerBackupRegistration $task $plan) { throw 'Extra boot trigger accepted' }
"""
    result = subprocess.run([*_powershell(), '-Command', script], capture_output=True, timeout=15,
                            env={**os.environ, 'CHRONOS_TEST_BACKUP_TASK_SCRIPT': str(SCRIPT)})
    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')
