@echo off
setlocal
cd /d "%~dp0\.."
if not exist .venv\Scripts\python.exe (
  echo Environment not found. Run scripts\setup_windows.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
python run.py
