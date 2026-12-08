@echo off
rem ============================================================
rem  Collector: DART (Korea) -> Supabase DB
rem  Double-click to start. Keep this window open.
rem  Closing the window stops collecting (the website keeps the last data).
rem  Log: collector_log.txt   ASCII only on purpose.
rem ============================================================
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo [ERROR] Run run_local.bat once first to install Python packages.
  pause
  exit /b 1
)
if not exist .streamlit\secrets.toml (
  echo [ERROR] .streamlit\secrets.toml not found. Run run_local.bat once first.
  pause
  exit /b 1
)
title Collector - DART to Supabase (keep open)
echo Starting the collector... (Ctrl+C or close this window to stop)
.venv\Scripts\python -X utf8 -u collector.py %* 2> collector_error.txt
if errorlevel 1 (
  echo.
  echo [ERROR] The collector stopped. Details are in collector_error.txt
  type collector_error.txt
)
pause
