"""Exercise the real PowerShell scheduler helper with fake ScheduledTasks commands."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows helper")


@pytest.mark.parametrize("case,success", [("new", True), ("wrong-path", False),
                                         ("wrong-zone", False), ("secondary", False)])
def test_schedule_helper_with_mock_tasks(tmp_path, case, success):
    root = tmp_path / "한글 설치"
    root.mkdir()
    shutil.copyfile(ROOT / "setup_windows.ps1", root / "setup_windows.ps1")
    (root / "venv/Scripts").mkdir(parents=True)
    (root / "venv/Scripts/python.exe").touch()
    (root / "chronos.local.json").write_text(json.dumps({
        "host_role": "PRIMARY", "writer_host": "OTHER" if case == "secondary" else socket.gethostname()
    }), encoding="utf-8")
    # Every ScheduledTasks command is mocked; no Windows task is created or altered.
    script = r'''
param([string]$Root, [string]$Case)
$ErrorActionPreference = 'Stop'
$script:registered = $null
function Get-TimeZone { [pscustomobject]@{Id = $(if ($Case -eq 'wrong-zone') {'UTC'} else {'Korea Standard Time'})} }
function Get-ScheduledTask {
    param($TaskName, $ErrorAction)
    if ($Case -eq 'wrong-path') {
        return [pscustomobject]@{Actions=@([pscustomobject]@{Execute='some-other-app';Arguments='';WorkingDirectory=''});Principal=[pscustomobject]@{UserId='other'}}
    }
    return $script:registered
}
function New-ScheduledTaskAction { param($Execute,$Argument,$WorkingDirectory); [pscustomobject]@{Execute=$Execute;Arguments=$Argument;WorkingDirectory=$WorkingDirectory} }
function New-ScheduledTaskTrigger { param([switch]$Daily,$At,[switch]$AtLogOn,$User); [pscustomobject]@{At=$At;Logon=$AtLogOn;User=$User} }
function New-ScheduledTaskSettingsSet { param([switch]$StartWhenAvailable,$MultipleInstances,[switch]$AllowStartIfOnBatteries,[switch]$DontStopIfGoingOnBatteries); [pscustomobject]@{StartWhenAvailable=$StartWhenAvailable} }
function New-ScheduledTaskPrincipal { param($UserId,$LogonType,$RunLevel); [pscustomobject]@{UserId=$UserId;LogonType=$LogonType;RunLevel=$RunLevel} }
function Register-ScheduledTask {
    param($TaskName,$Action,$Trigger,$Settings,$Principal,$Description,[switch]$Force)
    if ($Principal.LogonType -ne 'Interactive' -or $Principal.RunLevel -ne 'Limited') { throw 'Unsafe principal' }
    if (-not $Settings.StartWhenAvailable -or @($Trigger).Count -ne 3) { throw 'Wrong schedule' }
    $script:registered = [pscustomobject]@{State='Ready';Actions=@($Action);Triggers=$Trigger;Principal=$Principal}
}
& (Join-Path $Root 'setup_windows.ps1') -Mode RegisterSchedule
'''
    harness = tmp_path / "harness.ps1"
    harness.write_text(script, encoding="utf-8-sig")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                             str(harness), "-Root", str(root), "-Case", case],
                            capture_output=True, timeout=30)
    assert (result.returncode == 0) == success, (result.stdout, result.stderr)
    if success:
        assert b"SCHEDULE_REGISTERED" in result.stdout
