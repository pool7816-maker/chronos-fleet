# Pure helpers except the explicit local-schema/client-only trigger factory.
# Dot-sourcing this file never queries, registers, starts or changes a task.
function Get-ChronosResumeSubscription {
    return '<QueryList><Query Id="0" Path="System"><Select Path="System">*[System[Provider[@Name=''Microsoft-Windows-Power-Troubleshooter''] and EventID=1]]</Select></Query></QueryList>'
}

function New-ChronosResumeTrigger {
    # Resolve inheritance from the real local schema. A class-name-only client
    # instance lacks MSFT_TaskTrigger's PSTypeName and Set-ScheduledTask rejects
    # it before updating anything. Do not forge a base-type tag on an object.
    $triggerClass=Get-CimClass -Namespace 'Root/Microsoft/Windows/TaskScheduler' -ClassName 'MSFT_TaskEventTrigger'
    New-CimInstance -CimClass $triggerClass -ClientOnly `
        -Property @{Enabled=$true;Subscription=(Get-ChronosResumeSubscription);Delay='PT10S'}
}

function Get-ChronosTaskBinding($Task, [string]$Role, [string]$RepoRoot) {
    $shellPath=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $arguments='-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "'+(Join-Path $RepoRoot 'run_unattended.ps1')+'" -Role '+$Role
    $bound=(@($Task.Actions).Count -eq 1 -and $Task.Actions[0].Execute -ieq $shellPath -and
        $Task.Actions[0].Arguments -ceq $arguments -and $Task.Actions[0].WorkingDirectory -ieq $RepoRoot -and
        $Task.Principal.UserId -in @('S-1-5-19','LOCAL SERVICE','NT AUTHORITY\LOCAL SERVICE') -and
        $Task.Principal.LogonType -eq 'ServiceAccount' -and $Task.Principal.RunLevel -eq 'Limited' -and
        $Task.Settings.MultipleInstances -eq 2 -and $Task.Settings.StartWhenAvailable -eq $true -and
        $Task.Settings.WakeToRun -eq $false)
    $events=@($Task.Triggers | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_TaskEventTrigger' })
    $resumeStatus='NOT_APPLICABLE'
    if ($Role -in @('SERVER','BACKUP','MONITOR')) {
        $boot=@($Task.Triggers | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_TaskBootTrigger' -and $_.Enabled })
        $bound=$bound -and $boot.Count -eq 1
    }
    if ($Role -in @('BACKUP','MONITOR')) {
        $interval=if($Role -eq 'BACKUP'){'PT2M'}else{'PT1M'}
        $repeat=@($Task.Triggers | Where-Object { $_.Enabled -and $_.Repetition.Interval -eq $interval })
        $bound=$bound -and $repeat.Count -eq 1 -and @($Task.Triggers).Count -eq (2+$events.Count)
        if ($events.Count -eq 0) {
            # Recognize the deployed legacy definition during staged rollout.
            # PENDING is explicit; it does not claim resume dispatch is ready.
            $resumeStatus='PENDING'
        } elseif ($events.Count -eq 1 -and $events[0].Enabled -and
            $events[0].Subscription -ceq (Get-ChronosResumeSubscription) -and $events[0].Delay -eq 'PT10S' -and
            -not $events[0].StartBoundary -and -not $events[0].EndBoundary -and -not $events[0].Repetition.Interval) {
            $resumeStatus='READY'
        } else { $resumeStatus='INVALID'; $bound=$false }
    } elseif ($events.Count -ne 0) { $resumeStatus='INVALID'; $bound=$false }
    if ($Role -eq 'SERVER') {
        $bound=$bound -and $Task.Settings.RestartCount -eq 3 -and $Task.Settings.RestartInterval -eq 'PT1M' -and $Task.Settings.ExecutionTimeLimit -eq 'PT0S'
    }
    return @{bound=[bool]$bound;resume_status=$resumeStatus}
}

function Get-ChronosTaskXmlHash([string]$Xml) {
    $hash=[Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($Xml)))).Replace('-','').ToLowerInvariant() }
    finally { $hash.Dispose() }
}
