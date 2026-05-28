$ErrorActionPreference = "Continue"

$Root = Split-Path -Parent $PSScriptRoot
$RunDir = Join-Path $Root ".codex-run"
$BackendPidFile = Join-Path $RunDir "backend.pid"
$FrontendPidFile = Join-Path $RunDir "frontend.pid"

function Stop-ProcessByPidFile {
    param(
        [string]$Name,
        [string]$PidFile
    )

    if (!(Test-Path $PidFile)) {
        return
    }

    $pidText = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    $processId = 0
    if (![int]::TryParse($pidText, [ref]$processId)) {
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
        return
    }

    $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
    if ($process) {
        Write-Host "Stopping $Name PID $processId..."
        & taskkill.exe /PID $processId /T /F | Out-Null
    }

    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

function Stop-ProcessByPort {
    param(
        [string]$Name,
        [int]$Port
    )

    $connections = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    foreach ($connection in $connections) {
        if ($connection.OwningProcess -and $connection.OwningProcess -ne 0) {
            Write-Host "Stopping $Name on port $Port, PID $($connection.OwningProcess)..."
            & taskkill.exe /PID $connection.OwningProcess /T /F | Out-Null
        }
    }
}

Stop-ProcessByPidFile -Name "frontend" -PidFile $FrontendPidFile
Stop-ProcessByPidFile -Name "backend" -PidFile $BackendPidFile

Stop-ProcessByPort -Name "frontend" -Port 5173
Stop-ProcessByPort -Name "backend" -Port 8000

Write-Host ""
Write-Host "TradingAgents has been stopped."
