@echo off
REM ============================================================
REM  Gemini PC Agent - Stop
REM  Stops the MCP server, the watchdog and the tunnel.
REM ============================================================
setlocal
cd /d "%~dp0"
title Gemini PC Agent - Stop

echo.
echo  ==============================================
echo   Gemini PC Agent  -  Stop
echo  ==============================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -Stop -Mode tailscale

echo.
echo  Server stopped. The public URL is no longer reachable.
echo.
powershell -NoProfile -Command "Start-Sleep -Seconds 3"
endlocal
