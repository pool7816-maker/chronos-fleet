import json
import os
from pathlib import Path
import subprocess

import pytest


pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows Task Scheduler plan')
SCRIPT = Path(__file__).resolve().parents[1] / 'setup_broker_collection_task.ps1'


def _powershell():
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    return [str(shell), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass']


def _run(*arguments):
    return subprocess.run([*_powershell(), '-File', str(SCRIPT), *arguments], capture_output=True, timeout=15)


def test_default_task_plan_is_read_only_and_fixed_to_local_service():
    result = _run()
    assert result.returncode == 0
    value = json.loads(result.stdout.decode('utf-8-sig'))
    assert value['status'] == 'PLAN_ONLY' and value['register'] is value['start'] is False
    plan = value['plan']
    assert plan['userSid'] == 'S-1-5-19' and plan['logonType'] == 'ServiceAccount'
    assert plan['runLevel'] == 'Limited' and plan['registrationMode'] == 'CreateOnly'
    assert plan['startBoundary'].endswith('T10:20:00+09:00')
    assert plan['startWhenAvailable'] and not plan['wakeToRun']
    assert '--service --run --max-window-days 7' in plan['arguments']
    assert 'bootDelay' not in plan


def test_task_apply_rejects_missing_review_pins_before_scheduler_access():
    result = _run('-Apply')
    assert result.returncode != 0
    assert b'BROKER_TASK_REVIEWED_PLAN_REQUIRED' in result.stderr


def test_boot_plan_and_apply_require_installation_and_previous_definition_pins():
    result = _run('-AddBootTrigger')
    assert result.returncode != 0
    assert b'BROKER_TASK_BOOT_INSTALLATION_PINS_REQUIRED' in result.stderr
    result = _run('-AddBootTrigger', '-Apply', '-ExpectedInstalledHead', 'a' * 40,
                  '-ExpectedSeedSha256', 'b' * 64, '-ExpectedPlanSha256', 'c' * 64)
    assert result.returncode != 0
    assert b'BROKER_TASK_EXISTING_DEFINITION_PIN_REQUIRED' in result.stderr


def test_boot_delta_and_readback_use_same_daily_task_without_changing_other_settings():
    # Windows COM builds a detached definition. This test never registers a task.
    script = r"""
$ErrorActionPreference = 'Stop'
$ast = [Management.Automation.Language.Parser]::ParseFile($env:CHRONOS_TEST_TASK_SCRIPT, [ref]$null, [ref]$null)
foreach ($name in @('Test-BrokerRegistration','Get-BrokerDefinitionWithoutBoot')) {
    $fn = $ast.Find({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq $name}, $false)
    . ([scriptblock]::Create($fn.Extent.Text))
}
$scheduler = New-Object -ComObject 'Schedule.Service'
$scheduler.Connect()
$definition = $scheduler.NewTask(0)
$plan = @{
    userSid = 'S-1-5-19'
    taskName = 'ChronosFleet_BrokerEvidence_Daily'
    startBoundary = '2026-11-09T10:20:00+09:00'
    executionTimeLimit = 'PT10M'
    execute = 'C:\Windows\System32\cmd.exe'
    arguments = '/c exit 0'
    workingDirectory = 'C:\Windows\System32'
}
$task = [pscustomobject]@{Definition=$definition; Enabled=$true; Path=('\' + $plan.taskName)}
$definition.Principal.UserId = $plan.userSid
$definition.Principal.LogonType = 5
$definition.Principal.RunLevel = 0
$definition.Settings.MultipleInstances = 2
$definition.Settings.StartWhenAvailable = $true
$definition.Settings.ExecutionTimeLimit = $plan.executionTimeLimit
$definition.Settings.DisallowStartIfOnBatteries = $false
$definition.Settings.StopIfGoingOnBatteries = $false
$action = $definition.Actions.Create(0)
$action.Path = $plan.execute
$action.Arguments = $plan.arguments
$action.WorkingDirectory = $plan.workingDirectory
$daily = $definition.Triggers.Create(2)
$daily.StartBoundary = $plan.startBoundary
$daily.DaysInterval = 1
if (-not (Test-BrokerRegistration $task $plan)) { throw 'Valid daily task was refused' }
$baseline = Get-BrokerDefinitionWithoutBoot $definition
$plan.bootDelay = 'PT3M'
if (Test-BrokerRegistration $task $plan) { throw 'Missing boot trigger was accepted' }
$boot = $definition.Triggers.Create(8)
$boot.Delay = $plan.bootDelay
$boot.Enabled = $true
if (-not (Test-BrokerRegistration $task $plan)) { throw 'Valid boot trigger was refused' }
if ((Get-BrokerDefinitionWithoutBoot $definition) -cne $baseline) { throw 'Other task definition fields changed' }
$boot.Delay = 'PT1M'
if (Test-BrokerRegistration $task $plan) { throw 'Wrong boot delay was accepted' }
$boot.Delay = $plan.bootDelay
$action.Arguments = '/c exit 1'
if (Test-BrokerRegistration $task $plan) { throw 'Wrong action was accepted' }
if ((Get-BrokerDefinitionWithoutBoot $definition) -ceq $baseline) { throw 'Wrong action passed the delta guard' }
"""
    result = subprocess.run([*_powershell(), '-Command', script], capture_output=True, timeout=15,
                            env={**os.environ, 'CHRONOS_TEST_TASK_SCRIPT': str(SCRIPT)})
    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')
