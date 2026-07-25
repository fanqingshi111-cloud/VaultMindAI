@echo off
setlocal
chcp 65001 >nul
set "ROOT=%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%scripts\start_vaultmind.ps1"
if errorlevel 1 (
  echo.
  echo VaultMind failed to start. Review the message above.
  pause
  exit /b 1
)
echo.
echo VaultMind is running. You may close this window.
pause
