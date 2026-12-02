param(
    [string]$Python = "",
    [int]$DatabasePort = 33329,
    [switch]$Verify
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not $Python) {
    $localPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    $Python = if (Test-Path $localPython) { $localPython } else { "py" }
}
$mysql = Get-ChildItem "$env:ProgramFiles\MySQL" -Recurse -Filter mysqld.exe |
    Select-Object -First 1
if (-not $mysql) { throw "Install MySQL Server before starting OROS." }
$demoArgs = @("part-3/run_demo.py", $mysql.FullName, "$DatabasePort")
if ($Verify) { $demoArgs += "--verify" }
& $Python @demoArgs
exit $LASTEXITCODE
