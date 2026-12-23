@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Install Python 3.12 and run setup.bat in this directory first.
  pause
  exit /b 1
)
echo Checking the processes recorded by this copy of run.bat...
".venv\Scripts\python.exe" launcher.py stop
if errorlevel 1 (
  echo Check the message above and START_HERE.md.
  pause
  exit /b 1
)
exit /b 0
