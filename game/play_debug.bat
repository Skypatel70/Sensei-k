@echo off
rem Like play.bat, but records the webcam picture (no sound), your joints and why
rem each move did or did not count. Everything stays in the folder "recordings" here.
call "%~dp0play.bat" --record %*
