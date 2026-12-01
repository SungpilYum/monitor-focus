@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
    echo Monitor Focus is not installed in this folder yet.
    echo Follow the installation steps in README.md, then try again.
    pause
    exit /b 1
)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0monitor_focus.py"
exit /b 0
