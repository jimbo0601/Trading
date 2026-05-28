@echo off
cd /d "%~dp0.."
if not exist ".codex-run" mkdir ".codex-run"
".venv\Scripts\python.exe" -m uvicorn api.main:app --host 127.0.0.1 --port 8000 >> ".codex-run\backend.out.log" 2>> ".codex-run\backend.err.log"
