@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Creating the project Python environment...
  py -3 -c "import sys" >nul 2>nul
  if not errorlevel 1 (
    py -3 -m venv .venv
  ) else (
    python -c "import sys" >nul 2>nul
    if errorlevel 1 (
      echo Install Python 3.12 with Python on PATH or the Windows Python launcher.
      pause
      exit /b 1
    )
    python -m venv .venv
  )
  if errorlevel 1 (
    echo Virtual environment creation failed. Check Python and write access to this folder.
    pause
    exit /b 1
  )
)
if not exist ".venv\Scripts\python.exe" (
  echo Install Python 3.12 and run setup.bat in this directory first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" launcher.py setup
if errorlevel 1 (
  echo Check the message above and START_HERE.md.
  pause
  exit /b 1
)
echo Setup verified. Start the application with run.bat.
exit /b 0
