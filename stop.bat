@echo off
REM stop.bat - stop the crowd-counter dev servers (uvicorn :8000 + vite :5173).
REM   Kills the two named console windows start.bat opened, then frees the ports.
setlocal

taskkill /F /FI "WINDOWTITLE eq crowd-backend*" >nul 2>&1 && echo   - backend stopped || echo   - no backend window
taskkill /F /FI "WINDOWTITLE eq crowd-frontend*" >nul 2>&1 && echo   - frontend stopped || echo   - no frontend window

REM belt-and-suspenders: kill any stray uvicorn/vite by image if the windows were renamed
for /f "tokens=5" %%P in ('netstat -ano ^| findstr ":8000 .*LISTENING"') do taskkill /F /PID %%P >nul 2>&1
for /f "tokens=5" %%P in ('netstat -ano ^| findstr ":5173 .*LISTENING"') do taskkill /F /PID %%P >nul 2>&1

echo [stop] done.
endlocal
