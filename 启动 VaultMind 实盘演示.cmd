@echo off
setlocal
chcp 65001 >nul
set "ROOT=%~dp0"

echo ============================================================
echo VaultMind Sepolia live demo
echo.
echo This mode can transfer 0.0001 Sepolia test ETH through KeeperHub MCP.
echo It does not use mainnet funds, but the testnet transaction is real.
echo Verify the network, sender, recipient, amount, and REST simulation first.
echo Never retry when the result is unknown; check Audit and Etherscan.
echo ============================================================
echo.
set /p "CONFIRM=Type SEPOLIA to enable the live demo: "
if /I not "%CONFIRM%"=="SEPOLIA" (
  echo.
  echo Live demo cancelled. No service was started.
  pause
  exit /b 1
)

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%scripts\start_vaultmind.ps1" -EnableLive
if errorlevel 1 (
  echo.
  echo VaultMind live demo failed to start. Review the message above.
  pause
  exit /b 1
)
echo.
echo VaultMind live demo is running. Keep this mode supervised.
pause
