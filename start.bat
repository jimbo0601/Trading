@echo off
setlocal
cd /d "%~dp0"

if not exist ".codex-run" mkdir ".codex-run"

netstat -ano | findstr /R /C:":8000 .*LISTENING" >nul
if errorlevel 1 (
  echo Starting backend...
  start "TradingAgents Backend" /min "%~dp0scripts\run-backend.bat"
) else (
  echo Backend already running: http://127.0.0.1:8000
)

netstat -ano | findstr /R /C:":5173 .*LISTENING" >nul
if errorlevel 1 (
  echo Starting frontend...
  start "TradingAgents Frontend" /min "%~dp0scripts\run-frontend.bat"
) else (
  echo Frontend already running: http://127.0.0.1:5173
)

echo.
echo Waiting for services...
timeout /t 5 /nobreak >nul
echo.
echo Open: http://127.0.0.1:5173
echo Backend health: http://127.0.0.1:8000/healthz
pause
