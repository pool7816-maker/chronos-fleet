param(
    [ValidateSet('CheckProcesses', 'RegisterSchedule', 'CheckSchedule')]
    [string]$Mode = 'CheckSchedule'
)
$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$pythonPath = Join-Path $repoRoot 'venv\Scripts\python.exe'
$collectorPath = Join-Path $repoRoot 'collect_runtime.py'
$taskName = 'ChronosFleet_Collect'

if ($Mode -eq 'CheckProcesses') {
    $allProcesses = @(Get-CimInstance Win32_Process)
    $ancestorIds = @([int]$PID)
    $nextId = [int]$PID
    while ($nextId -gt 0) {
        $processInfo = $allProcesses | Where-Object ProcessId -eq $nextId | Select-Object -First 1
        if (-not $processInfo) { break }
        $nextId = [int]$processInfo.ParentProcessId
        if ($ancestorIds -contains $nextId) { break }
        $ancestorIds += $nextId
    }
    $busy = @($allProcesses | Where-Object {
        ($ancestorIds -notcontains [int]$_.ProcessId) -and
        $_.ExecutablePath -and
        ([IO.Path]::GetFullPath($_.ExecutablePath) -like "$repoRoot\venv\*")
    })
    if ($busy.Count -gt 0) { throw 'Close Chronos app, MCP connection and collection before updating packages.' }
    exit 0
}

$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($Mode -eq 'CheckSchedule') {
    if (-not $existing) { Write-Output 'SCHEDULE_NOT_REGISTERED'; exit 2 }
    $existing | Select-Object TaskName, State, Actions, Triggers | ConvertTo-Json -Depth 6
    exit 0
}

if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Missing installation Python.' }
$settings = Get-Content -LiteralPath (Join-Path $repoRoot 'chronos.local.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($settings.host_role -ne 'PRIMARY' -or $settings.writer_host -ine [Net.Dns]::GetHostName()) {
    throw 'Only the installed main PC can register collection.'
}
if ((Get-TimeZone).Id -ne 'Korea Standard Time') { throw 'Use Korea Standard Time for the 09:00/15:00 schedule.' }
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$arguments = '-X utf8 "' + $collectorPath + '" --source scheduler'
if ($existing) {
    $sameAction = @($existing.Actions).Count -eq 1 -and
        $existing.Actions[0].Execute -ieq $pythonPath -and
        $existing.Actions[0].Arguments -ceq $arguments -and
        $existing.Actions[0].WorkingDirectory -ieq $repoRoot
    if (-not $sameAction -or $existing.Principal.UserId -ine $identity) {
        throw 'A different ChronosFleet_Collect task exists. Review/disable it manually; it was not overwritten.'
    }
    if ($existing.State -eq 'Running') { throw 'Collection is running; retry after it finishes.' }
    $backupDirectory = Join-Path $repoRoot 'logs\installation'
    New-Item -ItemType Directory -Path $backupDirectory -Force | Out-Null
    $backupPath = Join-Path $backupDirectory ('scheduler-' + [guid]::NewGuid().ToString('N') + '.xml')
    Export-ScheduledTask -TaskName $taskName | Set-Content -LiteralPath $backupPath -Encoding Unicode
}
$action = New-ScheduledTaskAction -Execute $pythonPath -Argument $arguments -WorkingDirectory $repoRoot
$triggers = @(
    (New-ScheduledTaskTrigger -Daily -At '09:00'),
    (New-ScheduledTaskTrigger -Daily -At '15:00'),
    (New-ScheduledTaskTrigger -AtLogOn -User $identity)
)
$taskSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
# Interactive token: mounted Drive belongs to this logged-in user, not SYSTEM.
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $triggers `
    -Settings $taskSettings -Principal $principal -Description 'Chronos single-owner main-PC collection' -Force | Out-Null
$actual = Get-ScheduledTask -TaskName $taskName
if ($actual.State -eq 'Disabled' -or @($actual.Triggers).Count -ne 3 -or
    $actual.Actions[0].Execute -ine $pythonPath -or $actual.Actions[0].Arguments -cne $arguments) {
    throw 'Task read-back verification failed; inspect Task Scheduler.'
}
Write-Output 'SCHEDULE_REGISTERED: 09:00 / 15:00 KST / logon. No collection was started by setup.'
