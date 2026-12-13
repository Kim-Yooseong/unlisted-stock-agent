@echo off
rem ============================================================
rem  Refresh the saved DART data (snapshot) from the Supabase DB.
rem  Run the collector first so the DB is fresh. Takes under a minute.
rem  Result: data\dart_snapshot.json.gz (old one kept as _prev)
rem  ASCII only on purpose.
rem ============================================================
cd /d "%~dp0"
chcp 65001 >nul
if not exist .venv\Scripts\python.exe (
  echo [ERROR] Run run_local.bat once first.
  pause
  exit /b 1
)
title Snapshot refresh
.venv\Scripts\python -X utf8 -u tools\snapshot_from_db.py > snapshot_log.txt 2>&1
type snapshot_log.txt
pause
