[CmdletBinding()]
param([ValidateSet('SERVER','COLLECTOR','BACKUP','MONITOR')][string]$Role='SERVER',[switch]$Apply,
    [switch]$AddResumeTrigger,[string]$ExpectedTaskSha256)
$ErrorActionPreference='Stop'
$repoRoot=[IO.Path]::GetFullPath($PSScriptRoot)
$taskName='ChronosFleet_Unattended_'+$Role
. (Join-Path $repoRoot 'unattended_task_contract.ps1')
if ($AddResumeTrigger -and $Role -notin @('BACKUP','MONITOR')) { throw 'Resume update is limited to BACKUP/MONITOR.' }
$shellPath=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
# Process-only bootstrap for protected local code. LocalService may default to
# Restricted; never change a user/machine policy or rely on the desktop shell.
$arguments='-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "'+(Join-Path $repoRoot 'run_unattended.ps1')+'" -Role '+$Role
if (-not $Apply) {
    if ($AddResumeTrigger) {
        $task=Get-ScheduledTask -TaskName $taskName -TaskPath '\'
        $binding=Get-ChronosTaskBinding $task $Role $repoRoot
        if (-not $binding.bound) { throw 'Existing task binding differs; preserve and review it.' }
        @{task=$taskName;register=$false;start=$false;update=$false;resumeStatus=$binding.resume_status;
            expectedTaskSha256=(Get-ChronosTaskXmlHash (Export-ScheduledTask -TaskName $taskName -TaskPath '\'));
            resumeDelaySeconds=10;wakeToRun=$false} | ConvertTo-Json
        exit 0
    }
    @{task=$taskName;role=$Role;userSid='S-1-5-19';logon='ServiceAccount';runLevel='Limited';register=$false;
        start=$false;collectorSchedule='09:00 / 15:00 KST';backupMinutes=2;monitorMinutes=1;startupWaitSeconds=300;
        executionPolicy='Bypass';executionPolicyScope='Process';arguments=$arguments;unattendedCertified=$false;
        resumeTrigger=($Role -in @('BACKUP','MONITOR'));resumeDelaySeconds=10;wakeToRun=$false} | ConvertTo-Json
    exit 0
}
if ((Get-TimeZone).Id -ne 'Korea Standard Time') { throw 'KST Windows timezone required.' }
$hostConfig=Get-Content -LiteralPath (Join-Path $repoRoot 'chronos.local.json') -Raw | ConvertFrom-Json
if ($hostConfig.schema_version -ne 3 -or $hostConfig.write_policy -notin @('FROZEN','API_ONLY') -or
    $hostConfig.host_role -ne 'PRIMARY' -or $hostConfig.database_role -ne 'PRODUCTION' -or
    $hostConfig.writer_host -ine $env:COMPUTERNAME) { throw 'Reviewed PRIMARY/API_ONLY installation required.' }
if ($Role -eq 'COLLECTOR' -and $hostConfig.write_policy -ne 'API_ONLY') { throw 'Collection remains disabled while FROZEN.' }
$driveRoot=[IO.Path]::GetPathRoot($hostConfig.db_path)
if ([IO.DriveInfo]::new($driveRoot).DriveType -ne 'Fixed') { throw 'Local fixed storage required; no mapped Drive DB.' }
$oldTasks=@('ChronosFleet_Collect','ChronosFleet_ServerPilot')
foreach($oldName in $oldTasks) {
    $oldTask=Get-ScheduledTask -TaskName $oldName -ErrorAction SilentlyContinue
    if ($oldTask -and $oldTask.State -ne 'Disabled') { throw 'Disable reviewed legacy tasks before registering unattended replacements.' }
}
$existing=Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
if ($AddResumeTrigger) {
    if (-not $existing) { throw 'Existing task required for a resume-only update.' }
    $binding=Get-ChronosTaskBinding $existing $Role $repoRoot
    $beforeXml=Export-ScheduledTask -TaskName $taskName -TaskPath '\'
    if (-not $binding.bound -or $ExpectedTaskSha256 -cnotmatch '^[0-9a-f]{64}$' -or
        (Get-ChronosTaskXmlHash $beforeXml) -cne $ExpectedTaskSha256) { throw 'Reviewed task definition changed; no update.' }
    if ($binding.resume_status -eq 'READY') { Write-Output 'RESUME_ALREADY_READY: not changed or started.'; exit 0 }
    # Change only triggers; keep identity, action, repetition, settings and history.
    Set-ScheduledTask -TaskName $taskName -TaskPath '\' -Trigger (@($existing.Triggers)+(New-ChronosResumeTrigger)) | Out-Null
    $readback=Get-ChronosTaskBinding (Get-ScheduledTask -TaskName $taskName -TaskPath '\') $Role $repoRoot
    if (-not $readback.bound -or $readback.resume_status -ne 'READY') { throw 'Resume update read-back failed; inspect without retrying.' }
    Write-Output 'RESUME_UPDATED: not started; controlled resume certification remains pending.'
    exit 0
}
if ($existing) { throw 'Unattended task already exists; inspect before explicit replacement.' }
$python=Join-Path $repoRoot 'venv\Scripts\python.exe'
$server=Get-Content -LiteralPath (Join-Path $repoRoot 'chronos.server.local.json') -Raw | ConvertFrom-Json
$preflightArguments=@('-B','-X','utf8',(Join-Path $repoRoot 'server_runtime.py'))
if ($server.writes_enabled -eq $true) { $preflightArguments+='--enable-writes' }
if ($Role -eq 'MONITOR') {
    & $python -B -X utf8 (Join-Path $repoRoot 'server_monitor.py') --check
} else { & $python @preflightArguments }
if ($LASTEXITCODE -ne 0) { throw 'Server runtime preflight failed.' }
if ($Role -eq 'BACKUP') {
    $backupConfig=Join-Path ([IO.Path]::GetDirectoryName($hostConfig.db_path)) 'backup-cycle.json'
    & $python -B -X utf8 (Join-Path $repoRoot 'backup_cycle.py') --config $backupConfig
    if ($LASTEXITCODE -ne 0) { throw 'Private backup preflight failed; do not schedule failing retries.' }
}
$action=New-ScheduledTaskAction -Execute $shellPath -Argument $arguments -WorkingDirectory $repoRoot
$principal=New-ScheduledTaskPrincipal -UserId 'S-1-5-19' -LogonType ServiceAccount -RunLevel Limited
switch ($Role) {
    'SERVER' { $triggers=@((New-ScheduledTaskTrigger -AtStartup),(New-ScheduledTaskTrigger -Daily -At '00:01')) }
    'COLLECTOR' { $triggers=@((New-ScheduledTaskTrigger -Daily -At '09:00'),(New-ScheduledTaskTrigger -Daily -At '15:00')) }
    'BACKUP' {
        $triggers=@((New-ScheduledTaskTrigger -AtStartup),(New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 2)))
    }
    'MONITOR' {
        $triggers=@((New-ScheduledTaskTrigger -AtStartup),(New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)))
    }
}
if ($Role -in @('BACKUP','MONITOR')) { $triggers+=New-ChronosResumeTrigger }
$settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit $(if($Role -eq 'SERVER'){[TimeSpan]::Zero}else{New-TimeSpan -Minutes 10})
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $triggers -Settings $settings -Principal $principal `
    -Description ('Chronos '+$Role+' on local SSD; protected LocalService credentials/paths required') | Out-Null
$actual=Get-ScheduledTask -TaskName $taskName
if ($actual.Principal.UserId -notin @('S-1-5-19','LOCAL SERVICE','NT AUTHORITY\LOCAL SERVICE') -or
    $actual.Principal.LogonType -ne 'ServiceAccount' -or $actual.Principal.RunLevel -ne 'Limited' -or
    $actual.Actions[0].Arguments -cne $arguments -or $actual.Actions[0].WorkingDirectory -ine $repoRoot) {
    throw 'Unattended registration read-back failed.'
}
Write-Output 'UNATTENDED_REGISTERED: not started. Verify ACL/profile/network and logoff/reboot separately.'
