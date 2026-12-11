@echo off
rem Double-click to launch Meeting Copilot. The app opens its own SSH tunnel to the server.
cd /d "%~dp0app"
if not exist node_modules\electron\dist\electron.exe (
  echo First run: installing app dependencies...
  call npm install || (echo npm install failed & pause & exit /b 1)
)
start "" node_modules\electron\dist\electron.exe .
