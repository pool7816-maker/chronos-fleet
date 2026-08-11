param(
    [Parameter(Mandatory = $true)][string]$Message,
    [string]$Source = "scheduler"
)

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$logDir = Join-Path $root "logs"
$statusPath = Join-Path $logDir "collect_runtime_status.json"
$tempPath = Join-Path $logDir (".collect_runtime_status.json." + $PID + ".tmp")
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$now = [DateTimeOffset]::Now.ToString("yyyy-MM-ddTHH:mm:sszzz")
$payload = [ordered]@{
    schema_version = "chronos.collect_runtime.v1"
    attempt_id = "runtime_batch_" + [guid]::NewGuid().ToString("N")
    source = $Source
    started_at = $now
    finished_at = $now
    status = "failed"
    exit_code = 9009
    interpreter = $null
    command = @("collect_runtime.py", "--source", $Source)
    error_summary = $Message
}
$json = $payload | ConvertTo-Json -Depth 5
[System.IO.File]::WriteAllText(
    $tempPath,
    $json + [Environment]::NewLine,
    (New-Object System.Text.UTF8Encoding($false))
)
Move-Item -LiteralPath $tempPath -Destination $statusPath -Force
