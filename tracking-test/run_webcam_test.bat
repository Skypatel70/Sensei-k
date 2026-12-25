@echo off
cd /d "%~dp0"
.venv\Scripts\python.exe webcam_test.py %*
pause
