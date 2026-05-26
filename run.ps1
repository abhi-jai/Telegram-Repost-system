$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Creating virtual environment..."
    py -3 -m venv .venv
}

Write-Host "Installing dependencies..."
& $venvPython -m pip install -q -r requirements.txt

Write-Host "Starting dashboard at http://127.0.0.1:8000"
& $venvPython app.py
