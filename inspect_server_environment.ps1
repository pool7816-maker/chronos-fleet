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
$broker=@{present=$false}
$brokerTask=Get-ScheduledTask -TaskName 'ChronosFleet_BrokerEvidence_Daily' -TaskPath '\' -ErrorAction SilentlyContinue
if ($brokerTask) {
    try {
        $info=Get-ScheduledTaskInfo -InputObject $brokerTask
        $seed=Join-Path (Split-Path $repoRoot -Parent) 'chronos-data\broker-collection-state\seed.json'
        $seedHash=(Get-FileHash -LiteralPath $seed -Algorithm SHA256).Hash.ToLowerInvariant()
        $arguments='-B -E -s -X utf8 "'+(Join-Path $repoRoot 'run_broker_collection.py')+'" --seed "'+$seed+'" --expected-seed-sha256 '+$seedHash+' --service --run --max-window-days 7'
        $includeCurrentDay=($brokerTask.Actions.Count -eq 1 -and $brokerTask.Actions[0].Arguments -ceq ($arguments+' --include-current-day'))
        $retryBound=($includeCurrentDay -and $brokerTask.Settings.RestartCount -eq 3 -and $brokerTask.Settings.RestartInterval -eq 'PT3M') -or
            (-not $includeCurrentDay -and $brokerTask.Settings.RestartCount -eq 0)
        $daily=@($brokerTask.Triggers | Where-Object {$_.CimClass.CimClassName -eq 'MSFT_TaskDailyTrigger'})
        $boot=@($brokerTask.Triggers | Where-Object {$_.CimClass.CimClassName -eq 'MSFT_TaskBootTrigger'})
        $actions=@($brokerTask.Actions)
        $bound=($actions.Count -eq 1 -and $actions[0].Execute -ieq (Join-Path $repoRoot 'venv\Scripts\python.exe') -and
            $actions[0].WorkingDirectory -ieq $repoRoot -and ($actions[0].Arguments -ceq $arguments -or $includeCurrentDay) -and $retryBound -and
            $brokerTask.Principal.UserId -in @('LOCAL SERVICE','S-1-5-19') -and
            $brokerTask.Principal.LogonType -eq 'ServiceAccount' -and $brokerTask.Principal.RunLevel -eq 'Limited' -and
            $brokerTask.Settings.MultipleInstances -eq 'IgnoreNew' -and $brokerTask.Settings.StartWhenAvailable -and
            -not $brokerTask.Settings.WakeToRun -and @($brokerTask.Triggers).Count -eq 2 -and
            $daily.Count -eq 1 -and $daily[0].Enabled -and $daily[0].DaysInterval -eq 1 -and
            $daily[0].StartBoundary -cmatch '^\d{4}-\d{2}-\d{2}T10:20:00\+09:00$' -and
            $boot.Count -eq 1 -and $boot[0].Enabled -and $boot[0].Delay -ceq 'PT3M')
        $last=$null
        if ($info.LastRunTime.Year -ge 2000) {
            $local=[DateTime]::SpecifyKind($info.LastRunTime, [DateTimeKind]::Unspecified)
            $last=[DateTimeOffset]::new($local, [TimeSpan]::FromHours(9)).ToString('o')
        }
        $broker=@{present=$true;bound=[bool]$bound;state=[string]$brokerTask.State;
            last_result=[long]$info.LastTaskResult;last_run_at=$last;include_current_day=[bool]$includeCurrentDay}
    }
    catch { $broker=@{present=$true;bound=$false} }
}
@{contract='chronos.server_environment.v1';tasks=@($tasks);legacy=@($legacy);broker_task=$broker;
    vpn_service_running=($null -ne $vpn -and $vpn.State -eq 'Running');
    vpn_service_automatic=($null -ne $vpn -and $vpn.StartMode -eq 'Auto');
    kst_timezone=((Get-TimeZone).Id -eq 'Korea Standard Time');vpn_network_verified=$false} | ConvertTo-Json -Depth 5 -Compress
