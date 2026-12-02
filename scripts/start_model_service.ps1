param([string]$Python = $env:PYTHON)
$ErrorActionPreference = "Stop"
if (-not $Python) { $Python = "python" }
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
& $Python -m uvicorn model_service.main:app --host 127.0.0.1 --port 9000
