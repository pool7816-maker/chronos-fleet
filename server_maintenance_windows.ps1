# Fixed, bounded Task Scheduler/CIM adapter. No registration or settings changes.
param([Parameter(Mandatory=$true)][string]$RequestBase64)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$req=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($RequestBase64)) | ConvertFrom-Json
$taskName='ChronosFleet_Unattended_SERVER'
if ($req.action -eq 'stop') { Stop-ScheduledTask -TaskName $taskName -TaskPath '\'; @{ok=$true}|ConvertTo-Json -Compress; exit 0 }
if ($req.action -eq 'start') { Start-ScheduledTask -TaskName $taskName -TaskPath '\'; @{ok=$true}|ConvertTo-Json -Compress; exit 0 }
if ($req.action -notin @('inspect','process')) { throw 'Unsupported maintenance action.' }
$script=Join-Path $req.root 'server_runtime.py'
$processes=@(Get-CimInstance Win32_Process | Where-Object {
    ($_.CommandLine -and $_.CommandLine.IndexOf($script,[StringComparison]::OrdinalIgnoreCase) -ge 0) -or
    ($req.action -eq 'process' -and $_.ProcessId -eq $req.pid)
} | Select-Object ProcessId,ParentProcessId,ExecutablePath,CommandLine)
if ($req.action -eq 'process') { @{processes=$processes}|ConvertTo-Json -Depth 6 -Compress; exit 0 }
. (Join-Path $req.root 'unattended_task_contract.ps1')
$task=Get-ScheduledTask -TaskName $taskName -TaskPath '\'
$xml=Export-ScheduledTask -TaskName $taskName -TaskPath '\'
$listeners=@(Get-NetTCPConnection -State Listen -LocalPort $req.port -ErrorAction SilentlyContinue | Select-Object LocalAddress,LocalPort,OwningProcess)
@{task=@{name=$taskName;state=[string]$task.State;sha256=(Get-ChronosTaskXmlHash $xml);
    bound=(Get-ChronosTaskBinding $task 'SERVER' $req.root).bound};task_xml=$xml;
    listeners=$listeners;processes=$processes}|ConvertTo-Json -Depth 8 -Compress
