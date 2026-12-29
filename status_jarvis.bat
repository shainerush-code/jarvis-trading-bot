@echo off
setlocal
cd /d "%~dp0"
if exist ".venv-restored\Scripts\python.exe" (
  ".venv-restored\Scripts\python.exe" launcher.py status
  goto done
)
where py >nul 2>nul
if not errorlevel 1 (
  py -3.12 launcher.py status
  goto done
)
where python >nul 2>nul
if not errorlevel 1 (
  python launcher.py status
  goto done
)
if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" (
  "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" launcher.py status
  goto done
)
echo Python 3.12 was not found.
:done
pause
