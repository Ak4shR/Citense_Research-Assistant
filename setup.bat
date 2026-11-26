@echo off
REM Double-click to install everything Citense needs (Python packages, models, Ollama + Llama 3).
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
echo.
pause
