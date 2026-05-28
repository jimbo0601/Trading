$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$RunDir = Join-Path $Root ".codex-run"
$BackendRunner = Join-Path $PSScriptRoot "run-backend.bat"
$FrontendRunner = Join-Path $PSScriptRoot "run-frontend.bat"

New-Item -ItemType Directory -Path $RunDir -Force | Out-Null

function Test-PortListening {
    param([int]$Port)
    $connection = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return $null -ne $connection
}

function Start-Runner {
    param(
        [string]$Title,
        [string]$Runner
    )

    $cmd = "start `"$Title`" /min `"$Runner`""
    & cmd.exe /d /c $cmd
}

if (Test-PortListening -Port 8000) {
    Write-Host "Backend already running: http://127.0.0.1:8000"
} else {
    Write-Host "Starting backend..."
    Start-Runner -Title "TradingAgents Backend" -Runner $BackendRunner
}

if (Test-PortListening -Port 5173) {
    Write-Host "Frontend already running: http://127.0.0.1:5173"
} else {
    Write-Host "Starting frontend..."
    Start-Runner -Title "TradingAgents Frontend" -Runner $FrontendRunner
}

Write-Host ""
Write-Host "Open: http://127.0.0.1:5173"
