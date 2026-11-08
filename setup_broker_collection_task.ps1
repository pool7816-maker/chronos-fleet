[CmdletBinding()]
param(
    [string]$ExpectedInstalledHead,
    [string]$ExpectedSeedSha256,
    [string]$ExpectedPlanSha256,
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
$repoRoot = 'D:\chronos-fleet'
$taskName = 'ChronosFleet_BrokerEvidence_Daily'
$userSid = 'S-1-5-19'
$seedPath = 'D:\chronos-data\broker-collection-state\seed.json'
$runnerName = 'run_broker_collection.py'
$installerName = 'setup_broker_collection_task.ps1'
$runnerPath = Join-Path $repoRoot $runnerName
$pythonPath = Join-Path $repoRoot 'venv\Scripts\python.exe'

function Get-BrokerHash([byte[]]$Bytes, [switch]$GitBlob) {
    $hash = if ($GitBlob) { [Security.Cryptography.SHA1]::Create() } else {
        [Security.Cryptography.SHA256]::Create()
    }
    try { return [BitConverter]::ToString($hash.ComputeHash($Bytes)).Replace('-', '').ToLowerInvariant() }
    finally { $hash.Dispose() }
}

function Get-BrokerFixedFile([string]$Path, [long]$Maximum) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item -isnot [IO.FileInfo] -or $item.Length -lt 1 -or $item.Length -gt $Maximum) {
        throw 'BROKER_TASK_FILE_INVALID'
    }
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'BROKER_TASK_REPARSE_POINT' }
    for ($part = $item.Directory; $null -ne $part; $part = $part.Parent) {
        if ($part.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'BROKER_TASK_REPARSE_POINT'
        }
    }
    return $item
}

function Get-BrokerGitRef([string]$Ref) {
    $value = @(& $gitPath --no-optional-locks --no-replace-objects -C $repoRoot rev-parse --verify $Ref 2>$null)
    if ($LASTEXITCODE -ne 0 -or $value.Count -ne 1 -or $value[0] -cnotmatch '^[0-9a-f]{40}$') {
        throw 'BROKER_TASK_GIT_REFERENCE'
    }
    return $value[0]
}

function Get-BrokerTrackedFileSha([string]$Name) {
    $file = Get-BrokerFixedFile (Join-Path $repoRoot $Name) 1048576
    $bytes = [IO.File]::ReadAllBytes($file.FullName)
    $utf8 = [Text.UTF8Encoding]::new($false, $true)
    # Git for Windows may check out LF sources as CRLF. Bind both the tracked
    # content and the installed raw bytes that the reviewer actually saw.
    $text = $utf8.GetString($bytes).Replace([string][char]13 + [char]10, [string][char]10)
    $normalized = $utf8.GetBytes($text)
    $header = [Text.Encoding]::ASCII.GetBytes('blob ' + $normalized.Length + [char]0)
    $blob = Get-BrokerHash ([byte[]]($header + $normalized)) -GitBlob
    if ($blob -cne (Get-BrokerGitRef ($ExpectedInstalledHead + ':' + $Name))) {
        throw 'BROKER_TASK_TRACKED_SOURCE_CHANGED'
    }
    return Get-BrokerHash $bytes
}

