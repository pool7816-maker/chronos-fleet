# Explicit LOCAL pilot only: no VPN install, DB changes, collector changes or unattended certification.
[CmdletBinding()]
param([switch]$Apply)
$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$pythonPath = Join-Path $repoRoot 'venv\Scripts\python.exe'
$runner = Join-Path $repoRoot 'run_server_pilot.ps1'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$taskName = 'ChronosFleet_ServerPilot'
$powershellPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -File "' + $runner + '"'
if (-not $Apply) {
    @{task=$taskName;user=$identity;logon='Interactive';trigger='Logon';writes=$false;
      register=$false;start=$false;unattendedCertified=$false;workingDirectory=$repoRoot} | ConvertTo-Json
    exit 0
}
if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) { throw 'Server Python is missing.' }
& $pythonPath -B -X utf8 (Join-Path $repoRoot 'server_runtime.py')
if ($LASTEXITCODE -ne 0) { throw 'Server preflight failed. No task was registered.' }
$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($existing) {
    # Never replace someone else's task or change a running pilot silently.
    if (@($existing.Actions).Count -ne 1 -or $existing.Actions[0].Execute -ine $powershellPath -or
        $existing.Actions[0].Arguments -cne $arguments -or
        $existing.Actions[0].WorkingDirectory -ine $repoRoot -or
        $existing.Principal.UserId -ine $identity -or $existing.Principal.LogonType -ne 'Interactive' -or
        $existing.Principal.RunLevel -ne 'Limited') { throw 'Conflicting pilot task; review it manually.' }
    if ($existing.State -eq 'Running') { throw 'Pilot is running. Registration was not changed.' }
    $logDirectory = Join-Path $repoRoot 'logs\server_pilot'
    New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
    Export-ScheduledTask -TaskName $taskName | Set-Content -LiteralPath (Join-Path $logDirectory `
        ('task-before-' + [guid]::NewGuid().ToString('N') + '.xml')) -Encoding Unicode
}
$action = New-ScheduledTaskAction -Execute $powershellPath -Argument $arguments -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Description 'Chronos read-only personal server pilot; logged-in Windows session required' -Force | Out-Null
$actual = Get-ScheduledTask -TaskName $taskName
if ($actual.State -eq 'Disabled' -or $actual.Principal.LogonType -ne 'Interactive' -or
    $actual.Principal.RunLevel -ne 'Limited' -or @($actual.Triggers).Count -ne 1 -or
    $actual.Actions[0].Execute -ine $powershellPath -or $actual.Actions[0].Arguments -cne $arguments -or
    $actual.Actions[0].WorkingDirectory -ine $repoRoot) { throw 'Pilot task read-back failed.' }
Write-Output 'PILOT_REGISTERED: read-only/logon only. Not started; collector and DB unchanged.'
