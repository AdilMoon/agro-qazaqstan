param([string]$PythonPath = '')
$ErrorActionPreference='Stop'
if($PSVersionTable.PSVersion.Major -lt 7){$env:PSModulePath="$PSHOME\Modules;$env:ProgramFiles\WindowsPowerShell\Modules;$env:USERPROFILE\Documents\WindowsPowerShell\Modules"}
Import-Module Microsoft.PowerShell.Security -ErrorAction Stop
$taskRoot=$PSScriptRoot
$runtimeFile=Join-Path $taskRoot '.local-runtime.json'
$runtime=if(Test-Path -LiteralPath $runtimeFile){Get-Content -LiteralPath $runtimeFile -Raw|ConvertFrom-Json}else{$null}
if(-not $PythonPath){
    if($runtime.python){$PythonPath=$runtime.python}
    elseif(Test-Path -LiteralPath (Join-Path $taskRoot '.venv/Scripts/python.exe')){$PythonPath=Join-Path $taskRoot '.venv/Scripts/python.exe'}
    else{throw 'Create .venv and install backend/requirements.txt, or pass -PythonPath.'}
}
$taskNode=(Get-Command node.exe -ErrorAction Stop).Source
$taskVite=Join-Path $taskRoot 'frontend/node_modules/vite/bin/vite.js'
if(-not(Test-Path -LiteralPath $taskVite)){throw 'Run npm ci in frontend first.'}
$taskLogs=Join-Path $taskRoot '.local-logs'
New-Item -ItemType Directory -Force -Path $taskLogs|Out-Null
$savedDatabaseUrl=$env:DATABASE_URL
try {
    $expectedDatabase='sqlite (local development)'
    if($runtime.database){
        $database=$runtime.database
        $credential=Import-Clixml -LiteralPath (Join-Path $taskRoot $database.credential)
        if($credential.UserName -ne $database.user){throw 'Database credential user mismatch.'}
        $encodedPassword=[Uri]::EscapeDataString($credential.GetNetworkCredential().Password)
        $env:DATABASE_URL="postgresql+psycopg://$($database.user):$encodedPassword@$($database.host):$($database.port)/$($database.name)"
        $encodedPassword=$null;$expectedDatabase='postgresql/postgis'
    }
    $env:APP_ENV='development';$env:DEMO_MODE='true';$env:APP_ORIGIN='http://127.0.0.1:5173';$env:PYTHONUTF8='1'
    $env:DATA_DIR=Join-Path $taskRoot 'backend/data'
    $taskHealth=$null
    try{$taskHealth=Invoke-RestMethod 'http://127.0.0.1:8000/api/health' -TimeoutSec 2}catch{}
    if($taskHealth){
        if($taskHealth.status -ne 'ok' -or $taskHealth.database -ne $expectedDatabase){throw 'Port 8000 is occupied by an API with unexpected database settings. Stop it before starting this project.'}
    } else {
        Start-Process -FilePath $PythonPath -ArgumentList @('-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000') -WorkingDirectory (Join-Path $taskRoot 'backend') -WindowStyle Hidden -RedirectStandardOutput (Join-Path $taskLogs 'api.log') -RedirectStandardError (Join-Path $taskLogs 'api-error.log')
        for($probe=0;$probe -lt 40;$probe++){
            Start-Sleep -Milliseconds 500
            try{$taskHealth=Invoke-RestMethod 'http://127.0.0.1:8000/api/health' -TimeoutSec 2;if($taskHealth.status -eq 'ok'){break}}catch{}
        }
        if(-not $taskHealth -or $taskHealth.database -ne $expectedDatabase){throw 'API failed to start with the expected database. See .local-logs/api-error.log.'}
    }
} finally {
    # Do not pass database credentials to Vite or leave them in the calling shell.
    if($null -eq $savedDatabaseUrl){Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue}else{$env:DATABASE_URL=$savedDatabaseUrl}
}
$taskWebRunning=$false
try{$taskPage=Invoke-WebRequest 'http://127.0.0.1:5173' -UseBasicParsing -TimeoutSec 2;$taskWebRunning=$taskPage.Content.Contains('Agro Qazaqstan')}catch{}
if(-not $taskWebRunning){
    Start-Process -FilePath $taskNode -ArgumentList @($taskVite,'preview','--configLoader','native','--host','127.0.0.1','--port','5173') -WorkingDirectory (Join-Path $taskRoot 'frontend') -WindowStyle Hidden -RedirectStandardOutput (Join-Path $taskLogs 'web.log') -RedirectStandardError (Join-Path $taskLogs 'web-error.log')
}
Write-Output "Database: $expectedDatabase"
Write-Output 'Site: http://127.0.0.1:5173'
Write-Output 'API: http://127.0.0.1:8000/api/docs'
