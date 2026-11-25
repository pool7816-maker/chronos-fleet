[CmdletBinding()]
param(
    [string]$ExpectedInstalledHead,
    [string]$ExpectedConfigSha256,
    [string]$ExpectedPlanSha256,
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath($PSScriptRoot)
if ($repoRoot -ine 'D:\chronos-system\chronos-fleet') { $repoRoot = 'D:\chronos-fleet' }
$taskName = 'ChronosFleet_BrokerRecovery_Backup_Daily'
$userSid = 'S-1-5-19'
$configPath = Join-Path (Split-Path $repoRoot -Parent) 'chronos-data\broker-backup\config.json'
$workerName = 'broker_backup_worker.py'
$installerName = 'setup_broker_backup_task.ps1'
$workerPath = Join-Path $repoRoot $workerName
$pythonPath = Join-Path $repoRoot 'venv\Scripts\python.exe'

function Get-BrokerBackupHash([byte[]]$Bytes, [switch]$GitBlob) {
    $hash = if ($GitBlob) { [Security.Cryptography.SHA1]::Create() } else {
        [Security.Cryptography.SHA256]::Create()
    }
    try { return [BitConverter]::ToString($hash.ComputeHash($Bytes)).Replace('-', '').ToLowerInvariant() }
    finally { $hash.Dispose() }
}

function Get-BrokerBackupFixedFile([string]$Path, [long]$Maximum) {
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    if ($item -isnot [IO.FileInfo] -or $item.Length -lt 1 -or $item.Length -gt $Maximum) {
        throw 'BROKER_BACKUP_TASK_FILE_INVALID'
    }
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'BROKER_BACKUP_TASK_REPARSE_POINT' }
    for ($part = $item.Directory; $null -ne $part; $part = $part.Parent) {
        if ($part.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'BROKER_BACKUP_TASK_REPARSE_POINT'
        }
    }
    return $item
}

function Get-BrokerBackupGitRef([string]$Ref) {
    $value = @(& $gitPath --no-optional-locks --no-replace-objects -C $repoRoot rev-parse --verify $Ref 2>$null)
    if ($LASTEXITCODE -ne 0 -or $value.Count -ne 1 -or $value[0] -cnotmatch '^[0-9a-f]{40}$') {
        throw 'BROKER_BACKUP_TASK_GIT_REFERENCE'
    }
    return $value[0]
}

function Get-BrokerBackupTrackedFileSha([string]$Name) {
    $file = Get-BrokerBackupFixedFile (Join-Path $repoRoot $Name) 1048576
    $bytes = [IO.File]::ReadAllBytes($file.FullName)
    $utf8 = [Text.UTF8Encoding]::new($false, $true)
    # Compare Git blob content independent of Git for Windows newline checkout.
    $text = $utf8.GetString($bytes).Replace([string][char]13 + [char]10, [string][char]10)
    $normalized = $utf8.GetBytes($text)
    $header = [Text.Encoding]::ASCII.GetBytes('blob ' + $normalized.Length + [char]0)
    $blob = Get-BrokerBackupHash ([byte[]]($header + $normalized)) -GitBlob
    if ($blob -cne (Get-BrokerBackupGitRef ($ExpectedInstalledHead + ':' + $Name))) {
        throw 'BROKER_BACKUP_TASK_TRACKED_SOURCE_CHANGED'
    }
    return Get-BrokerBackupHash $bytes
}

