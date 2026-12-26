@echo off
rem The command line, for example: soundboard open
setlocal
rem "python" comes with the ready-made version, ".venv" is made by setup.cmd
set "PYTHON=%~dp0python\python.exe"
if not exist "%PYTHON%" set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
  echo Run setup.cmd first.
  exit /b 1
)
rem Not by changing folder: files named on the command line are in the folder you are in now
set "PYTHONPATH=%~dp0"
"%PYTHON%" -P -m soundboard %*
