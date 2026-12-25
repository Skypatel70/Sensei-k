@echo off
rem Starts the kata fight. The first run gets what it needs (a few minutes).
setlocal
cd /d "%~dp0"
set "APP=%~dp0..\app"
if not exist "%APP%\requirements.txt" (
  echo The Learn mode folder "app" must be next to this folder.
  goto :failed
)
if not exist "%APP%\.venv\ready" (
  echo Setting up, please wait...
  py -3.11 -m venv "%APP%\.venv" || python -m venv "%APP%\.venv" || goto :failed
  "%APP%\.venv\Scripts\python.exe" -m pip install -r "%APP%\requirements.txt" || goto :failed
  echo ok> "%APP%\.venv\ready"
)
if not exist "engine\godot.exe" (
  echo Getting the free Godot 3D engine, about 80 MB...
  powershell -NoProfile -ExecutionPolicy Bypass -File get_engine.ps1 || goto :failed
)
"%APP%\.venv\Scripts\python.exe" -m sensei_fight %*
if errorlevel 1 goto :failed
exit /b 0
:failed
echo.
echo Something went wrong. Copy the text above and send it to Claude.
pause
exit /b 1
