@echo off
REM Startup Valuation - run the website locally against the STAGING services
REM (Supabase staging database, Resend, Sentry) so the links in staging emails work.
REM API: http://127.0.0.1:8011 (log in api-staging.log)   Website: http://localhost:5174
REM Your local database (backend\data) is not used while this runs. Close both windows to stop.

cd /d "%~dp0"
if not exist "backend\.env.staging" (
  echo backend\.env.staging was not found. Copy backend\staging.env.example to backend\.env.staging and fill it in.
  pause
  exit /b 1
)
REM Load KEY=value lines (lines starting with # are skipped) into this window only.
for /f "usebackq eol=# tokens=1,* delims==" %%A in ("backend\.env.staging") do set "%%A=%%B"
set VITE_API_PROXY_TARGET=http://127.0.0.1:8011

start "Startup Valuation STAGING API (port 8011)" cmd /k "cd /d "%~dp0backend" && echo STAGING API on http://127.0.0.1:8011 - output in api-staging.log && ..\venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8011 > ..\api-staging.log 2>&1"
start "Startup Valuation STAGING Website (port 5174)" cmd /k "cd /d "%~dp0frontend" && npx vite --port 5174 --strictPort"
echo.
echo Starting... open http://localhost:5174 in a few seconds (staging, not your local data).
timeout /t 5 >nul
