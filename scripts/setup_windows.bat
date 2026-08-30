@echo off
setlocal EnableExtensions
cd /d "%~dp0\.."

set "PYTHON_EXE="
set "PYTHON_ARGS="

if defined PYTHON_BIN goto :use_python_bin

for %%V in (3.13 3.12 3.11 3.10) do (
  py -%%V -c "import sys; raise SystemExit(0 if sys.version_info[:2] in ((3, 10), (3, 11), (3, 12), (3, 13)) else 1)" >nul 2>&1
  if not errorlevel 1 (
    set "PYTHON_EXE=py"
    set "PYTHON_ARGS=-%%V"
    goto :python_found
  )
)

python -c "import sys; raise SystemExit(0 if sys.version_info[:2] in ((3, 10), (3, 11), (3, 12), (3, 13)) else 1)" >nul 2>&1
if not errorlevel 1 (
  set "PYTHON_EXE=python"
  goto :python_found
)

echo No supported Python was found.
echo Install Python 3.10, 3.11, 3.12, or 3.13 and run this script again.
pause
exit /b 1

:use_python_bin
set "PYTHON_EXE=%PYTHON_BIN%"
"%PYTHON_EXE%" -c "import sys; raise SystemExit(0 if sys.version_info[:2] in ((3, 10), (3, 11), (3, 12), (3, 13)) else 1)" >nul 2>&1
if errorlevel 1 (
  echo Unsupported PYTHON_BIN: %PYTHON_BIN%
  echo This project supports Python 3.10 through 3.13 only.
  pause
  exit /b 1
)

:python_found
echo [1/4] Selected Python:
"%PYTHON_EXE%" %PYTHON_ARGS% --version

if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info[:2] in ((3, 10), (3, 11), (3, 12), (3, 13)) else 1)" >nul 2>&1
  if errorlevel 1 (
    echo Existing .venv uses an unsupported Python version. Rebuilding it...
    rmdir /s /q ".venv"
    if exist ".venv\" goto :venv_remove_failed
  )
) else (
  if exist ".venv\" (
    echo Existing .venv is incomplete. Rebuilding it...
    rmdir /s /q ".venv"
    if exist ".venv\" goto :venv_remove_failed
  )
)

if not exist ".venv\Scripts\python.exe" (
  "%PYTHON_EXE%" %PYTHON_ARGS% -m venv .venv
  if errorlevel 1 goto :failed
)

echo [2/4] Updating pip and installing desktop dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :failed
echo [3/4] Installing live data-source dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements-live.txt
if errorlevel 1 goto :failed
echo [4/4] Validating configuration...
".venv\Scripts\python.exe" scripts\check_config.py
if errorlevel 1 goto :failed
echo Installation completed. Run scripts\run_windows.bat.
pause
exit /b 0

:venv_remove_failed
echo Could not remove the incompatible .venv. Close programs using it and retry.
pause
exit /b 1

:failed
echo Installation failed. Review the error above and retry.
pause
exit /b 1