function Test-BrokerRegistration($Task, $Plan) {
    $definition = $Task.Definition
    $principal = $definition.Principal
    $settings = $definition.Settings
    if ($definition.Actions.Count -ne 1 -or $definition.Triggers.Count -ne 1) { return $false }
    $action = $definition.Actions.Item(1)
    $trigger = $definition.Triggers.Item(1)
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

if ($Apply -and ($ExpectedInstalledHead -cnotmatch '^[0-9a-f]{40}$' -or
        $ExpectedSeedSha256 -cnotmatch '^[0-9a-f]{64}$' -or $ExpectedPlanSha256 -cnotmatch '^[0-9a-f]{64}$')) {
    throw 'BROKER_TASK_REVIEWED_PLAN_REQUIRED'
}
if (($ExpectedInstalledHead -or $ExpectedSeedSha256) -and
        ($ExpectedInstalledHead -cnotmatch '^[0-9a-f]{40}$' -or $ExpectedSeedSha256 -cnotmatch '^[0-9a-f]{64}$')) {
    throw 'BROKER_TASK_INSTALLATION_PINS_REQUIRED'
}
if ($ExpectedPlanSha256 -and -not $Apply) { throw 'BROKER_TASK_APPLY_REQUIRED' }
if ($Apply -and [IO.Path]::GetFullPath($PSScriptRoot) -ine $repoRoot) {
    throw 'BROKER_TASK_INSTALLED_SCRIPT_REQUIRED'
}

$offset = [TimeSpan]::FromHours(9)
$now = [DateTimeOffset]::UtcNow.ToOffset($offset)
$start = [DateTimeOffset]::new($now.Year, $now.Month, $now.Day, 10, 20, 0, $offset)
if ($start -le $now.AddMinutes(2)) { $start = $start.AddDays(1) }

$runnerSha = $null
$installerSha = $null
$pythonSha = $null
if ($ExpectedInstalledHead) {
    if ((Get-TimeZone).Id -cne 'Korea Standard Time') { throw 'BROKER_TASK_KST_REQUIRED' }
    if ([IO.DriveInfo]::new('D:\').DriveType -ne [IO.DriveType]::Fixed) {
        throw 'BROKER_TASK_FIXED_DRIVE_REQUIRED'
    }
    # Only reference/blob reads. Never run hooks, external filters or the broker.
    if (@(Get-ChildItem Env:GIT_* | Where-Object Name -NE 'GIT_PAGER').Count -ne 0) {
        throw 'BROKER_TASK_GIT_ENVIRONMENT'
    }
    $gitPath = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'Git\cmd\git.exe'
    $null = Get-BrokerFixedFile $gitPath 20000000
    $gitDir = Get-Item -LiteralPath (Join-Path $repoRoot '.git') -Force
    if ($gitDir -isnot [IO.DirectoryInfo] -or $gitDir.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'BROKER_TASK_GIT_DIRECTORY'
    }
    if ((Get-BrokerGitRef 'HEAD^{commit}') -cne $ExpectedInstalledHead) { throw 'BROKER_TASK_INSTALLED_HEAD_CHANGED' }
    $runnerSha = Get-BrokerTrackedFileSha $runnerName
    $installerSha = Get-BrokerTrackedFileSha $installerName
    $python = Get-BrokerFixedFile $pythonPath 10000000
    $pythonSha = (Get-FileHash -LiteralPath $python.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $seed = Get-BrokerFixedFile $seedPath 524288
    if ((Get-FileHash -LiteralPath $seed.FullName -Algorithm SHA256).Hash.ToLowerInvariant() -cne $ExpectedSeedSha256) {
        throw 'BROKER_TASK_SEED_CHANGED'
    }
}

$plan = [ordered]@{
    contract = 'chronos.broker_collection_task_plan.v1'
    taskName = $taskName
    taskPath = '\'
    execute = $pythonPath
    arguments = ('-B -E -s -X utf8 "{0}" --seed "{1}" --expected-seed-sha256 {2} --service --run --max-window-days 7' -f
        $runnerPath, $seedPath, $ExpectedSeedSha256)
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
    executionTimeLimit = 'PT10M'
    restartCount = 0
    allowOnBattery = $true
    registrationMode = 'CreateOnly'
    expectedInstalledHead = $ExpectedInstalledHead
    runnerSha256 = $runnerSha
    installerSha256 = $installerSha
    pythonSha256 = $pythonSha
    expectedSeedSha256 = $ExpectedSeedSha256
}
$planJson = $plan | ConvertTo-Json -Depth 4 -Compress
$planSha = $null
if ($ExpectedInstalledHead) { $planSha = Get-BrokerHash ([Text.Encoding]::UTF8.GetBytes($planJson)) }
if (-not $Apply) {
    [ordered]@{status='PLAN_ONLY'; register=$false; start=$false; plan=$plan; planSha256=$planSha} |
        ConvertTo-Json -Depth 5 -Compress
    return
}
if ($planSha -cne $ExpectedPlanSha256) { throw 'BROKER_TASK_REVIEWED_PLAN_CHANGED' }

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
try {
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'BROKER_TASK_ELEVATION_REQUIRED'
    }
}
finally { $identity.Dispose() }

$scheduler = New-Object -ComObject 'Schedule.Service'
$scheduler.Connect()
$folder = $scheduler.GetFolder('\')
$definition = $scheduler.NewTask(0)
$definition.RegistrationInfo.Description = 'Chronos broker read-only evidence on the protected local SSD.'
$definition.Principal.UserId = $userSid
$definition.Principal.LogonType = 5
$definition.Principal.RunLevel = 0
$definition.Settings.Enabled = $true
$definition.Settings.MultipleInstances = 2
$definition.Settings.StartWhenAvailable = $true
$definition.Settings.WakeToRun = $false
$definition.Settings.ExecutionTimeLimit = $plan.executionTimeLimit
$definition.Settings.RestartCount = 0
$definition.Settings.DisallowStartIfOnBatteries = $false
$definition.Settings.StopIfGoingOnBatteries = $false
$trigger = $definition.Triggers.Create(2)
$trigger.StartBoundary = $plan.startBoundary
$trigger.DaysInterval = 1
$trigger.Enabled = $true
$action = $definition.Actions.Create(0)
$action.Path = $plan.execute
$action.Arguments = $plan.arguments
$action.WorkingDirectory = $plan.workingDirectory

if ([DateTimeOffset]::UtcNow -ge $start) { throw 'BROKER_TASK_START_BOUNDARY_ELAPSED' }
try {
    # TASK_CREATE (2) refuses any existing task, even if one appears concurrently.
    $registered = $folder.RegisterTaskDefinition($taskName, $definition, 2, $userSid, $null, 5, $null)
}
catch { throw 'BROKER_TASK_CREATE_FAILED_OR_EXISTS' }

try {
    if (-not (Test-BrokerRegistration ($folder.GetTask($taskName)) $plan)) {
        throw 'BROKER_TASK_READBACK_MISMATCH'
    }
}
catch {
    $registered.Enabled = $false
    throw 'BROKER_TASK_READBACK_FAILED_DISABLED'
}
[ordered]@{
    status = 'REGISTERED'
    taskName = $taskName
    start = $false
    planSha256 = $planSha
    definitionSha256 = Get-BrokerHash ([Text.Encoding]::UTF8.GetBytes($registered.Xml))
    nextRunTime = $registered.NextRunTime
    runtimeVerified = $false
} | ConvertTo-Json -Compress
