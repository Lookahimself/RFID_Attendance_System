@echo off
rem Starts the attendance system. Add --demo to try it without hardware.
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
  echo The Python environment is missing. See README.md, section "Installation".
  pause
  exit /b 1
)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0Desktop_App\main.py" %*
