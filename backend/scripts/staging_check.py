"""Run the Phase 4B staging checks against Supabase, Resend and Sentry.

    python scripts/staging_check.py                       # every step
    python scripts/staging_check.py --steps migrate,schema
    python scripts/staging_check.py --steps email-status  # after you clicked the email links

Reads backend/.env.staging (git-ignored; see backend/staging.env.example).
Secrets never appear in the output or the report: only host names, counts and
pass/fail. The report is written to
startup-valuation-backups/staging/staging-report-<time>.json.

Steps (in order):
  config        configuration checker (no network)
  migrate       alembic upgrade head through MIGRATION_DATABASE_URL (session pooler)
  schema        readiness probe through DATABASE_URL (transaction pooler) — the path the app uses
  seed          one synthetic QA account with sample data (never local or real data)
  backup        pg_dump of staging into startup-valuation-backups/staging/
  restore       pg_restore into RESTORE_DATABASE_URL (a separate, empty database)
  verify        checksum, schema, row counts, migration, and the real API signing in on the restore
  tests         the full backend test suite against STAGING_TEST_DATABASE_URL (a scratch database:
                every test drops and recreates the tables; it is emptied again at the end)
  email         sends a real verification email and a real password-reset email to STAGING_EMAIL_TO
                through the app's own endpoints and Resend
  sentry        sends one test message and one test exception to Sentry
  email-status  after you clicked both links: checks the staging account is confirmed and the
                reset link was used (no secrets needed from you)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PROJECT = BACKEND.parent
BACKUP_DIR = PROJECT.parent / "startup-valuation-backups" / "staging"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))

ALL_STEPS = ["config", "migrate", "schema", "seed", "backup", "restore", "verify", "tests", "email", "sentry"]
REQUIRED = {
    "migrate": ["MIGRATION_DATABASE_URL"], "schema": ["DATABASE_URL"], "seed": ["DATABASE_URL", "STAGING_QA_EMAIL", "STAGING_QA_PASSWORD"],
    "backup": ["MIGRATION_DATABASE_URL"], "restore": ["RESTORE_DATABASE_URL"],
    "verify": ["RESTORE_DATABASE_URL", "STAGING_QA_EMAIL", "STAGING_QA_PASSWORD"],
    "tests": ["STAGING_TEST_DATABASE_URL"], "email": ["DATABASE_URL", "EMAIL_FROM", "STAGING_EMAIL_TO"],
    "sentry": ["SENTRY_DSN"], "email-status": ["DATABASE_URL", "STAGING_EMAIL_TO"],
}
SECRET_NAMES = ("DATABASE_URL", "MIGRATION_DATABASE_URL", "RESTORE_DATABASE_URL", "STAGING_TEST_DATABASE_URL",
                "RESEND_API_KEY", "SENTRY_DSN", "STAGING_QA_PASSWORD")


def load_env(path: Path) -> None:
    if not path.exists():
        raise SystemExit(f"{path} not found. Copy backend/staging.env.example to backend/.env.staging and fill it in.")
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ[key.strip()] = value.strip().strip('"').strip("'")
    os.environ.setdefault("ENVIRONMENT", "staging")
    # PG_BIN: folder holding pg_dump/pg_restore if they are not on PATH (e.g. C:\Program Files\PostgreSQL\17\bin).
    if os.environ.get("PG_BIN"):
        os.environ["PATH"] = os.environ["PG_BIN"] + os.pathsep + os.environ.get("PATH", "")


def redact(text: str) -> str:
    for name in SECRET_NAMES:
        value = os.environ.get(name, "")
        if len(value) >= 6:
            text = text.replace(value, f"<{name}>")
        if name.endswith("_URL") and value:
            from pg_backup import parts  # noqa: PLC0415
            password = parts(value)["password"] if value.startswith("postgres") else ""
            if len(password) >= 4:
                text = text.replace(password, "<password>")
    return text


def run(*args: str, env: dict | None = None, timeout: int = 1800) -> subprocess.CompletedProcess:
    result = subprocess.run([sys.executable, *args], cwd=BACKEND, env={**os.environ, **(env or {})},
                            capture_output=True, text=True, timeout=timeout)
    result.stdout, result.stderr = redact(result.stdout), redact(result.stderr)
    return result


def tail(text: str, lines: int = 12) -> str:
    return "\n".join(text.strip().splitlines()[-lines:])


# ─── Steps ─────────────────────────────────────────────────────────────────

def step_config(state):
    r = run("scripts/check_production_config.py", "--environment", "staging", "--json",
            env={"ENVIRONMENT": "staging"})
    checks = json.loads(r.stdout.split("\n\n")[0]) if r.stdout.strip().startswith("[") else []
    return r.returncode == 0, {"checks": checks or tail(r.stdout)}


def step_migrate(state):
    up = run("-m", "alembic", "-c", "../alembic.ini", "upgrade", "head")
    current = run("-m", "alembic", "-c", "../alembic.ini", "current")
    from database.session import EXPECTED_MIGRATION  # noqa: PLC0415
    ok = up.returncode == 0 and EXPECTED_MIGRATION in current.stdout
    return ok, {"current": tail(current.stdout, 2), "log": tail(up.stderr, 8)}


def step_schema(state):
    from database.session import check_database  # noqa: PLC0415
    report = asyncio.run(check_database(10))
    ok = report["database"] == "ok" and not report.get("missing")
    return ok, {"database": report["database"], "latency_ms": report.get("latency_ms"),
                "missing": len(report.get("missing") or []), "migration": report.get("migration"),
                "path": "DATABASE_URL (transaction pooler)"}


def step_seed(state):
    r = run("scripts/seed_staging.py", "--staging")
    return r.returncode == 0, {"result": tail(r.stdout, 8) or tail(r.stderr)}


def step_backup(state):
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    out = BACKUP_DIR / f"staging-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.dump"
    r = run("scripts/pg_backup.py", "backup", "--out", str(out), "--source-env", "MIGRATION_DATABASE_URL")
    state["dump"] = str(out)
    return r.returncode == 0, json.loads(r.stdout) if r.stdout.strip().startswith("{") else {"error": tail(r.stderr)}


def step_restore(state):
    if "dump" not in state:
        return False, {"error": "run the backup step in the same session first"}
    r = run("scripts/pg_backup.py", "restore", "--file", state["dump"], "--target-env", "RESTORE_DATABASE_URL")
    return r.returncode == 0, json.loads(r.stdout) if r.stdout.strip().startswith("{") else {"error": tail(r.stderr)}


def step_verify(state):
    if "dump" not in state:
        return False, {"error": "run the backup and restore steps in the same session first"}
    r = run("scripts/pg_backup.py", "verify", "--file", state["dump"], "--target-env", "RESTORE_DATABASE_URL",
            "--app-check", "--login-email-env", "STAGING_QA_EMAIL", "--login-password-env", "STAGING_QA_PASSWORD")
    return r.returncode == 0, json.loads(r.stdout) if r.stdout.strip().startswith("{") else {"error": tail(r.stderr)}


def _same(a: str, b: str) -> bool:
    from pg_backup import same_database  # noqa: PLC0415
    return bool(a and b) and same_database(a, b)


def step_tests(state):
    scratch = os.environ["STAGING_TEST_DATABASE_URL"]
    for name in ("DATABASE_URL", "MIGRATION_DATABASE_URL"):
        if _same(scratch, os.environ.get(name, "")):
            return False, {"error": f"STAGING_TEST_DATABASE_URL points at the same database as {name}; the tests "
                                    "drop every table. Use a separate scratch database."}
    started = time.time()
    # The test run sees only the scratch database: every other connection string and secret is removed.
    keep = {k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME",
                                                                   "USERPROFILE", "APPDATA", "LOCALAPPDATA", "COMSPEC",
                                                                   "PATHEXT", "PYTHONPATH", "DATABASE_SSL_ROOT_CERT",
                                                                   "DATABASE_SSL_MODE"}}
    keep.update({"TEST_DATABASE_URL": scratch, "ENVIRONMENT": "development", "DATABASE_URL": "sqlite:///" + str(Path(tempfile.gettempdir()) / "sv_pytest_unused.db").replace("\\", "/")})
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=BACKEND, env=keep,
                       capture_output=True, text=True, timeout=3600)
    r.stdout, r.stderr = redact(r.stdout), redact(r.stderr)
    summary = next((line for line in reversed(r.stdout.splitlines()) if " passed" in line or " failed" in line), "")
    failed = [line for line in r.stdout.splitlines() if line.startswith("FAILED")][:20]
    # Leave the scratch database empty again (it may then be reused as the next restore target).
    asyncio.run(_empty_public_schema(scratch))
    return r.returncode == 0, {"summary": summary, "failed": failed, "seconds": round(time.time() - started)}


async def _empty_public_schema(url: str) -> None:
    from sqlalchemy import text  # noqa: PLC0415
    from sqlalchemy.ext.asyncio import create_async_engine  # noqa: PLC0415
    from sqlalchemy.pool import NullPool  # noqa: PLC0415
    from database.session import _postgres_connect_args, normalise_database_url  # noqa: PLC0415
    engine_url = normalise_database_url(url)
    engine = create_async_engine(engine_url, poolclass=NullPool, connect_args=_postgres_connect_args(engine_url))
    async with engine.begin() as conn:
        tables = (await conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))).scalars().all()
        for table in tables:
            await conn.execute(text(f'DROP TABLE IF EXISTS public."{table}" CASCADE'))
    await engine.dispose()


def step_email(state):
    """Real emails through the app's endpoints (verification required, like production)."""
    from core.config import settings  # noqa: PLC0415
    # STAGING_EMAIL_PROVIDER=memory lets a local rehearsal run without sending anything.
    settings.EMAIL_PROVIDER = os.environ.get("STAGING_EMAIL_PROVIDER", "resend")
    settings.EMAIL_VERIFICATION_REQUIRED = True
    settings.CLIENT_IP_HEADER, settings.TRUSTED_PROXY_COUNT = "", 0
    from httpx import ASGITransport, AsyncClient  # noqa: PLC0415
    import routes.endpoints.auth as auth_routes  # noqa: PLC0415
    from main import app  # noqa: PLC0415

    to = os.environ["STAGING_EMAIL_TO"].strip().lower()
    password = os.environ.get("STAGING_EMAIL_ACCOUNT_PASSWORD") or os.environ["STAGING_QA_PASSWORD"]
    outcomes: list[dict] = []
    original = auth_routes.send_email

    async def recording_send(message, *args, **kwargs):
        ok = await original(message, *args, **kwargs)
        outcomes.append({"kind": message.kind, "accepted_by_resend": ok,
                         "link_host": message.link.split("/")[2] if message.link else None})
        return ok

    async def flow():
        auth_routes.send_email = recording_send
        try:
            async with AsyncClient(transport=ASGITransport(app=app, client=("198.18.0.30", 1)), base_url="http://staging-email") as c:
                registered = await c.post("/api/auth/register", json={"email": to, "password": password})
                await c.post("/api/auth/password-reset/request", json={"email": to})
                return registered.status_code
        finally:
            auth_routes.send_email = original

    status = asyncio.run(flow())
    kinds = {o["kind"] for o in outcomes if o["accepted_by_resend"]}
    ok = "password_reset" in kinds and ("verify_email" in kinds or "account_exists" in kinds)
    return ok, {"register_status": status, "emails": outcomes,
                "next": "Run start-staging.bat so the links open the local site connected to staging, open both "
                        "emails, click the confirmation link and choose a new password with the reset link, "
                        "then run staging-check.bat email-status."}


