@echo off
rem Starts the USB phone-scanner helper in a minimised window (Windows). A second copy exits at once.
cd /d "%~dp0.."
set PY=
where py >nul 2>&1 && set PY=py -3
if not defined PY where python >nul 2>&1 && set PY=python
if not defined PY (
  echo Python was not found: scanning with a phone over USB is disabled.
  exit /b 0
)
start "CityHospital phone bridge" /min cmd /c "%PY% tools\phone_bridge.py >> tools\phone_bridge.log 2>&1"
echo Phone bridge running in a minimised window. Close that window to stop it.
