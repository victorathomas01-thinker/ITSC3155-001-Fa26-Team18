param(
    [string]$Python = "",
    [int]$DatabasePort = 33318
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$mysql = Get-ChildItem "$env:ProgramFiles\MySQL" -Recurse -Filter mysqld.exe |
    Select-Object -First 1
if (-not $mysql) { throw "Install MySQL Server before starting OROS." }
if (-not $Python) {
    $localPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    $Python = if (Test-Path $localPython) { $localPython } else { "py" }
}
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
    @'
import os
import time

import pymysql

for attempt in range(15):
    try:
        db = pymysql.connect(host="127.0.0.1", port=int(os.environ["OROS_DB_PORT"]),
                             user="root", connect_timeout=1)
        break
    except pymysql.MySQLError:
        if attempt == 14:
            raise
        time.sleep(1)
with db:
    with db.cursor() as cursor:
        cursor.execute("CREATE DATABASE IF NOT EXISTS oros_demo")
'@ | & $pythonExe -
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
    $menu = Invoke-RestMethod http://127.0.0.1:8000/menu/
    if ($menu.Count -eq 0) {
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
