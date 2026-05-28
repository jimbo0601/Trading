@echo off
cd /d "%~dp0..\frontend"
if not exist "..\.codex-run" mkdir "..\.codex-run"
npm.cmd run dev -- --host 127.0.0.1 >> "..\.codex-run\frontend.out.log" 2>> "..\.codex-run\frontend.err.log"
