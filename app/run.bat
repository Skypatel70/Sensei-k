@echo off
rem Starts Learn mode. The first run installs what it needs (a few minutes).
cd /d "%~dp0"
if not exist ".venv\ready" (
  echo Setting up, please wait...
  py -3.11 -m venv .venv || python -m venv .venv || goto :failed
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :failed
  echo ok> ".venv\ready"
)
".venv\Scripts\python.exe" -m sensei_k %*
if errorlevel 1 goto :failed
exit /b 0
:failed
echo.
echo Something went wrong. Copy the text above and send it to Claude.
pause
exit /b 1
