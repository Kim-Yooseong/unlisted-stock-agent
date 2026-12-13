@echo off
rem ============================================================
rem  Agent mode test (8 questions)
rem  Uses the Gemini key in .streamlit\secrets.toml. Takes about 10 minutes.
rem  Results: docs\agent_report.md and data\eval\eval_results.json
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
title Agent test - please wait about 5 minutes
.venv\Scripts\python -X utf8 -u tools\eval_agent.py %* > agent_log.txt 2>&1
type agent_log.txt
echo.
echo [DONE] Results: docs\agent_report.md
pause
