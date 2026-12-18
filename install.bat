@echo off
setlocal
cd /d %~dp0
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
if errorlevel 1 (
  echo.
  echo Installation failed. Read the message above and docs/INSTALL.md.
  pause
  exit /b 1
)
pause
