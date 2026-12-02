@echo off
REM ============================================================
REM  Gemini PC Agent - Status / Health check
REM  Shows whether the server + tunnel are alive.
REM ============================================================
setlocal
cd /d "%~dp0"
title Gemini PC Agent - Status

echo.
echo  ==============================================
echo   Gemini PC Agent  -  Status
echo  ==============================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -Status -Mode tailscale

echo.
powershell -NoProfile -Command "Start-Sleep -Seconds 5"
endlocal
