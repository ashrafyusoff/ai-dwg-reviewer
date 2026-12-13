# Local AI Mechanical Drawing Reviewer — Windows Startup Script
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  AI Mechanical Drawing Reviewer (Local Windows Edition)" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host ""

$BackendPy = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $BackendPy)) {
    Write-Host "ERROR: Backend virtual environment not found at $BackendPy" -ForegroundColor Red
    Write-Host "See README.md for setup instructions." -ForegroundColor Yellow
    exit 1
}

Write-Host "[1/2] Starting FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
$Backend = Start-Process -FilePath $BackendPy `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory (Join-Path $Root "backend") `
    -PassThru

Write-Host "[2/2] Starting React frontend on http://127.0.0.1:5173 ..." -ForegroundColor Green
$Frontend = Start-Process -FilePath "npm.cmd" `
    -ArgumentList "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173" `
    -WorkingDirectory (Join-Path $Root "frontend") `
    -PassThru

Start-Sleep -Seconds 3
Start-Process "http://127.0.0.1:5173"

Write-Host ""
Write-Host "Application running at: http://127.0.0.1:5173" -ForegroundColor Cyan
Write-Host "Backend API docs at:    http://127.0.0.1:8000/docs" -ForegroundColor Cyan
Write-Host "Press Ctrl+C or close both server windows to stop." -ForegroundColor Gray
Write-Host ""

try {
    Wait-Process -Id $Backend.Id, $Frontend.Id
} finally {
    if (-not $Backend.HasExited) { Stop-Process -Id $Backend.Id -Force -ErrorAction SilentlyContinue }
    if (-not $Frontend.HasExited) { Stop-Process -Id $Frontend.Id -Force -ErrorAction SilentlyContinue }
}
