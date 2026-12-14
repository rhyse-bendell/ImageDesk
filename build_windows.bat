@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call setup.bat --quiet
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements-build.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --onedir --name ImageDesk --collect-all pillow_heif launcher.py
if errorlevel 1 goto fail
echo Build complete: dist\ImageDesk\ImageDesk.exe
pause
exit /b 0
:fail
echo Build failed. See the messages above.
pause
exit /b 1
