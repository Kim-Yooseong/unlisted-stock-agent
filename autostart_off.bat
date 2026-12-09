@echo off
rem  Turn off collector auto-start. ASCII only on purpose.
set "LAUNCHER=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\unlisted_stock_collector.bat"
if exist "%LAUNCHER%" (
  del "%LAUNCHER%"
  echo [OK] Auto-start is OFF.
) else (
  echo Auto-start was already OFF.
)
pause
