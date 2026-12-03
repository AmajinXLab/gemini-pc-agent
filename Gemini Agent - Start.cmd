@echo off
REM ============================================================
REM  Gemini PC Agent - Start / Restart
REM  Double-click this file to start the MCP server + tunnel.
REM  Default mode: Tailscale Funnel (PERMANENT URL).
REM  The public MCP URL is copied to the clipboard.
REM ============================================================
setlocal
cd /d "%~dp0"
title Gemini PC Agent

echo.
echo  ==============================================
echo   Gemini PC Agent  -  Start / Restart
echo  ==============================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -Mode tailscale

echo.
echo  ------------------------------------------------

if not exist "%~dp0public-url.txt" goto :nourl

echo  MCP URL (also copied to clipboard):
echo.
for /f "usebackq delims=" %%U in ("%~dp0public-url.txt") do (
    echo  %%U
    echo|set /p="%%U" > "%TEMP%\gemini_clip_tmp.txt"
    clip < "%TEMP%\gemini_clip_tmp.txt"
    del /q "%TEMP%\gemini_clip_tmp.txt" >nul 2>&1
)
echo.
echo  This URL is PERMANENT - it never changes.
echo  Only re-paste it in Gemini if you regenerate the token.
echo.
echo  Next steps in Gemini:
echo     1. Open https://gemini.google.com
echo     2. Settings ... Connected Apps ... Custom apps ... Add a custom app
echo     3. Paste the URL above, then click Next
goto :done

:nourl
echo  [!] No URL produced. Check logs\watchdog.log

:done
echo.
echo  Local Admin Dashboard (localhost only):
echo     http://127.0.0.1:8768  (login with admin-token.txt)
echo  ------------------------------------------------
echo.
echo  Press any key to close this window.
pause >nul
endlocal
