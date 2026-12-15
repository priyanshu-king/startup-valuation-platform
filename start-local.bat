@echo off
REM Startup Valuation - start the API and the website locally.
REM Double-click this file. Two windows open: the API and the website.
REM Then open http://localhost:5173 in your browser. Close those two windows to stop.
REM The API uses port 8010 (port 8000 is often taken by other local projects).
REM API output is written to api-server.log in this folder.

set API_PORT=8010
set VITE_API_PROXY_TARGET=http://127.0.0.1:8010
cd /d "%~dp0"

REM One-time safety copy of the existing database before the upgraded backend
REM adds its new columns and tables (additive only; no rows are changed).
if exist "backend\data\startup_valuation.db" (
  if not exist "backend\data\startup_valuation.pre-upgrade-backup.db" (
    copy /Y "backend\data\startup_valuation.db" "backend\data\startup_valuation.pre-upgrade-backup.db" >nul
    echo Backed up database to backend\data\startup_valuation.pre-upgrade-backup.db
  )
)

if not exist "venv\Scripts\python.exe" (
  echo Could not find venv\Scripts\python.exe. Create it with:  py -m venv venv
  pause
  exit /b 1
)

echo Installing / updating backend packages (first run may take a minute)...
"venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt > setup.log 2>&1
if errorlevel 1 echo Package install reported a problem - see setup.log

if not exist "frontend\node_modules" (
  echo Installing frontend packages...
  pushd frontend
  call npm ci
  popd
)

start "Startup Valuation API (port %API_PORT%)" cmd /k "cd /d "%~dp0backend" && echo API starting on http://127.0.0.1:%API_PORT% - output in api-server.log && ..\venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port %API_PORT% > ..\api-server.log 2>&1"
start "Startup Valuation Website (port 5173)" cmd /k "cd /d "%~dp0frontend" && npm run dev"

echo.
echo Starting... open http://localhost:5173 in a few seconds.
timeout /t 5 >nul
