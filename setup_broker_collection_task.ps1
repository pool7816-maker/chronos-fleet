[CmdletBinding()]
param(
    [string]$ExpectedInstalledHead,
    [string]$ExpectedSeedSha256,
    [string]$ExpectedPlanSha256,
    [string]$ExpectedExistingDefinitionSha256,
    [switch]$AddBootTrigger,
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath($PSScriptRoot)
if ($repoRoot -ine 'D:\chronos-system\chronos-fleet') { $repoRoot = 'D:\chronos-fleet' }
$taskName = 'ChronosFleet_BrokerEvidence_Daily'
$userSid = 'S-1-5-19'
$seedPath = Join-Path (Split-Path $repoRoot -Parent) 'chronos-data\broker-collection-state\seed.json'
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
    $triggerCount = if ($Plan.bootDelay) { 2 } else { 1 }
    if ($definition.Actions.Count -ne 1 -or $definition.Triggers.Count -ne $triggerCount) { return $false }
    if ($Plan.bootDelay) {
        $boot = $definition.Triggers.Item(2)
        if ($boot.Type -ne 8 -or -not $boot.Enabled -or $boot.Delay -cne $Plan.bootDelay -or
                $boot.StartBoundary -or $boot.EndBoundary -or $boot.Repetition.Interval) { return $false }
    }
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

function Get-BrokerTaskSnapshot($Task) {
    $xml = [string]$Task.Xml
    # OWNER_SECURITY_INFORMATION | GROUP_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION
    $security = [string]$Task.GetSecurityDescriptor(7)
    if (-not $xml -or -not $security) { throw 'BROKER_TASK_EXISTING_DEFINITION_UNAVAILABLE' }
    return @{
        xml = $xml
        definitionSha256 = Get-BrokerHash ([Text.Encoding]::UTF8.GetBytes($xml))
        security = $security
        securitySha256 = Get-BrokerHash ([Text.Encoding]::UTF8.GetBytes($security))
    }
}

function Get-BrokerDefinitionWithoutBoot($Definition) {
    # Compare definitions after COM has expanded the scheduler's omitted defaults.
    [xml]$xml = $Definition.XmlText
    $namespace = [Xml.XmlNamespaceManager]::new($xml.NameTable)
    $namespace.AddNamespace('task', 'http://schemas.microsoft.com/windows/2004/02/mit/task')
    foreach ($node in $xml.SelectNodes('/task:Task/task:Triggers/task:BootTrigger', $namespace)) {
        $null = $node.ParentNode.RemoveChild($node)
    }
    return $xml.DocumentElement.OuterXml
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
if ($AddBootTrigger -and (-not $ExpectedInstalledHead -or -not $ExpectedSeedSha256)) {
    throw 'BROKER_TASK_BOOT_INSTALLATION_PINS_REQUIRED'
}
if (($AddBootTrigger -and $Apply -and -not $ExpectedExistingDefinitionSha256) -or
        ($ExpectedExistingDefinitionSha256 -and (-not $AddBootTrigger -or
            $ExpectedExistingDefinitionSha256 -cnotmatch '^[0-9a-f]{64}$'))) {
    throw 'BROKER_TASK_EXISTING_DEFINITION_PIN_REQUIRED'
}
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
if ($AddBootTrigger) {
    $scheduler = New-Object -ComObject 'Schedule.Service'
    $scheduler.Connect()
    $folder = $scheduler.GetFolder('\')
    $existing = $folder.GetTask($taskName)
    $before = Get-BrokerTaskSnapshot $existing
    if ($ExpectedExistingDefinitionSha256 -and
            $before.definitionSha256 -cne $ExpectedExistingDefinitionSha256) {
        throw 'BROKER_TASK_EXISTING_DEFINITION_CHANGED'
    }
    $daily = $existing.Definition.Triggers.Item(1)
    if ($daily.StartBoundary -cnotmatch '^\d{4}-\d{2}-\d{2}T10:20:00\+09:00$') {
        throw 'BROKER_TASK_EXISTING_DAILY_BOUNDARY'
    }
    $plan.startBoundary = $daily.StartBoundary
    if (-not (Test-BrokerRegistration $existing $plan)) {
        throw 'BROKER_TASK_EXISTING_DEFINITION_NOT_DAILY'
    }
    $definition = $scheduler.NewTask(0)
    $definition.XmlText = $before.xml
    $unchangedDefinition = Get-BrokerDefinitionWithoutBoot $definition
    $plan.contract = 'chronos.broker_collection_task_plan.v2'
    $plan.registrationMode = 'AddBootTrigger'
    $plan.bootDelay = 'PT3M'
    $boot = $definition.Triggers.Create(8)
    $boot.Delay = $plan.bootDelay
    $boot.Enabled = $true
    $plan.existingDefinitionSha256 = $before.definitionSha256
    $plan.existingSecuritySha256 = $before.securitySha256
    $plan.proposedDefinitionSha256 = Get-BrokerHash ([Text.Encoding]::UTF8.GetBytes($definition.XmlText))
    if ((Get-BrokerDefinitionWithoutBoot $definition) -cne $unchangedDefinition) {
        throw 'BROKER_TASK_BOOT_DELTA_MISMATCH'
    }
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

if ($AddBootTrigger) {
    $ready = $folder.GetTask($taskName)
    $readySnapshot = Get-BrokerTaskSnapshot $ready
    if ($readySnapshot.definitionSha256 -cne $before.definitionSha256 -or
            $readySnapshot.securitySha256 -cne $before.securitySha256) {
        throw 'BROKER_TASK_EXISTING_DEFINITION_CHANGED'
    }
    # Leave any in-flight run or imminent natural trigger alone.
    if ($ready.State -ne 3 -or $ready.GetInstances(0).Count -ne 0 -or
            $ready.NextRunTime -le (Get-Date).AddMinutes(5) -or
            (Test-Path -LiteralPath (Join-Path (Split-Path -Parent $seedPath) 'collection.lock'))) {
        throw 'BROKER_TASK_EXISTING_NOT_QUIET'
    }
    # TASK_UPDATE | TASK_DONT_ADD_PRINCIPAL_ACE | TASK_IGNORE_REGISTRATION_TRIGGERS.
    # An absent task cannot be created by this mode. Pass its exact security descriptor.
    $updateFlags = 4 -bor 16 -bor 32
    try {
        $registered = $folder.RegisterTaskDefinition($taskName, $definition, $updateFlags, $userSid, $null, 5, $before.security)
        $updated = Get-BrokerTaskSnapshot $registered
    }
    catch {
        $observed = Get-BrokerTaskSnapshot ($folder.GetTask($taskName))
        if ($observed.definitionSha256 -ceq $before.definitionSha256 -and
                $observed.securitySha256 -ceq $before.securitySha256) {
            throw 'BROKER_TASK_BOOT_UPDATE_REJECTED'
        }
        throw 'BROKER_TASK_BOOT_UPDATE_REVIEW_REQUIRED'
    }
    try {
        $actual = $folder.GetTask($taskName)
        $actualSnapshot = Get-BrokerTaskSnapshot $actual
        if ($actualSnapshot.definitionSha256 -cne $updated.definitionSha256 -or
                $actualSnapshot.securitySha256 -cne $before.securitySha256 -or
                -not (Test-BrokerRegistration $actual $plan) -or
                (Get-BrokerDefinitionWithoutBoot $actual.Definition) -cne $unchangedDefinition) {
            throw 'BROKER_TASK_BOOT_READBACK_MISMATCH'
        }
    }
    catch {
        $current = $folder.GetTask($taskName)
        $currentSnapshot = Get-BrokerTaskSnapshot $current
        if ($current.State -ne 3 -or $current.GetInstances(0).Count -ne 0 -or
                $currentSnapshot.definitionSha256 -cne $updated.definitionSha256 -or
                $currentSnapshot.securitySha256 -cne $updated.securitySha256) {
            throw 'BROKER_TASK_BOOT_ROLLBACK_REVIEW_REQUIRED'
        }
        try {
            $null = $folder.RegisterTask($taskName, $before.xml, $updateFlags, $userSid, $null, 5, $before.security)
            $restored = Get-BrokerTaskSnapshot ($folder.GetTask($taskName))
        }
        catch { throw 'BROKER_TASK_BOOT_ROLLBACK_REVIEW_REQUIRED' }
        if ($restored.definitionSha256 -cne $before.definitionSha256 -or
                $restored.securitySha256 -cne $before.securitySha256) {
            throw 'BROKER_TASK_BOOT_ROLLBACK_READBACK_FAILED'
        }
        throw 'BROKER_TASK_BOOT_READBACK_FAILED_RESTORED'
    }
    [ordered]@{
        status = 'BOOT_TRIGGER_ADDED'
        taskName = $taskName
        start = $false
        planSha256 = $planSha
        previousDefinitionSha256 = $before.definitionSha256
        definitionSha256 = $actualSnapshot.definitionSha256
        securitySha256 = $actualSnapshot.securitySha256
        nextRunTime = $actual.NextRunTime
        runtimeVerified = $false
    } | ConvertTo-Json -Compress
    return
}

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
