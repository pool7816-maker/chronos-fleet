param()
$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$pythonPath = Join-Path $repoRoot 'venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) { throw 'Server Python is missing.' }
$logDirectory = Join-Path $repoRoot 'logs\server_pilot'
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffZ') + '-' + [guid]::NewGuid().ToString('N')
$arguments = '-B -X utf8 "' + (Join-Path $repoRoot 'server_runtime.py') + '" --serve --startup-wait-seconds 300'
$process = Start-Process -FilePath $pythonPath -ArgumentList $arguments -WorkingDirectory $repoRoot `
    -WindowStyle Hidden -PassThru -Wait -RedirectStandardOutput (Join-Path $logDirectory ($stamp + '.out.log')) `
    -RedirectStandardError (Join-Path $logDirectory ($stamp + '.err.log'))
exit $process.ExitCode
