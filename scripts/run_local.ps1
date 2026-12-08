$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root

Write-Host "[1/2] Building React Operator Console..."
Push-Location frontend
if (-not (Test-Path "node_modules")) { npm install }
npm run build
Pop-Location

Write-Host "[2/2] Starting SimCloud Platform on http://127.0.0.1:8000 ..."
Push-Location backend
$Py = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }
& $Py -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Pop-Location
Pop-Location
