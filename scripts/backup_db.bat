@echo off
REM Consistent online backup of the SQLite database (safe while the app runs).
cd /d "%~dp0.."
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" scripts\backup_db.py %*
