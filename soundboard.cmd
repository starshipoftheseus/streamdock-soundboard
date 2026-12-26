@echo off
rem The command line, for example: soundboard open
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run setup.cmd first.
  exit /b 1
)
rem Not by changing folder: files named on the command line are in the folder you are in now
set "PYTHONPATH=%~dp0"
"%~dp0.venv\Scripts\python.exe" -P -m soundboard %*
