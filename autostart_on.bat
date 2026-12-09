@echo off
rem ============================================================
rem  Start the collector automatically when you sign in to Windows.
rem  Double-click once. To undo, double-click autostart_off.bat
rem  ASCII only on purpose.
rem ============================================================
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo [ERROR] Run run_local.bat once first.
  pause
  exit /b 1
)
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "LAUNCHER=%STARTUP%\unlisted_stock_collector.bat"
echo @echo off> "%LAUNCHER%"
echo rem Waits 60s for the network, then starts the collector minimized.>> "%LAUNCHER%"
echo timeout /t 60 /nobreak ^>nul>> "%LAUNCHER%"
echo start "Collector" /min "%~dp0run_collector.bat">> "%LAUNCHER%"
if exist "%LAUNCHER%" (
  echo [OK] Auto-start is ON.
  echo      From the next sign-in, the collector starts by itself
  echo      about 1 minute later, minimized on the taskbar.
  echo      File: %LAUNCHER%
) else (
  echo [ERROR] Could not create the startup file.
)
pause
