@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -B connect_phone.py
) else (
    python -B connect_phone.py
)
if errorlevel 1 pause
