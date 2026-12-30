# Sets up the local GPU STT + TTS audio worker using Python 3.11 directly (never edits system PATH).
$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

if (-not (Test-Path ".venv")) {
    Write-Host "Creating Python 3.11 virtual environment..." -ForegroundColor Cyan
    & py -3.11 -m venv .venv
}

Write-Host "Upgrading pip and installing dependencies..." -ForegroundColor Cyan
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

if (-not (Test-Path "models")) {
    New-Item -ItemType Directory -Path "models" | Out-Null
}

Write-Host "Downloading Piper English voice (en_US-lessac-medium)..." -ForegroundColor Cyan
& .\.venv\Scripts\python.exe -m piper.download_voices --download-dir models en_US-lessac-medium

Write-Host "audio-worker setup complete! Start with: .\.venv\Scripts\python.exe server.py" -ForegroundColor Green