def step_email_status(state):
    from sqlalchemy import select  # noqa: PLC0415
    from database.session import AsyncSessionLocal  # noqa: PLC0415
    from models.security import AccountToken, User  # noqa: PLC0415

    async def read():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(User.email == os.environ["STAGING_EMAIL_TO"].strip().lower()))
            if user is None:
                return {"account": "missing"}
            tokens = (await db.scalars(select(AccountToken).where(AccountToken.user_id == user.id))).all()
            return {"account": "found", "email_verified": user.email_verified_at is not None,
                    "reset_links_used": sum(1 for t in tokens if t.purpose == "password_reset" and t.used_at is not None
                                            and t.used_at < t.expires_at),
                    "tokens_stored_hashed": all(len(t.token_hash) == 64 for t in tokens)}

    report = asyncio.run(read())
    return report.get("email_verified") is True, report


def step_sentry(state):
    from core.observability import init_sentry  # noqa: PLC0415
    if not init_sentry():
        return False, {"error": "SENTRY_DSN not set"}
    import sentry_sdk  # noqa: PLC0415
    message_id = sentry_sdk.capture_message("Startup Valuation staging check: test message", level="info")
    try:
        raise RuntimeError("Startup Valuation staging check: test exception (safe to ignore)")
    except RuntimeError as exc:
        error_id = sentry_sdk.capture_exception(exc)
    delivered = sentry_sdk.flush(timeout=15)
    return bool(message_id and error_id), {"message_event": message_id, "exception_event": error_id,
                                           "flushed": delivered is not False,
                                           "next": "Confirm both events appear in the Sentry project."}


