param([string]$PgDumpPath='D:\PostgreSQL\bin\pg_dump.exe')
$ErrorActionPreference='Stop'
if($PSVersionTable.PSVersion.Major -lt 7){$env:PSModulePath="$PSHOME\Modules;$env:ProgramFiles\WindowsPowerShell\Modules;$env:USERPROFILE\Documents\WindowsPowerShell\Modules"}
Import-Module Microsoft.PowerShell.Security -ErrorAction Stop
$projectRoot=Split-Path $PSScriptRoot
$runtime=Get-Content (Join-Path $projectRoot '.local-runtime.json') -Raw|ConvertFrom-Json
if(-not $runtime.database){throw 'No PostgreSQL connection configured.'}
$database=$runtime.database
$credential=Import-Clixml -LiteralPath (Join-Path $projectRoot $database.credential)
if($credential.UserName -ne $database.user){throw 'Credential user mismatch.'}
$backupDirectory=Join-Path $projectRoot 'backups'
New-Item -ItemType Directory -Force -Path $backupDirectory|Out-Null
$stamp=[DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
$destination=Join-Path $backupDirectory "agro-postgres-$stamp.dump"
$previousPassword=$env:PGPASSWORD
try {
    $env:PGPASSWORD=$credential.GetNetworkCredential().Password
    & $PgDumpPath -h $database.host -p $database.port -U $database.user -w -d $database.name --format=custom --file=$destination
    if($LASTEXITCODE -ne 0){throw 'PostgreSQL backup failed.'}
    $digest=(Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash
    "$digest  $([IO.Path]::GetFileName($destination))"|Set-Content -Encoding ASCII ($destination+'.sha256')
    Write-Output "Database backup: $destination"
    Write-Output 'Raster files, analysis outputs and reports also require a copy of backend\data.'
} finally {
    if($null -eq $previousPassword){Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue}else{$env:PGPASSWORD=$previousPassword}
}
