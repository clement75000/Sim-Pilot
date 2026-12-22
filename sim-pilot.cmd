@echo off
rem Starts Sim Pilot. Double-click it, or pass the options of app.py.
py -3 -B "%~dp0app.py" %*
if errorlevel 1 pause
