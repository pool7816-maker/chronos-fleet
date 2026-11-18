param()
$ErrorActionPreference='Stop'
$repoRoot=[IO.Path]::GetFullPath($PSScriptRoot)
$pythonPath=Join-Path $repoRoot 'venv\Scripts\python.exe'
$configPath=Join-Path $repoRoot 'chronos.notifications.local.json'
# The file itself and its parent must have protected Admin/System/LocalService ACLs.
# Production can point this non-secret locator at a protected credential file.
$locator=Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
if (@($locator.PSObject.Properties.Name).Count -ne 1 -or -not $locator.credential_file) { throw 'Private notification locator required.' }
# Portfolio risk observations can read the authority DB. The delivery worker only writes its file outbox.
$env:CHRONOS_FORCE_READ_ONLY='1'
& $pythonPath -B -X utf8 (Join-Path $repoRoot 'server_notifications.py') --config $locator.credential_file --apply --enable-network
$deliveryResult=$LASTEXITCODE
if ($deliveryResult -ne 0) { exit $deliveryResult }
# Archive only acknowledged/filtered events before compacting the observer's
# active outbox. Original immutable snapshots remain; no file deletion.
& $pythonPath -B -X utf8 (Join-Path $repoRoot 'server_notifications.py') --archive-delivered --apply
exit $LASTEXITCODE
