@echo off
rem ============================================================
rem  AI accuracy evaluation (30 questions, ours vs plain Gemini)
rem  Uses the Gemini key in .streamlit\secrets.toml. Takes about 10 minutes.
rem  Results: docs\eval_report.md and data\eval\eval_results.json
rem  ASCII only on purpose.
rem ============================================================
cd /d "%~dp0"
rem Show Korean (UTF-8) text correctly in this window
chcp 65001 >nul
if not exist .venv\Scripts\python.exe (
  echo [ERROR] Run run_local.bat once first.
  pause
  exit /b 1
)
title AI evaluation - please wait about 10 minutes
.venv\Scripts\python -X utf8 -u tools\eval_ai.py %* > eval_log.txt 2>&1
type eval_log.txt
echo.
echo [DONE] Results: docs\eval_report.md
pause
