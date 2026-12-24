# ==============================================================================
# AIAuto Hire - One-Click Local Setup & Run Script (Windows PowerShell)
# Run in VS Code terminal with:  powershell -ExecutionPolicy Bypass -File .\start.ps1
# ==============================================================================

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "`n=== AIAuto Hire Setup & Launcher ===" -ForegroundColor Cyan

# 1. Move .env.example -> .env if .env does not exist yet
if (-not (Test-Path ".env")) {
    if (Test-Path ".env.example") {
        Write-Host "[1/5] Moving .env.example -> .env (so secrets are protected by .gitignore)..." -ForegroundColor Yellow
        Move-Item ".env.example" ".env"
    } else {
        Write-Host "ERROR: Neither .env nor .env.example found." -ForegroundColor Red
        exit 1
    }
} else {
    Write-Host "[1/5] .env file found." -ForegroundColor Green
}

# 2. Replace placeholder EMAIL_FROM / EMAIL_TO if still unchanged
$envContent = Get-Content ".env" -Raw
if ($envContent -match "EMAIL_FROM=AIAuto Hire <your-email@gmail\.com>") {
    $envContent = $envContent -replace "EMAIL_FROM=AIAuto Hire <your-email@gmail\.com>", "EMAIL_FROM=AIAuto Hire <prasannalakshmi92455@gmail.com>"
    Write-Host "[2/5] Updated EMAIL_FROM in .env." -ForegroundColor Green
}
if ($envContent -match "EMAIL_TO=recipient@gmail\.com") {
    $envContent = $envContent -replace "EMAIL_TO=recipient@gmail\.com", "EMAIL_TO=prasannalakshmi92455@gmail.com"
    Write-Host "[2/5] Updated EMAIL_TO in .env." -ForegroundColor Green
}
Set-Content ".env" -Value $envContent -NoNewline

# 3. Create virtual environment & install packages
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "[3/5] Creating Python virtual environment (.venv)..." -ForegroundColor Yellow
    python -m venv .venv
} else {
    Write-Host "[3/5] Virtual environment (.venv) already exists." -ForegroundColor Green
}

Write-Host "[3/5] Installing Python dependencies..." -ForegroundColor Yellow
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip -q
& ".\.venv\Scripts\python.exe" -m pip install -r backend/requirements.txt -r worker/requirements.txt -r scheduler/requirements.txt -q

# 4. Check TELEGRAM_STRING_SESSION
$envLines = Get-Content ".env"
$sessionLine = $envLines | Where-Object { $_ -match "^TELEGRAM_STRING_SESSION=(.*)$" } | Select-Object -First 1
$sessionVal = ""
if ($sessionLine -match "^TELEGRAM_STRING_SESSION=(.*)$") {
    $sessionVal = $matches[1].Trim()
}

if (-not $sessionVal) {
    Write-Host "`n[4/5] TELEGRAM_STRING_SESSION is empty." -ForegroundColor Yellow
    Write-Host "Running one-time Telegram login helper now..." -ForegroundColor Yellow
    Write-Host "Enter your phone number (with +91...) and the OTP code Telegram sends you.`n" -ForegroundColor Cyan
    & ".\.venv\Scripts\python.exe" worker/generate_session.py
    Write-Host "`nCopy the printed TELEGRAM_STRING_SESSION into your .env file, save it, then run this script again:" -ForegroundColor Yellow
    Write-Host "  powershell -ExecutionPolicy Bypass -File .\start.ps1`n" -ForegroundColor Cyan
    exit 0
} else {
    Write-Host "[4/5] TELEGRAM_STRING_SESSION is set." -ForegroundColor Green
}

# 5. Launch Backend API, Telegram Worker, and 8:00 PM IST Scheduler in separate windows
Write-Host "[5/5] Starting Backend API, Telegram Worker, and 8:00 PM IST Scheduler..." -ForegroundColor Cyan

Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$PSScriptRoot'; .\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$PSScriptRoot'; .\.venv\Scripts\python.exe worker/telegram_worker.py"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$PSScriptRoot'; .\.venv\Scripts\python.exe scheduler/daily_scheduler.py"

Write-Host "`nAll 3 services started in separate PowerShell windows!" -ForegroundColor Green
Write-Host "  - Backend API Docs : http://localhost:8000/docs" -ForegroundColor White
Write-Host "  - Chrome Extension : Load the 'extension/' folder in chrome://extensions" -ForegroundColor White
Write-Host "  - Daily Email Time : 8:00 PM IST (Asia/Kolkata)" -ForegroundColor White
