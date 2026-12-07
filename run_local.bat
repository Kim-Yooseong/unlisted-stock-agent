@echo off
rem ============================================================
rem  Run the app on this PC (Korea IP -> DART live works)
rem  Double-click this file. Log: setup_log.txt
rem  ASCII only on purpose (Windows encoding issues).
rem ============================================================
cd /d "%~dp0"
echo [%date% %time%] start > setup_log.txt

if exist .venv\Scripts\python.exe goto install

echo Creating virtual environment (Python 3.14)...
py -V:3.14 -m venv .venv >> setup_log.txt 2>&1
if exist .venv\Scripts\python.exe goto install
echo Python 3.14 failed, trying 3.11...
py -V:3.11 -m venv .venv >> setup_log.txt 2>&1
if exist .venv\Scripts\python.exe goto install
echo [ERROR] Could not create the virtual environment. See setup_log.txt
echo [ERROR] venv failed >> setup_log.txt
pause
exit /b 1

:install
.venv\Scripts\python -m pip --version >> setup_log.txt 2>&1
if not errorlevel 1 goto pipok
echo pip is missing, installing pip...
.venv\Scripts\python -m ensurepip --upgrade >> setup_log.txt 2>&1
:pipok
echo Installing packages (1-3 minutes)...
.venv\Scripts\python -m pip install --disable-pip-version-check -r requirements.txt >> setup_log.txt 2>&1
if not errorlevel 1 goto secrets
echo Install failed with this Python. Retrying with Python 3.11...
echo [WARN] pip failed, retry 3.11 >> setup_log.txt
rmdir /s /q .venv
py -V:3.11 -m venv .venv >> setup_log.txt 2>&1
.venv\Scripts\python -m pip install --disable-pip-version-check -r requirements.txt >> setup_log.txt 2>&1
if errorlevel 1 (
  echo [ERROR] Package install failed. See setup_log.txt
  echo [ERROR] pip failed >> setup_log.txt
  pause
  exit /b 1
)

:secrets
echo [OK] packages installed >> setup_log.txt
if exist .streamlit\secrets.toml goto run
copy .streamlit\secrets.toml.example .streamlit\secrets.toml >nul
echo.
echo ============================================================
echo  Notepad will open. Put your DART key and Gemini key inside
echo  the quotes, press Ctrl+S to save, then close Notepad.
echo ============================================================
notepad .streamlit\secrets.toml

:run
echo [OK] starting app >> setup_log.txt
rem Skip Streamlit's first-run email question
if not exist "%USERPROFILE%\.streamlit" mkdir "%USERPROFILE%\.streamlit"
if not exist "%USERPROFILE%\.streamlit\credentials.toml" (
  echo [general]> "%USERPROFILE%\.streamlit\credentials.toml"
  echo email = "">> "%USERPROFILE%\.streamlit\credentials.toml"
)
echo.
echo Starting the app... the browser will open http://localhost:8501
echo Keep this window open. Press Ctrl+C here to stop the app.
.venv\Scripts\python -m streamlit run app.py --browser.gatherUsageStats false --server.headless false
pause
