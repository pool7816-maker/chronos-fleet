param([Parameter(Mandatory=$true)][ValidateSet('SERVER','COLLECTOR','BACKUP','MONITOR')][string]$Role)
$ErrorActionPreference='Stop'
$repoRoot=[IO.Path]::GetFullPath($PSScriptRoot)
$pythonPath=Join-Path $repoRoot 'venv\Scripts\python.exe'
$config=Get-Content -LiteralPath (Join-Path $repoRoot 'chronos.local.json') -Raw | ConvertFrom-Json
if ($config.schema_version -ne 3 -or $config.write_policy -notin @('FROZEN','API_ONLY') -or
    $config.database_role -ne 'PRODUCTION' -or $config.host_role -ne 'PRIMARY' -or
    $config.writer_host -ine $env:COMPUTERNAME) { throw 'Reviewed PRIMARY/API_ONLY SSD settings required.' }
if ($Role -eq 'COLLECTOR' -and $config.write_policy -ne 'API_ONLY') { throw 'Collection remains disabled while FROZEN.' }
$directory=Join-Path $repoRoot 'logs\unattended'
New-Item -ItemType Directory -Path $directory -Force | Out-Null
$stamp=$Role+'-'+(Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffZ')+'-'+[guid]::NewGuid().ToString('N')
switch ($Role) {
    'SERVER' {
        $arguments='-B -X utf8 "'+(Join-Path $repoRoot 'server_runtime.py')+'" --serve --startup-wait-seconds 300'
        $server=Get-Content -LiteralPath (Join-Path $repoRoot 'chronos.server.local.json') -Raw | ConvertFrom-Json
        if ($server.writes_enabled -eq $true) { $arguments+=' --enable-writes' }
    }
    'COLLECTOR' { $arguments='-B -X utf8 "'+(Join-Path $repoRoot 'collect_runtime.py')+'" --source scheduler' }
    'BACKUP' {
        $backupConfig=Join-Path ([IO.Path]::GetDirectoryName($config.db_path)) 'backup-cycle.json'
        $arguments='-B -X utf8 "'+(Join-Path $repoRoot 'backup_cycle.py')+'" --config "'+$backupConfig+'" --apply'
    }
    'MONITOR' { $arguments='-B -X utf8 "'+(Join-Path $repoRoot 'server_monitor.py')+'" --apply' }
}
$process=Start-Process -FilePath $pythonPath -ArgumentList $arguments -WorkingDirectory $repoRoot -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $directory ($stamp+'.out.log')) `
    -RedirectStandardError (Join-Path $directory ($stamp+'.err.log')) -Wait -PassThru
exit $process.ExitCode
