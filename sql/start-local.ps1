param(
    [string]$Bin = (Join-Path $PSScriptRoot '../.local/pgsql/bin')
)

$ErrorActionPreference = 'Stop'
$localDir = Join-Path (Split-Path $PSScriptRoot -Parent) '.local'
$data = Join-Path $localDir 'pgdata'
$passFile = Join-Path $localDir 'pgpass.conf'
$port = 55432

if (!(Test-Path -LiteralPath (Join-Path $Bin 'initdb.exe'))) {
    throw 'Pass -Bin with the PostgreSQL bin directory.'
}
New-Item -ItemType Directory -Force $localDir | Out-Null

if (!(Test-Path -LiteralPath (Join-Path $data 'PG_VERSION'))) {
    $bytes = New-Object byte[] 24
    $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $generator.GetBytes($bytes)
    }
    finally {
        $generator.Dispose()
    }
    $password = [BitConverter]::ToString($bytes).Replace('-', '')
    $passwordInput = Join-Path $localDir 'initdb-password'
    try {
        Set-Content -LiteralPath $passwordInput -Encoding ascii -Value $password
        & (Join-Path $Bin 'initdb.exe') -D $data -U eduflow -A scram-sha-256 --pwfile=$passwordInput --encoding=UTF8 --locale=C
        if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL initialization failed.' }
        Set-Content -LiteralPath $passFile -Encoding ascii -Value "127.0.0.1:${port}:*:eduflow:${password}"
    }
    finally {
        Remove-Item -LiteralPath $passwordInput -ErrorAction SilentlyContinue
    }
}

& (Join-Path $Bin 'pg_ctl.exe') status -D $data | Out-Null
if ($LASTEXITCODE -eq 3) {
    & (Join-Path $Bin 'pg_ctl.exe') start -D $data -l (Join-Path $localDir 'postgres.log') -o "-h 127.0.0.1 -p $port" -w
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL startup failed.' }
}
elseif ($LASTEXITCODE -ne 0) {
    throw 'Unable to determine PostgreSQL status.'
}

$previousPassFile = $env:PGPASSFILE
try {
    $env:PGPASSFILE = $passFile
    $exists = & (Join-Path $Bin 'psql.exe') -X -w -h '127.0.0.1' -p $port -U eduflow -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = 'eduflow'"
    if ($LASTEXITCODE -ne 0) { throw 'Cannot connect to PostgreSQL.' }
    if ($exists -ne '1') {
        & (Join-Path $Bin 'createdb.exe') -w -h '127.0.0.1' -p $port -U eduflow eduflow
        if ($LASTEXITCODE -ne 0) { throw 'Cannot create the eduflow database.' }
    }
}
finally {
    $env:PGPASSFILE = $previousPassFile
}
