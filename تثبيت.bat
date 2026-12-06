@echo off
rem One-click setup on a new computer: Python environment, libraries, shortcuts.
rem Needs Python 3.14 from python.org and an internet connection the first time.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Desktop_App\install.ps1"
pause
