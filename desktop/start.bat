@echo off
setlocal
if not defined CAN_SCOPE_VENV set "CAN_SCOPE_VENV=%~dp0.venv"
for %%I in ("%CAN_SCOPE_VENV%") do set "CAN_SCOPE_VENV=%%~fI"
if not exist "%CAN_SCOPE_VENV%\Scripts\python.exe" (
  echo Python environment unavailable: %CAN_SCOPE_VENV%. Create desktop/.venv or set CAN_SCOPE_VENV. >&2
  exit /b 1
)
cd /d "%~dp0"
"%CAN_SCOPE_VENV%\Scripts\python.exe" main.py %*
