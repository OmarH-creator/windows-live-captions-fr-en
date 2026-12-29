@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Follow the setup steps in README.md first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" panel.py
if errorlevel 1 pause
