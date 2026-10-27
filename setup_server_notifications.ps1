[CmdletBinding()]
param([switch]$Apply)
$ErrorActionPreference='Stop'
$repoRoot=[IO.Path]::GetFullPath($PSScriptRoot)
$taskName='ChronosFleet_Notifications'
$shellPath=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$arguments='-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "'+(Join-Path $repoRoot 'run_server_notifications.ps1')+'"'
if (-not $Apply) {
    @{task=$taskName;register=$false;start=$false;networkExecuted=$false;userSid='S-1-5-19';repeatMinutes=1;startup=$true;
      executionPolicy='Bypass';executionPolicyScope='Process';arguments=$arguments;phoneDeliveryVerified=$false}|ConvertTo-Json
    exit 0
}
if ((Get-TimeZone).Id -ne 'Korea Standard Time') { throw 'KST Windows timezone required.' }
$hostConfig=Get-Content -LiteralPath (Join-Path $repoRoot 'chronos.local.json') -Raw | ConvertFrom-Json
if ($hostConfig.schema_version -ne 3 -or $hostConfig.write_policy -notin @('FROZEN','API_ONLY') -or
    $hostConfig.host_role -ne 'PRIMARY' -or $hostConfig.database_role -ne 'PRODUCTION' -or
    $hostConfig.writer_host -ine $env:COMPUTERNAME) { throw 'Reviewed PRIMARY installation required.' }
if ([IO.DriveInfo]::new([IO.Path]::GetPathRoot($hostConfig.db_path)).DriveType -ne 'Fixed') { throw 'Local fixed storage required.' }
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) { throw 'Existing notification task is never overwritten.' }
$locator=Get-Content -LiteralPath (Join-Path $repoRoot 'chronos.notifications.local.json') -Raw | ConvertFrom-Json
if (@($locator.PSObject.Properties.Name).Count -ne 1 -or -not $locator.credential_file) { throw 'Private notification locator required.' }
& (Join-Path $repoRoot 'venv\Scripts\python.exe') -B -X utf8 (Join-Path $repoRoot 'server_notifications.py') --config $locator.credential_file
if ($LASTEXITCODE -ne 0) { throw 'Offline notification configuration check failed.' }
$action=New-ScheduledTaskAction -Execute $shellPath -Argument $arguments -WorkingDirectory $repoRoot
$principal=New-ScheduledTaskPrincipal -UserId 'S-1-5-19' -LogonType ServiceAccount -RunLevel Limited
$triggers=@((New-ScheduledTaskTrigger -AtStartup),(New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)))
$settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $triggers -Settings $settings -Principal $principal `
    -Description 'Chronos fixed diagnostic notifications; recipient and external heartbeat need separate validation' | Out-Null
$actual=Get-ScheduledTask -TaskName $taskName
if ($actual.Principal.UserId -notin @('S-1-5-19','LOCAL SERVICE','NT AUTHORITY\LOCAL SERVICE') -or
    $actual.Principal.LogonType -ne 'ServiceAccount' -or $actual.Principal.RunLevel -ne 'Limited' -or
    @($actual.Actions).Count -ne 1 -or $actual.Actions[0].Execute -ine $shellPath -or
    $actual.Actions[0].Arguments -cne $arguments -or $actual.Actions[0].WorkingDirectory -ine $repoRoot) { throw 'Notification task read-back failed.' }
Write-Output 'NOTIFICATION_REGISTERED: not started; external alert delivery and logoff/reboot not certified.'
