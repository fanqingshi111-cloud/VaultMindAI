@echo off
setlocal
chcp 65001 >nul
set "ROOT=%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%scripts\stop_vaultmind.ps1"
if errorlevel 1 (
  echo.
  echo VaultMind could not be stopped cleanly. Review the message above.
  pause
  exit /b 1
)
echo.
pause
