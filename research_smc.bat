@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv-restored\Scripts\python.exe" (
  echo Jarvis restored Python runtime is missing.
  exit /b 1
)
".venv-restored\Scripts\python.exe" -B "research_smc.py" %*
exit /b %errorlevel%
