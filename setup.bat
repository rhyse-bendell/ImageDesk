@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>&1
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
echo Setup complete. Double-click Launch_ImageDesk.bat to open the application.
if /i not "%~1"=="--quiet" pause
exit /b 0
:fail
echo Setup failed. Install Python 3.11 or 3.12 (64-bit) from python.org and run this file again.
pause
exit /b 1
