@echo off
REM Double-click to start Citense in your browser.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Citense is not installed yet. Run setup.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m streamlit run app\Home.py
pause
