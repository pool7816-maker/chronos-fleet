@echo off
setlocal
cd /d "%~dp0"
py -3.14 -X utf8 "%~dp0setup_chronos.py" --wizard
if errorlevel 1 (
  echo.
  echo Setup did not finish. Read the error above.
  echo Python 3.14 x64: https://www.python.org/downloads/windows/
)
pause
