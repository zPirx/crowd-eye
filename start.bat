@echo off
REM start.bat - launch crowd-counter on Windows.
REM   venv -> backend (uvicorn :8000) + frontend (vite :5173) in two windows.
REM   Re-running restarts both (kills stale windows first).
setlocal
set "ROOT=%~dp0"
set "BACKEND_PORT=8000"

if not exist "%ROOT%venv\Scripts\activate.bat" (
  echo !! no venv at %ROOT%venv - create it:
  echo    python -m venv venv ^&^& venv\Scripts\activate ^&^& pip install -r requirements.txt
  exit /b 1
)

REM kill stale instances from a previous launch
taskkill /F /FI "WINDOWTITLE eq crowd-backend*" >nul 2>&1
taskkill /F /FI "WINDOWTITLE eq crowd-frontend*" >nul 2>&1

start "crowd-backend" cmd /k "cd /d "%ROOT%" && call venv\Scripts\activate.bat && echo [backend] uvicorn :%BACKEND_PORT% && python -m uvicorn api:app --host 0.0.0.0 --port %BACKEND_PORT% --reload"

start "crowd-frontend" cmd /k "cd /d "%ROOT%frontend" && echo [frontend] starting vite && npm run dev -- --host"

echo launched backend (:%BACKEND_PORT%) and frontend (:5173) in separate windows.
echo close those two windows to stop the servers.
endlocal
