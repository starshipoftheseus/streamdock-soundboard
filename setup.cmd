@echo off
rem Double-click this file to install Stream Dock Soundboard. It is safe to run again.
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
set "code=%errorlevel%"
echo.
rem With -Yes nobody is watching, so there is nothing to wait for
if /i not "%~1"=="-Yes" pause
exit /b %code%
