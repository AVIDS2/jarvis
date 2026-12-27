@echo off
setlocal
cd /d "%~dp0"
if not exist "..\launch-react-hidden.vbs" (
  echo Install this update in the existing Jarvis workspace first.
  pause
  exit /b 1
)
if not exist "..\..\whispera\electron-app\renderer-react\dist\index.html" (
  echo Build the React renderer first. See mesh\README.md.
  pause
  exit /b 1
)
if not defined DEEPSEEK_API_KEY echo Planner requires DEEPSEEK_API_KEY in the Windows environment.
wscript.exe "..\launch-react-hidden.vbs"
python -B control.py
pause
