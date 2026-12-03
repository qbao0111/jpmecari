@echo off
setlocal EnableExtensions
REM Mercari Hunter - one-time setup for Windows. Re-running is safe.
REM Usage: setup.bat        (runtime)
REM        setup.bat dev    (also installs test/lint tools)
cd /d "%~dp0"
title Mercari Hunter setup

REM Keep caches inside the project folder (works when C: is nearly full).
set "PIP_CACHE_DIR=%~dp0.cache\pip"
set "npm_config_cache=%~dp0.cache\npm"
set "TEMP=%~dp0.cache\tmp"
set "TMP=%~dp0.cache\tmp"
set "PLAYWRIGHT_BROWSERS_PATH=%~dp0.cache\ms-playwright"
set "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1"
set "PYTHONUTF8=1"
if not exist ".cache\tmp" mkdir ".cache\tmp"

echo [1/6] Checking prerequisites...
set "PY="
py -3.12 -c "import sys" >nul 2>&1 && set "PY=py -3.12"
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info[:2]>=(3,12) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo   ERROR: Python 3.12+ not found. Install from https://www.python.org/downloads/ ^(tick "Add to PATH"^).
  goto :fail
)
for /f "delims=" %%v in ('%PY% --version') do echo   %%v
where node >nul 2>&1 || (echo   ERROR: Node.js not found. Install LTS from https://nodejs.org/ & goto :fail)
for /f "delims=" %%v in ('node --version') do echo   Node %%v

echo [2/6] Creating Python virtual environment (.venv)...
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv || goto :fail
)

echo [3/6] Installing backend dependencies...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --upgrade pip || goto :fail
if /i "%~1"=="dev" (
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r backend\requirements-dev.txt || goto :fail
) else (
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r backend\requirements.txt || goto :fail
)

echo [4/6] Installing frontend dependencies and building...
pushd frontend
if exist package-lock.json (call npm ci --no-audit --no-fund) else (call npm install --no-audit --no-fund)
if errorlevel 1 (popd & goto :fail)
call npm run build
if errorlevel 1 (popd & goto :fail)
popd

echo [5/6] Creating local configuration...
if not exist ".env" (
  copy /y ".env.example" ".env" >nul
  echo   Created .env from .env.example
) else (
  echo   .env already exists - left unchanged
)

echo [6/6] Initializing database...
pushd backend
"..\.venv\Scripts\python.exe" -m app.run --init-db || (popd & goto :fail)
popd

echo.
echo Setup complete. Run start.bat to launch Mercari Hunter.
endlocal
exit /b 0

:fail
echo.
echo Setup FAILED. Read the message above, fix it, then run setup.bat again.
endlocal
pause
exit /b 1
