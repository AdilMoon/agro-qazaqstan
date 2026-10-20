$ErrorActionPreference='Stop'
if($PSVersionTable.PSVersion.Major -lt 7){$env:PSModulePath="$PSHOME\Modules;$env:ProgramFiles\WindowsPowerShell\Modules;$env:USERPROFILE\Documents\WindowsPowerShell\Modules"}
Import-Module Microsoft.PowerShell.Security -ErrorAction Stop
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$projectRoot=Split-Path $PSScriptRoot
$statusFile=Join-Path $projectRoot '.local-logs/postgres-connect.json'
$python='D:/CodexRuntime/agro-monitor-20261001/venv/Scripts/python.exe'
$credentialFile=Join-Path $projectRoot '.local-secrets/postgres.xml'
try {
    if(Test-Path -LiteralPath $credentialFile){throw 'Application credential already exists. Review before reconnecting.'}
    Write-Host 'Agro Qazaqstan | PostgreSQL 17 | 127.0.0.1:5433' -ForegroundColor Cyan
    Write-Host 'Enter the existing postgres password. It will not be saved.'
    $env:PGHOST='127.0.0.1';$env:PGPORT='5433';$env:PGUSER='postgres';$env:PGCONNECT_TIMEOUT='8'
    $env:PGCLIENTENCODING='UTF8';$env:PYTHONUTF8='1'
    for($attempt=1;$attempt -le 3;$attempt++){
        @{status='waiting_for_password';attempt=$attempt}|ConvertTo-Json|Set-Content -Encoding UTF8 $statusFile
        $securePassword=Read-Host 'PostgreSQL 17 postgres password' -AsSecureString
        $pointer=[Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
        try{$env:PGPASSWORD=[Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)}
        finally{[Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer);$securePassword.Dispose()}
        try {
            $version=& 'D:/PostgreSQL/bin/psql.exe' -X -w -d postgres -At -c 'SHOW server_version_num' 2>&1
            if($LASTEXITCODE -ne 0){throw 'Authentication failed'}
            if([int]$version -lt 170000 -or [int]$version -ge 180000){throw 'Wrong PostgreSQL version'}
            break
        } catch {
            if($attempt -eq 3){throw 'PostgreSQL 17 did not accept the password.'}
            Write-Host 'Connection failed. Check the password and keyboard layout, or Ctrl+C to cancel.' -ForegroundColor Yellow
        }
    }
    $randomBytes=New-Object byte[] 36
    $rng=[Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($randomBytes);$rng.Dispose()
    $applicationPassword=[Convert]::ToBase64String($randomBytes).Replace('+','-').Replace('/','_')
    $applicationSecure=ConvertTo-SecureString $applicationPassword -AsPlainText -Force
    $applicationCredential=New-Object Management.Automation.PSCredential('agro_app',$applicationSecure)
    # Save the generated application secret before migration to allow recovery after a crash.
    New-Item -ItemType Directory -Force -Path (Split-Path $credentialFile)|Out-Null
    $applicationCredential|Export-Clixml -LiteralPath $credentialFile
    $env:AGRO_ADMIN_PASSWORD=$env:PGPASSWORD;$env:AGRO_APP_PASSWORD=$applicationPassword
    @{status='copying'}|ConvertTo-Json|Set-Content -Encoding UTF8 $statusFile
    & $python (Join-Path $PSScriptRoot 'migrate_sqlite_postgres.py')
    if($LASTEXITCODE -ne 0){throw 'Migration failed. Read .local-logs/postgres-migration.json. SQLite backup is preserved.'}
    $runtime=Get-Content (Join-Path $projectRoot '.local-runtime.json') -Raw|ConvertFrom-Json
    $runtime|Add-Member -Force NoteProperty database ([pscustomobject]@{host='127.0.0.1';port=5433;name='agro_qazaqstan';user='agro_app';credential='.local-secrets/postgres.xml'})
    $runtime|ConvertTo-Json -Depth 5|Set-Content -Encoding UTF8 (Join-Path $projectRoot '.local-runtime.json')
    Remove-Item Env:AGRO_ADMIN_PASSWORD,Env:AGRO_APP_PASSWORD,Env:PGPASSWORD -ErrorAction SilentlyContinue
    & (Join-Path $projectRoot 'start-local.ps1')
    $health=Invoke-RestMethod 'http://127.0.0.1:8000/api/health' -TimeoutSec 10
    if($health.database -ne 'postgresql/postgis'){throw 'API is not using PostgreSQL.'}
    @{status='complete';database=$health.database;root=$projectRoot}|ConvertTo-Json|Set-Content -Encoding UTF8 $statusFile
    Write-Host 'SUCCESS: project is running from D:\Agro-Qazaqstan with PostgreSQL 17.' -ForegroundColor Green
} catch {
    @{status='error';message=$_.Exception.Message}|ConvertTo-Json|Set-Content -Encoding UTF8 $statusFile
    Write-Host $_.Exception.Message -ForegroundColor Red
} finally {
    Remove-Item Env:AGRO_ADMIN_PASSWORD,Env:AGRO_APP_PASSWORD,Env:PGPASSWORD -ErrorAction SilentlyContinue
    $applicationPassword=$null
    if($applicationSecure){$applicationSecure.Dispose()}
}
Read-Host 'Press Enter to close'
