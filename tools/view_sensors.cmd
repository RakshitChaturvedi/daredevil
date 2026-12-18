@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" sensor_view.py %*
) else (
    python sensor_view.py %*
    if errorlevel 1 pause
)
