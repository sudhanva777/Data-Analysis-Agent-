@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Install Python 3.12 and run setup.bat in this directory first.
  pause
  exit /b 1
)
echo Checking local configuration, PostgreSQL and ports before starting...
".venv\Scripts\python.exe" launcher.py start
if errorlevel 1 (
  echo Check the message above and START_HERE.md.
  pause
  exit /b 1
)
exit /b 0
