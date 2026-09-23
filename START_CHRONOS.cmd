@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0venv\Scripts\python.exe" (
  echo Run SETUP_CHRONOS.cmd first.
  pause
  exit /b 1
)
"%~dp0venv\Scripts\python.exe" -X utf8 -m streamlit run "%~dp0app.py"
if errorlevel 1 pause
