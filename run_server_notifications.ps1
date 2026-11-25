param()
$ErrorActionPreference='Stop'
$repoRoot=[IO.Path]::GetFullPath($PSScriptRoot)
$pythonPath=Join-Path $repoRoot 'venv\Scripts\python.exe'
$configPath=Join-Path $repoRoot 'chronos.notifications.local.json'
# The file itself and its parent must have protected Admin/System/LocalService ACLs.
# Production can point this non-secret locator at a protected credential file.
$locator=Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
if (@($locator.PSObject.Properties.Name).Count -ne 1 -or -not $locator.credential_file) { throw 'Private notification locator required.' }
$credentialFile=[string]$locator.credential_file
if ($repoRoot -ieq 'D:\chronos-system\chronos-fleet' -and $credentialFile.StartsWith('D:\chronos-fleet\', [StringComparison]::OrdinalIgnoreCase)) {
    $relative=$credentialFile.Substring('D:\chronos-fleet\'.Length)
    if ('..' -in $relative.Split('\')) { throw 'Private notification locator path is invalid.' }
    $credentialFile=Join-Path $repoRoot $relative
}
# Portfolio risk observations can read the authority DB. The delivery worker only writes its file outbox.
$env:CHRONOS_FORCE_READ_ONLY='1'
& $pythonPath -B -X utf8 (Join-Path $repoRoot 'server_notifications.py') --config $credentialFile --apply --enable-network
$deliveryResult=$LASTEXITCODE
if ($deliveryResult -ne 0) { exit $deliveryResult }
# Archive only acknowledged/filtered events before compacting the observer's
# active outbox. Original immutable snapshots remain; no file deletion.
& $pythonPath -B -X utf8 (Join-Path $repoRoot 'server_notifications.py') --archive-delivered --apply
exit $LASTEXITCODE
