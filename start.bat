@echo off
setlocal EnableExtensions
REM Mercari Hunter - start the local app and open the dashboard.
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "TEMP=%~dp0.cache\tmp"
set "TMP=%~dp0.cache\tmp"
if not exist ".cache\tmp" mkdir ".cache\tmp"

if not exist ".venv\Scripts\python.exe" (
  echo Not installed yet. Run setup.bat first.
  pause
  exit /b 1
)

set "PORT=8765"
if exist ".env" (
  for /f "usebackq tokens=1,* delims==" %%a in (".env") do (
    if /i "%%a"=="MH_PORT" if not "%%b"=="" set "PORT=%%b"
  )
)
set "URL=http://127.0.0.1:%PORT%/"

REM Already running? Just open the dashboard (the backend also holds a lock file,
REM so a second worker can never start).
curl.exe -s -f -o nul "%URL%api/health" >nul 2>&1
if not errorlevel 1 (
  echo Mercari Hunter is already running at %URL%
  if not defined MH_NO_BROWSER start "" "%URL%"
  exit /b 0
)

echo Starting Mercari Hunter backend (window "Mercari Hunter backend", minimized)...
start "Mercari Hunter backend" /min /d "%~dp0backend" "%~dp0.venv\Scripts\python.exe" -m app.run

set /a tries=0
:wait
set /a tries+=1
"%SystemRoot%\System32\timeout.exe" /t 1 /nobreak >nul
curl.exe -s -f -o nul "%URL%api/health" >nul 2>&1
if not errorlevel 1 goto :ready
if %tries% lss 40 goto :wait
echo The backend did not respond within 40 seconds. Check the "Mercari Hunter backend" window
echo and the log file data\logs\app.log.
pause
exit /b 1

:ready
echo.
echo   Mercari Hunter is running:  %URL%
echo   Stop it by closing the "Mercari Hunter backend" window.
echo.
if not defined MH_NO_BROWSER start "" "%URL%"
endlocal
exit /b 0