STEPS = {"config": step_config, "migrate": step_migrate, "schema": step_schema, "seed": step_seed,
         "backup": step_backup, "restore": step_restore, "verify": step_verify, "tests": step_tests,
         "email": step_email, "sentry": step_sentry, "email-status": step_email_status}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env-file", type=Path, default=BACKEND / ".env.staging")
    parser.add_argument("--steps", default=",".join(ALL_STEPS))
    args = parser.parse_args()
    load_env(args.env_file)
    if os.environ.get("ENVIRONMENT", "").lower() == "production":
        raise SystemExit("Refusing to run staging checks with ENVIRONMENT=production.")
    steps = [s.strip() for s in args.steps.split(",") if s.strip()]
    report = {"started_at": datetime.now(timezone.utc).isoformat(), "steps": {}}
    state: dict = {}
    for name in steps:
        missing = [key for key in REQUIRED.get(name, []) if not os.environ.get(key)]
        if missing:
            report["steps"][name] = {"ok": False, "skipped": f"missing {', '.join(missing)}"}
            print(f"[SKIP] {name}: missing {', '.join(missing)}")
            continue
        started = time.time()
        try:
            ok, detail = STEPS[name](state)
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, {"error": redact(f"{type(exc).__name__}: {exc}")[-500:]}
        report["steps"][name] = {"ok": ok, "seconds": round(time.time() - started, 1), **detail}
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
        if not ok and name in {"migrate", "backup", "restore"}:
            break   # later steps depend on these
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    path = BACKUP_DIR / f"staging-report-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.json"
    path.write_text(redact(json.dumps(report, indent=2, default=str)))
    print(f"\nReport: {path}")
    return 0 if all(step.get("ok") for step in report["steps"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
