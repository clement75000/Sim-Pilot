@echo off
rem Opens the Sim Pilot launcher, which installs Sim Pilot. Double-click it.
if not exist "%~dp0python\pythonw.exe" (
  echo Unzip the whole folder first, then double-click Sim Pilot.cmd in it.
  pause
  exit /b 1
)
start "" "%~dp0python\pythonw.exe" -B "%~dp0launch.py" %*
