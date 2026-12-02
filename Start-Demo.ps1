param(
    [string]$Python = "py",
    [int]$DatabasePort = 33318
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$mysql = Get-ChildItem "$env:ProgramFiles\MySQL" -Recurse -Filter mysqld.exe |
    Select-Object -First 1
if (-not $mysql) { throw "Install MySQL Server before starting OROS." }
$pythonExe = (Get-Command $Python).Source
$data = Join-Path $PSScriptRoot ".oros-demo-db"
$firstRun = -not (Test-Path (Join-Path $data "mysql"))
if ($firstRun) {
    & $mysql.FullName --no-defaults --initialize-insecure "--datadir=$data" --console
    if ($LASTEXITCODE) { throw "MySQL demo initialization failed." }
}

$env:OROS_DB_HOST = "127.0.0.1"
$env:OROS_DB_PORT = "$DatabasePort"
$env:OROS_DB_NAME = "oros_demo"
$env:OROS_DB_USER = "root"
$env:OROS_DB_PASSWORD = ""

$mysqlArgs = @("--no-defaults", ('--datadir="{0}"' -f $data), "--port=$DatabasePort",
    "--bind-address=127.0.0.1", "--mysqlx=OFF")
$server = Start-Process $mysql.FullName -ArgumentList $mysqlArgs -WindowStyle Hidden -PassThru
$api = $null
try {
    & $pythonExe -c "import time, pymysql; exec('for attempt in range(30):\n try:\n  db=pymysql.connect(host=\'127.0.0.1\',port=$DatabasePort,user=\'root\',connect_timeout=1)\n  break\n except pymysql.MySQLError:\n  if attempt == 29: raise\n  time.sleep(1)'); db.cursor().execute('CREATE DATABASE IF NOT EXISTS oros_demo'); db.close()"
    if ($LASTEXITCODE) { throw "Could not connect to the local demo database." }
    $api = Start-Process $pythonExe -ArgumentList @("-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", "8000") -WindowStyle Hidden -PassThru
    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        if ($api.HasExited) { throw "The API exited during startup." }
        try {
            $null = Invoke-WebRequest http://127.0.0.1:8000/openapi.json -TimeoutSec 1
            $ready = $true
            break
        } catch { Start-Sleep -Seconds 1 }
    }
    if (-not $ready) { throw "Swagger did not respond." }
    if ($firstRun) {
        & $pythonExe part-3/seed_demo.py
        if ($LASTEXITCODE) { throw "Demo seed failed." }
    }
    Write-Host "Open http://127.0.0.1:8000/docs. Press Enter here to stop the demo."
    $null = Read-Host
} finally {
    if ($api -and -not $api.HasExited) { Stop-Process -Id $api.Id }
    $admin = Join-Path $mysql.DirectoryName "mysqladmin.exe"
    if (-not $server.HasExited) {
        & $admin --protocol=TCP -h 127.0.0.1 -P $DatabasePort -u root shutdown
    }
}
