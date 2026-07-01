@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set PYCMD=
for %%C in ("py -3" python python3) do (
  %%~C --version >nul 2>&1 && ( for /f "tokens=2" %%V in ('%%~C --version 2^>^&1') do echo %%V | findstr /r "^3\." >nul && set PYCMD=%%~C )
  if defined PYCMD goto :found
)
echo No Python 3 found.
where winget >nul 2>&1
if %errorlevel%==0 (
  set /p A=">> Install Python 3.14 via winget? [y/N] : "
  if /i "!A!"=="y" (
    winget install -e --id Python.Python.3.14 --scope user --accept-source-agreements --accept-package-agreements
    echo Python installed. CLOSE this window and re-run install.bat.
    pause & exit /b 0
  )
)
echo Install Python 3.14 from https://www.python.org/downloads/ then re-run.
pause & exit /b 1
:found
echo Using %PYCMD%

if not exist venv (
  where uv >nul 2>&1 && ( uv venv venv --python 3.14 ) || ( %PYCMD% -m venv venv )
)
set PY=venv\Scripts\python.exe
set /p T=">> Torch build? [1] GPU/CUDA  [2] CPU-only : "
if "%T%"=="2" ( uv pip install --python "%PY%" -r requirements-cpu.txt ) else ( uv pip install --python "%PY%" -r requirements.txt )
set /p E=">> Enable Real-ESRGAN? (CPU works but slow) [y/N] : "
if /i "%E%"=="y" (
  if not exist models\esrgan mkdir models\esrgan
  "%PY%" -c "import urllib.request,pathlib;u='https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth';d=pathlib.Path('models/esrgan/RealESRGAN_x4plus.pth');print('present') if d.exists() else (urllib.request.urlretrieve(u,d),print('downloaded'))"
  echo Real-ESRGAN enabled.
) else ( echo ESRGAN skipped - first use auto-downloads weights. )
echo install complete.
