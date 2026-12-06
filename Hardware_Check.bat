@echo off
rem Guided hardware check after soldering. Close the attendance application first.
rem Add --console to see the same stages in this window instead.
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
  echo The Python environment is missing. See README.md, section "Installation".
  pause
  exit /b 1
)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0Desktop_App\tools\bringup.py" %*
