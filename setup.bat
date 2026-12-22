@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>nul
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
)
if not exist ".venv\Scripts\python.exe" goto failed
".venv\Scripts\python.exe" -m pip install -e . || goto failed
".venv\Scripts\python.exe" -m steam_saver --check || echo Media tools can be downloaded on first launch.
echo Ready. Launch with run.bat
exit /b 0
:failed
echo Setup failed. Check Python 3.11 or later and the FFmpeg requirements in README.md.
pause
exit /b 1
