@echo off
setlocal
title Claude Token Meter
cd /d "%~dp0"
set "PY="
for %%P in ("py -3" "python" "python3") do if not defined PY %%~P -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>&1 && set "PY=%%~P"
if not defined PY (
  echo Python 3.8 or newer was not found.
  echo.
  echo 1. Install it from https://www.python.org/downloads/
  echo    and tick "Add python.exe to PATH" in the installer.
  echo 2. Then open this file again.
  echo.
  pause
  exit /b 1
)
%PY% autostart.py off
pause
