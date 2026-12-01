$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot

Write-Host ""
Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host "  InvoiceFlow AI - AP Automation Demo" -ForegroundColor Cyan
Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host ""

# 1. Ensure backend virtual environment exists
$venv = "$Root\backend\.venv\Scripts\python.exe"

if (-not (Test-Path $venv)) {
    Write-Host "[setup] Creating backend Python virtual environment..." -ForegroundColor Yellow

    py -3.13 -m venv "$Root\backend\.venv"

    & "$Root\backend\.venv\Scripts\python.exe" -m pip install --upgrade pip

    & "$Root\backend\.venv\Scripts\pip.exe" install -r "$Root\backend\requirements.txt"

    Write-Host "[setup] Backend dependencies installed." -ForegroundColor Green
}

# 2. Ensure frontend is built
$dist = "$Root\frontend\dist\index.html"

if (-not (Test-Path $dist)) {
    Write-Host "[setup] Building frontend..." -ForegroundColor Yellow

    Push-Location "$Root\frontend"

    try {
        npm install

        if ($LASTEXITCODE -ne 0) {
            throw "npm install failed"
        }

        npm run build

        if ($LASTEXITCODE -ne 0) {
            throw "Frontend build failed"
        }
    }
    finally {
        Pop-Location
    }

    Write-Host "[setup] Frontend built." -ForegroundColor Green
}

# 3. Copy .env if missing
$envFile = "$Root\backend\.env"

if (-not (Test-Path $envFile)) {
    Copy-Item "$Root\backend\.env.example" $envFile

    Write-Host "[setup] Copied .env.example to .env. Add your LLM API keys." -ForegroundColor Yellow
}

# 4. Start backend in background
Write-Host "[start] Launching FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan

$backendJob = Start-Job -ScriptBlock {
    param($root)

    $env:PYTHONPATH = "$root\backend"

    Set-Location "$root\backend"

    & ".\.venv\Scripts\uvicorn.exe" app.main:app --host 127.0.0.1 --port 8000 --log-level info
} -ArgumentList $Root

# 5. Wait for backend health check
Write-Host "[wait] Waiting for backend..." -ForegroundColor Yellow

$tries = 0
$ok = $false

do {
    Start-Sleep -Seconds 1
    $tries++

    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
        $ok = $true
    }
    catch {
        $ok = $false
    }

} while (-not $ok -and $tries -lt 20)

if (-not $ok) {
    Write-Host "[error] Backend did not start within 20 seconds." -ForegroundColor Red

    Receive-Job $backendJob

    Stop-Job $backendJob -ErrorAction SilentlyContinue
    Remove-Job $backendJob -Force -ErrorAction SilentlyContinue

    exit 1
}

Write-Host "[ready] Backend healthy - $($resp.app_name) ($($resp.environment))" -ForegroundColor Green

Write-Host ""
Write-Host "  API Docs : http://127.0.0.1:8000/docs" -ForegroundColor White
Write-Host "  App UI   : http://127.0.0.1:8000" -ForegroundColor White
Write-Host ""
Write-Host "Press Ctrl+C to stop the server." -ForegroundColor DarkGray
Write-Host ""

# 6. Keep running until user presses Ctrl+C
try {
    Wait-Job $backendJob
}
finally {
    Stop-Job $backendJob -ErrorAction SilentlyContinue
    Remove-Job $backendJob -Force -ErrorAction SilentlyContinue

    Write-Host ""
    Write-Host "[stop] Server shut down." -ForegroundColor Yellow
    Write-Host ""
}