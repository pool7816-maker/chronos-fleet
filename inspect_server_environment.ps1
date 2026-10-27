# Read-only inventory. Never start, stop, register or replace a task/service.
$ErrorActionPreference='Stop'
$repoRoot=[IO.Path]::GetFullPath($PSScriptRoot)
$roles=@('SERVER','BACKUP','COLLECTOR','MONITOR')
$tasks=@()
foreach($role in $roles) {
    $name='ChronosFleet_Unattended_'+$role
    $task=Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if (-not $task) { $tasks+=@{role=$role;present=$false}; continue }
    $info=Get-ScheduledTaskInfo -InputObject $task
    $shellPath=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $arguments='-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "'+(Join-Path $repoRoot 'run_unattended.ps1')+'" -Role '+$role
    $bound=(@($task.Actions).Count -eq 1 -and $task.Actions[0].Execute -ieq $shellPath -and
        $task.Actions[0].Arguments -ceq $arguments -and $task.Actions[0].WorkingDirectory -ieq $repoRoot -and
        $task.Principal.UserId -in @('S-1-5-19','LOCAL SERVICE','NT AUTHORITY\LOCAL SERVICE') -and
        $task.Principal.LogonType -eq 'ServiceAccount' -and $task.Principal.RunLevel -eq 'Limited')
    $bound=$bound -and $task.Settings.MultipleInstances -eq 2 -and $task.Settings.StartWhenAvailable -eq $true
    if ($role -in @('SERVER','BACKUP','MONITOR')) {
        $boot=@($task.Triggers | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_TaskBootTrigger' -and $_.Enabled })
        $bound=$bound -and $boot.Count -eq 1
    }
    if ($role -in @('BACKUP','MONITOR')) {
        $interval=if($role -eq 'BACKUP'){'PT2M'}else{'PT1M'}
        $repeat=@($task.Triggers | Where-Object { $_.Enabled -and $_.Repetition.Interval -eq $interval })
        $bound=$bound -and $repeat.Count -eq 1
    }
    if ($role -eq 'SERVER') {
        $bound=$bound -and $task.Settings.RestartCount -eq 3 -and $task.Settings.RestartInterval -eq 'PT1M' -and $task.Settings.ExecutionTimeLimit -eq 'PT0S'
    }
    $tasks+=@{role=$role;present=$true;state=[string]$task.State;last_result=[long]$info.LastTaskResult;bound=$bound}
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
