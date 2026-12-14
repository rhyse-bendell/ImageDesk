@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call setup.bat --quiet
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m imagedesk
pause
