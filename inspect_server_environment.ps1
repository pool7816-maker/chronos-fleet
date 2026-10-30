# Read-only inventory. Never start, stop, register or replace a task/service.
$ErrorActionPreference='Stop'
$repoRoot=[IO.Path]::GetFullPath($PSScriptRoot)
. (Join-Path $repoRoot 'unattended_task_contract.ps1')
$roles=@('SERVER','BACKUP','COLLECTOR','MONITOR')
$tasks=@()
foreach($role in $roles) {
    $name='ChronosFleet_Unattended_'+$role
    $task=Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
    if (-not $task) { $tasks+=@{role=$role;present=$false}; continue }
    $info=Get-ScheduledTaskInfo -InputObject $task
    $binding=Get-ChronosTaskBinding $task $role $repoRoot
    $tasks+=@{role=$role;present=$true;state=[string]$task.State;last_result=[long]$info.LastTaskResult;
        bound=$binding.bound;resume_status=$binding.resume_status}
}
$legacy=@()
foreach($name in @('ChronosFleet_Collect','ChronosFleet_ServerPilot')) {
    $task=Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if ($task) { $legacy+=@{name=$name;state=[string]$task.State;logon=[string]$task.Principal.LogonType} }
}
$vpn=Get-CimInstance Win32_Service -Filter "Name='Tailscale'" -ErrorAction SilentlyContinue
@{contract='chronos.server_environment.v1';tasks=@($tasks);legacy=@($legacy);
    vpn_service_running=($null -ne $vpn -and $vpn.State -eq 'Running');
    vpn_service_automatic=($null -ne $vpn -and $vpn.StartMode -eq 'Auto');
    kst_timezone=((Get-TimeZone).Id -eq 'Korea Standard Time');vpn_network_verified=$false} | ConvertTo-Json -Depth 5 -Compress
