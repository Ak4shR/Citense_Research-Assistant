@echo off
REM Run the automated test suite.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m pytest -v
pause
