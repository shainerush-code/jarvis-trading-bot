@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv-restored\Scripts\python.exe" (
    echo ERROR: Jarvis restored Python environment not found.
    echo Restore the project Python 3.12 environment before starting Jarvis.
    pause
    exit /b 1
)

".venv-restored\Scripts\python.exe" launcher.py start

echo.
echo Jarvis launcher exited with code %errorlevel%.
pause
