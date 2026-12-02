param([string]$Python = $env:PYTHON)
$ErrorActionPreference = "Stop"
if (-not $Python) { $Python = "python" }
$root = Split-Path $PSScriptRoot -Parent
Set-Location (Join-Path $root "backend")
& $Python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
