#!/usr/bin/env pwsh
# InvoiceFlow AI — Development mode (hot-reload backend + Vite HMR frontend)
# Two windows open side by side. Run this from the project root.
# Usage: .\start-dev.ps1

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot

Write-Host ""
Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host "  InvoiceFlow AI — Development Mode" -ForegroundColor Cyan
Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host ""

$venv = "$Root\backend\.venv\Scripts\python.exe"
if (-not (Test-Path $venv)) {
    Write-Host "[setup] Installing backend..." -ForegroundColor Yellow
    py -3.13 -m venv "$Root\backend\.venv"
    & "$Root\backend\.venv\Scripts\pip.exe" install -q -r "$Root\backend\requirements.txt"
}

$nodeModules = "$Root\frontend\node_modules"
if (-not (Test-Path $nodeModules)) {
    Write-Host "[setup] Installing frontend..." -ForegroundColor Yellow
    Push-Location "$Root\frontend"; npm install --silent; Pop-Location
}

$envFile = "$Root\backend\.env"
if (-not (Test-Path $envFile)) {
    Copy-Item "$Root\backend\.env.example" $envFile
    Write-Host "[setup] Copied .env.example → .env" -ForegroundColor Yellow
}

Write-Host "[dev] Starting backend (port 8000) ..." -ForegroundColor Cyan
$backendJob = Start-Job -ScriptBlock {
    param($root)
    $env:PYTHONPATH = "$root\backend"
    Set-Location "$root\backend"
    & ".\.venv\Scripts\uvicorn.exe" app.main:app --host 127.0.0.1 --port 8000 --reload --log-level info
} -ArgumentList $Root

Write-Host "[dev] Starting frontend (port 5173) ..." -ForegroundColor Cyan
$frontendJob = Start-Job -ScriptBlock {
    param($root)
    Set-Location "$root\frontend"
    npm run dev -- --host 127.0.0.1
} -ArgumentList $Root

Write-Host ""
Write-Host "  Backend API  : http://127.0.0.1:8000" -ForegroundColor White
Write-Host "  API Docs     : http://127.0.0.1:8000/docs" -ForegroundColor White
Write-Host "  Frontend UI  : http://127.0.0.1:5173" -ForegroundColor White
Write-Host ""
Write-Host "Press Ctrl+C to stop both servers." -ForegroundColor DarkGray
Write-Host ""

try {
    while ($true) {
        $bLogs = Receive-Job $backendJob -ErrorAction SilentlyContinue
        $fLogs = Receive-Job $frontendJob -ErrorAction SilentlyContinue
        if ($bLogs) { Write-Host $bLogs -ForegroundColor DarkGray }
        if ($fLogs) { Write-Host $fLogs -ForegroundColor DarkGray }
        Start-Sleep -Seconds 1
    }
} finally {
    Stop-Job $backendJob, $frontendJob -ErrorAction SilentlyContinue
    Remove-Job $backendJob, $frontendJob -Force -ErrorAction SilentlyContinue
    Write-Host "[stop] Both servers shut down." -ForegroundColor Yellow
}