function Test-BrokerBackupRegistration($Task, $Plan) {
    $definition = $Task.Definition
    if ($definition.Actions.Count -ne 1 -or $definition.Triggers.Count -ne 1) { return $false }
    $principal = $definition.Principal
    $action = $definition.Actions.Item(1)
    $trigger = $definition.Triggers.Item(1)
    $settings = $definition.Settings
    $actualStart = [DateTimeOffset]::Parse($trigger.StartBoundary, [Globalization.CultureInfo]::InvariantCulture)
    $expectedStart = [DateTimeOffset]::Parse($Plan.startBoundary, [Globalization.CultureInfo]::InvariantCulture)
    return (
        $Task.Enabled -and $Task.Path -ieq ('\' + $Plan.taskName) -and
        $principal.UserId -in @($Plan.userSid, 'LOCAL SERVICE', 'NT AUTHORITY\LOCAL SERVICE') -and
        $principal.LogonType -eq 5 -and $principal.RunLevel -eq 0 -and
        $action.Type -eq 0 -and $action.Path -ieq $Plan.execute -and
        $action.Arguments -ceq $Plan.arguments -and $action.WorkingDirectory -ieq $Plan.workingDirectory -and
        $trigger.Type -eq 2 -and $trigger.Enabled -and $trigger.DaysInterval -eq 1 -and
        $actualStart.UtcDateTime -eq $expectedStart.UtcDateTime -and -not $trigger.EndBoundary -and
        $trigger.RandomDelay -in @($null, '', 'PT0S') -and -not $trigger.Repetition.Interval -and
        $settings.MultipleInstances -eq 2 -and $settings.StartWhenAvailable -and
        -not $settings.WakeToRun -and $settings.ExecutionTimeLimit -eq $Plan.executionTimeLimit -and
        $settings.RestartCount -eq 0 -and -not $settings.DisallowStartIfOnBatteries -and
        -not $settings.StopIfGoingOnBatteries
    )
}

function New-BrokerBackupDefinition($Scheduler, $Plan) {
    $definition = $Scheduler.NewTask(0)
    $definition.RegistrationInfo.Description = 'Chronos broker recovery ciphertext delivery using a dedicated backup configuration.'
    $definition.Principal.UserId = $Plan.userSid
    $definition.Principal.LogonType = 5
    $definition.Principal.RunLevel = 0
    $definition.Settings.Enabled = $true
    $definition.Settings.MultipleInstances = 2
    $definition.Settings.StartWhenAvailable = $true
    $definition.Settings.WakeToRun = $false
    $definition.Settings.ExecutionTimeLimit = $Plan.executionTimeLimit
    $definition.Settings.RestartCount = 0
    $definition.Settings.DisallowStartIfOnBatteries = $false
    $definition.Settings.StopIfGoingOnBatteries = $false
    $trigger = $definition.Triggers.Create(2)
    $trigger.StartBoundary = $Plan.startBoundary
    $trigger.DaysInterval = 1
    $trigger.Enabled = $true
    $action = $definition.Actions.Create(0)
    $action.Path = $Plan.execute
    $action.Arguments = $Plan.arguments
    $action.WorkingDirectory = $Plan.workingDirectory
    return $definition
}

function Test-BrokerBackupWorkerConfig([string]$Arguments) {
    $info = [Diagnostics.ProcessStartInfo]::new($pythonPath, $Arguments)
    $info.WorkingDirectory = $repoRoot
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $info
    try {
        if (-not $process.Start()) { throw 'BROKER_BACKUP_TASK_PREFLIGHT_FAILED' }
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        if (-not $process.WaitForExit(120000)) {
            $process.Kill()
            throw 'BROKER_BACKUP_TASK_PREFLIGHT_TIMEOUT'
        }
        if ($process.ExitCode -ne 0 -or -not $stdout.Wait(1000) -or -not $stderr.Wait(1000) -or
                $stdout.Result.Length -gt 65536) {
            throw 'BROKER_BACKUP_TASK_PREFLIGHT_FAILED'
        }
        try {
            $result = ConvertFrom-Json -InputObject $stdout.Result -ErrorAction Stop
            if ($result.status -cne 'PLAN_ONLY' -or $result.network_executed -isnot [bool] -or $result.network_executed) {
                throw 'Unexpected worker result'
            }
        }
        catch { throw 'BROKER_BACKUP_TASK_PREFLIGHT_FAILED' }
    }
    finally { $process.Dispose() }
}

if ($Apply -and ($ExpectedInstalledHead -cnotmatch '^[0-9a-f]{40}$' -or
        $ExpectedConfigSha256 -cnotmatch '^[0-9a-f]{64}$' -or $ExpectedPlanSha256 -cnotmatch '^[0-9a-f]{64}$')) {
    throw 'BROKER_BACKUP_TASK_REVIEWED_PLAN_REQUIRED'
}
if (($ExpectedInstalledHead -or $ExpectedConfigSha256) -and
        ($ExpectedInstalledHead -cnotmatch '^[0-9a-f]{40}$' -or $ExpectedConfigSha256 -cnotmatch '^[0-9a-f]{64}$')) {
    throw 'BROKER_BACKUP_TASK_INSTALLATION_PINS_REQUIRED'
}
if ($ExpectedPlanSha256 -and -not $Apply) { throw 'BROKER_BACKUP_TASK_APPLY_REQUIRED' }
if ($Apply -and [IO.Path]::GetFullPath($PSCommandPath) -ine (Join-Path $repoRoot $installerName)) {
    throw 'BROKER_BACKUP_TASK_INSTALLED_SCRIPT_REQUIRED'
}

$offset = [TimeSpan]::FromHours(9)
$now = [DateTimeOffset]::UtcNow.ToOffset($offset)
$start = [DateTimeOffset]::new($now.Year, $now.Month, $now.Day, 11, 10, 0, $offset)
if ($start -le $now.AddMinutes(2)) { $start = $start.AddDays(1) }
$configPin = if ($ExpectedConfigSha256) { $ExpectedConfigSha256 } else { '[review-required]' }
$arguments = ('-B -E -s -X utf8 "{0}" --config "{1}" --expected-config-sha256 {2}' -f
    $workerPath, $configPath, $configPin)

$workerSha = $null
$installerSha = $null
$pythonSha = $null
if ($ExpectedInstalledHead) {
    if ((Get-TimeZone).Id -cne 'Korea Standard Time') { throw 'BROKER_BACKUP_TASK_KST_REQUIRED' }
    if ([IO.DriveInfo]::new('D:\').DriveType -ne [IO.DriveType]::Fixed) {
        throw 'BROKER_BACKUP_TASK_FIXED_DRIVE_REQUIRED'
    }
    if (@(Get-ChildItem Env:GIT_* | Where-Object Name -NE 'GIT_PAGER').Count -ne 0) {
        throw 'BROKER_BACKUP_TASK_GIT_ENVIRONMENT'
    }
    $gitPath = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'Git\cmd\git.exe'
    $null = Get-BrokerBackupFixedFile $gitPath 20000000
    foreach ($directory in @($repoRoot, (Join-Path $repoRoot '.git'))) {
        $item = Get-Item -LiteralPath $directory -Force -ErrorAction SilentlyContinue
        if ($item -isnot [IO.DirectoryInfo] -or $item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'BROKER_BACKUP_TASK_GIT_DIRECTORY'
        }
    }
    $branch = @(& $gitPath --no-optional-locks --no-replace-objects -C $repoRoot symbolic-ref --quiet HEAD 2>$null)
    if ($LASTEXITCODE -ne 0 -or $branch.Count -ne 1 -or $branch[0] -cne 'refs/heads/master' -or
            (Get-BrokerBackupGitRef 'HEAD^{commit}') -cne $ExpectedInstalledHead) {
        throw 'BROKER_BACKUP_TASK_INSTALLED_HEAD_CHANGED'
    }
    $workerSha = Get-BrokerBackupTrackedFileSha $workerName
    $installerSha = Get-BrokerBackupTrackedFileSha $installerName
    $python = Get-BrokerBackupFixedFile $pythonPath 10000000
    $pythonSha = (Get-FileHash -LiteralPath $python.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $config = Get-BrokerBackupFixedFile $configPath 524288
    if ((Get-FileHash -LiteralPath $config.FullName -Algorithm SHA256).Hash.ToLowerInvariant() -cne $ExpectedConfigSha256) {
        throw 'BROKER_BACKUP_TASK_CONFIG_CHANGED'
    }
}

$plan = [ordered]@{
    contract = 'chronos.broker_backup_task_plan.v1'
    taskName = $taskName
    taskPath = '\'
    execute = $pythonPath
    arguments = $arguments + ' --apply'
    workingDirectory = $repoRoot
    userSid = $userSid
    logonType = 'ServiceAccount'
    runLevel = 'Limited'
    timeZone = 'Korea Standard Time'
    startBoundary = $start.ToString("yyyy-MM-dd'T'HH:mm:sszzz", [Globalization.CultureInfo]::InvariantCulture)
    daysInterval = 1
    startWhenAvailable = $true
    multipleInstances = 'IgnoreNew'
    wakeToRun = $false
    executionTimeLimit = 'PT20M'
    restartCount = 0
    allowOnBattery = $true
    registrationMode = 'CreateOnly'
    expectedInstalledHead = $ExpectedInstalledHead
    workerSha256 = $workerSha
    installerSha256 = $installerSha
    pythonSha256 = $pythonSha
    expectedConfigSha256 = $ExpectedConfigSha256
}
$planSha = $null
if ($ExpectedInstalledHead) {
    $planSha = Get-BrokerBackupHash ([Text.Encoding]::UTF8.GetBytes(($plan | ConvertTo-Json -Depth 4 -Compress)))
}
if ($Apply -and $planSha -cne $ExpectedPlanSha256) { throw 'BROKER_BACKUP_TASK_REVIEWED_PLAN_CHANGED' }
if ($ExpectedInstalledHead) {
    # Omit --apply so this verifies local inputs without delivering anything.
    Test-BrokerBackupWorkerConfig $arguments
}
if (-not $Apply) {
    [ordered]@{status='PLAN_ONLY'; register=$false; start=$false; networkExecuted=$false; plan=$plan; planSha256=$planSha} |
        ConvertTo-Json -Depth 5 -Compress
    return
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
try {
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'BROKER_BACKUP_TASK_ELEVATION_REQUIRED'
    }
}
finally { $identity.Dispose() }

$scheduler = New-Object -ComObject 'Schedule.Service'
$scheduler.Connect()
$folder = $scheduler.GetFolder('\')
$definition = New-BrokerBackupDefinition $scheduler $plan
if ([DateTimeOffset]::UtcNow -ge $start.AddSeconds(-30)) { throw 'BROKER_BACKUP_TASK_REVIEW_WINDOW_ELAPSED' }
if ((Get-BrokerBackupGitRef 'HEAD^{commit}') -cne $ExpectedInstalledHead -or
        (Get-BrokerBackupTrackedFileSha $workerName) -cne $workerSha -or
        (Get-BrokerBackupTrackedFileSha $installerName) -cne $installerSha -or
        (Get-FileHash -LiteralPath $pythonPath -Algorithm SHA256).Hash.ToLowerInvariant() -cne $pythonSha -or
        (Get-FileHash -LiteralPath $configPath -Algorithm SHA256).Hash.ToLowerInvariant() -cne $ExpectedConfigSha256) {
    throw 'BROKER_BACKUP_TASK_INSTALLATION_CHANGED'
}
try {
    # TASK_CREATE and TASK_IGNORE_REGISTRATION_TRIGGERS. A concurrent existing task is preserved.
    $registered = $folder.RegisterTaskDefinition($taskName, $definition, (2 -bor 32), $userSid, $null, 5, $null)
}
catch { throw 'BROKER_BACKUP_TASK_CREATE_FAILED_OR_EXISTS' }

$registeredXml = [string]$registered.Xml
try {
    $actual = $folder.GetTask($taskName)
    if (-not $registeredXml -or $actual.Xml -cne $registeredXml -or
            -not (Test-BrokerBackupRegistration $actual $plan)) {
        throw 'BROKER_BACKUP_TASK_READBACK_MISMATCH'
    }
}
catch {
    if ($registeredXml -and $null -ne $actual -and $actual.Xml -ceq $registeredXml) {
        $actual.Enabled = $false
        throw 'BROKER_BACKUP_TASK_READBACK_FAILED_DISABLED'
    }
    throw 'BROKER_BACKUP_TASK_READBACK_REVIEW_REQUIRED'
}
[ordered]@{
    status = 'REGISTERED'
    taskName = $taskName
    start = $false
    networkExecuted = $false
    planSha256 = $planSha
    definitionSha256 = Get-BrokerBackupHash ([Text.Encoding]::UTF8.GetBytes($registeredXml))
    nextRunTime = $actual.NextRunTime
    runtimeVerified = $false
} | ConvertTo-Json -Compress
