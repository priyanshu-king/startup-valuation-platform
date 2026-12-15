@echo off
REM Startup Valuation - Phase 4B staging checks (Supabase, backup/restore, Resend, Sentry).
REM Needs backend\.env.staging (copy backend\staging.env.example and fill it in).
REM   staging-check.bat                 run every step
REM   staging-check.bat email-status    after clicking the two email links
REM The report is written to ..\startup-valuation-backups\staging\ with no secrets in it.
REM This never touches your local database (backend\data).

cd /d "%~dp0"
if not exist "backend\.env.staging" (
  echo backend\.env.staging was not found. Copy backend\staging.env.example to backend\.env.staging and fill it in.
  pause
  exit /b 1
)
if not exist "venv\Scripts\python.exe" (
  echo Could not find venv\Scripts\python.exe. Run start-local.bat once first.
  pause
  exit /b 1
)
echo Installing / updating backend packages...
"venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt > setup.log 2>&1

pushd backend
if "%~1"=="" (
  "..\venv\Scripts\python.exe" scripts\staging_check.py
) else (
  "..\venv\Scripts\python.exe" scripts\staging_check.py --steps %1
)
popd
echo.
echo Finished. Tell Claude the checks are done; it will read the report from startup-valuation-backups\staging.
pause
