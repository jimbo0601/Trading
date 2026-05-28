@echo off
setlocal
cd /d "%~dp0"

echo Stopping TradingAgents services...

for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:":5173 .*LISTENING"') do (
  echo Stopping frontend PID %%p
  taskkill /PID %%p /T /F >nul 2>nul
)

for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:":8000 .*LISTENING"') do (
  echo Stopping backend PID %%p
  taskkill /PID %%p /T /F >nul 2>nul
)

echo.
echo TradingAgents has been stopped.
pause
