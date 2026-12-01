# QUADE CONNECT - One-Click Launcher (Backend + Frontend)
param(
    [switch]$NoBrowser
)

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"

function Test-PortOpen {
    param([string]$TargetHost, [int]$Port)
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $client.BeginConnect($TargetHost, $Port, $null, $null)
        $connected = $iar.AsyncWaitHandle.WaitOne(350, $false)
        if ($connected) {
            $client.EndConnect($iar)
            return $true
        }
        return $false
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

Write-Host "====================================================" -ForegroundColor Cyan
Write-Host "   QUADE CONNECT - Starting Backend & Frontend      " -ForegroundColor Cyan
Write-Host "====================================================" -ForegroundColor Cyan

# 1. Install dependencies on first run if missing
if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Write-Host "[Setup] Installing frontend packages..." -ForegroundColor Yellow
    Push-Location $frontend
    npm install
    Pop-Location
}

python -c "import fastapi, uvicorn, boto3, alembic" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[Setup] Installing backend packages..." -ForegroundColor Yellow
    pip install -r (Join-Path $backend "requirements.txt")
}

# 2. Apply Alembic database migrations
Write-Host "[1/3] Applying Alembic database migrations..." -ForegroundColor Cyan
Push-Location $backend
python -m alembic upgrade head
Pop-Location

# 3. Start Backend API Server (http://127.0.0.1:8000)
if (Test-PortOpen -TargetHost "127.0.0.1" -Port 8000) {
    Write-Host "[2/3] Backend API is already running on http://127.0.0.1:8000" -ForegroundColor Green
} else {
    Write-Host "[2/3] Launching Backend API Server on http://127.0.0.1:8000..." -ForegroundColor Cyan
    Start-Process powershell -WorkingDirectory $backend -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle = 'QUADE CONNECT - Backend API (8000)'; python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"
}

# 4. Start Frontend Vite Server (http://localhost:3000)
if ((Test-PortOpen -TargetHost "127.0.0.1" -Port 3000) -or (Test-PortOpen -TargetHost "localhost" -Port 3000)) {
    Write-Host "[3/3] Frontend UI is already running on http://localhost:3000" -ForegroundColor Green
} else {
    Write-Host "[3/3] Launching Frontend Vite Dev Server on http://localhost:3000..." -ForegroundColor Cyan
    Start-Process powershell -WorkingDirectory $frontend -ArgumentList "-NoExit", "-Command", "`$Host.UI.RawUI.WindowTitle = 'QUADE CONNECT - Frontend UI (3000)'; npm run dev -- --host 127.0.0.1 --port 3000"
}

# 5. Wait for both Backend (/health) and Frontend (port 3000) to respond
$backendReady = $false
for ($i = 0; $i -lt 50; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" -UseBasicParsing -TimeoutSec 1
        if ($resp.StatusCode -eq 200) {
            $backendReady = $true
            break
        }
    } catch {
        Start-Sleep -Milliseconds 500
    }
}

$frontendReady = $false
for ($i = 0; $i -lt 40; $i++) {
    if ((Test-PortOpen -TargetHost "127.0.0.1" -Port 3000) -or (Test-PortOpen -TargetHost "localhost" -Port 3000)) {
        $frontendReady = $true
        break
    }
    Start-Sleep -Milliseconds 500
}

Write-Host ""
if ($backendReady) {
    Write-Host "Backend API   : ONLINE  -> http://127.0.0.1:8000 (Swagger: http://127.0.0.1:8000/docs)" -ForegroundColor Green
} else {
    Write-Host "Backend API   : STARTING -> Check the Backend PowerShell window" -ForegroundColor Yellow
}

if ($frontendReady) {
    Write-Host "Frontend App  : ONLINE  -> http://localhost:3000" -ForegroundColor Green
} else {
    Write-Host "Frontend App  : STARTING -> Check the Frontend PowerShell window" -ForegroundColor Yellow
}

Write-Host "Admin Portal  : http://localhost:3000/dashboard/admin" -ForegroundColor Cyan
Write-Host "Engineer Work : http://localhost:3000/dashboard/engineer" -ForegroundColor Cyan
Write-Host "Client Portal : http://localhost:3000/dashboard/client" -ForegroundColor Cyan
Write-Host ""

if (-not $NoBrowser) {
    Start-Process "http://localhost:3000/auth/login"
}
