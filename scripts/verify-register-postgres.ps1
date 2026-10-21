param([ValidateSet('register','planning','reports','monitor','satellites')][string]$Suite = 'register')
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
if ($PSVersionTable.PSVersion.Major -lt 7) {
    $env:PSModulePath = "$env:ProgramFiles\WindowsPowerShell\Modules;$env:WINDIR\System32\WindowsPowerShell\v1.0\Modules"
}
Import-Module Microsoft.PowerShell.Security
$runtime = Get-Content -LiteralPath (Join-Path $taskRoot '.local-runtime.json') -Raw | ConvertFrom-Json
if (-not $runtime.database) { throw 'Local PostgreSQL configuration is missing.' }
$database = $runtime.database
$credential = Import-Clixml -LiteralPath (Join-Path $taskRoot $database.credential)
if ($credential.UserName -ne $database.user) { throw 'Database credential user mismatch.' }
$savedDatabaseUrl = $env:DATABASE_URL
$savedPythonUtf8 = $env:PYTHONUTF8
try {
    $encodedUser = [Uri]::EscapeDataString($credential.UserName)
    $encodedPassword = [Uri]::EscapeDataString($credential.GetNetworkCredential().Password)
    $env:DATABASE_URL = "postgresql+psycopg://${encodedUser}:${encodedPassword}@$($database.host):$($database.port)/$($database.name)"
    $encodedPassword = $null
    $env:PYTHONUTF8 = '1'
    $verificationScript = if ($Suite -eq 'satellites') { 'verify_satellites_postgres.py' } elseif ($Suite -eq 'monitor') { 'verify_monitor_postgres.py' } elseif ($Suite -eq 'reports') { 'verify_reports_postgres.py' } elseif ($Suite -eq 'planning') { 'verify_planning_postgres.py' } else { 'verify_register_postgres.py' }
    & $runtime.python (Join-Path $PSScriptRoot $verificationScript)
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL register verification failed.' }
} finally {
    if ($null -eq $savedDatabaseUrl) { Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue } else { $env:DATABASE_URL = $savedDatabaseUrl }
    if ($null -eq $savedPythonUtf8) { Remove-Item Env:PYTHONUTF8 -ErrorAction SilentlyContinue } else { $env:PYTHONUTF8 = $savedPythonUtf8 }
}
