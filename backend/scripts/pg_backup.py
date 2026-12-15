"""PostgreSQL backup, restore and verification (Phase 4B).

Connection strings are read from environment variables named on the command
line — never passed as arguments, never printed. pg_dump / pg_restore get the
password through PGPASSWORD in their own environment only.

    # 1. Back up (custom format) + write a manifest next to the dump
    python scripts/pg_backup.py backup --out backups/sv-2026-12-15.dump
           [--source-env MIGRATION_DATABASE_URL]

    # 2. Restore into a SEPARATE, EMPTY database
    python scripts/pg_backup.py restore --file backups/sv-2026-12-15.dump --target-env RESTORE_DATABASE_URL

    # 3. Verify: checksum, schema vs. this build, row counts vs. manifest,
    #    migration version, and (optionally) a sign-in through the real app
    python scripts/pg_backup.py verify --file backups/sv-2026-12-15.dump --target-env RESTORE_DATABASE_URL
           [--login-email-env STAGING_QA_EMAIL --login-password-env STAGING_QA_PASSWORD]

Rules enforced by the script:
* the source must be a session-level connection (Supabase: session pooler on
  port 5432 or the direct connection) — the transaction pooler (6543) is refused;
* restore refuses a target that is the source or the app's own database, and a
  target whose public schema already has tables;
* only the ``public`` schema (the application's data) is dumped; Supabase's own
  schemas (auth, storage, …) are left to Supabase.
Requires PostgreSQL client tools (pg_dump / pg_restore) at least as new as the server.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

LOCAL_HOSTS = {"", "localhost", "127.0.0.1", "::1"}
TRANSACTION_POOLER_PORT = 6543


class BackupError(RuntimeError):
    pass


# ─── Connection helpers ─────────────────────────────────────────────────────

def read_url(env_name: str) -> str:
    value = os.environ.get(env_name, "").strip()
    if not value:
        raise BackupError(f"Environment variable {env_name} is not set.")
    if not value.startswith(("postgres://", "postgresql://", "postgresql+asyncpg://")):
        raise BackupError(f"{env_name} is not a PostgreSQL URL.")
    return value


def parts(url: str) -> dict:
    u = urlsplit(url.replace("postgresql+asyncpg://", "postgresql://", 1).replace("postgres://", "postgresql://", 1))
    return {"host": u.hostname or "", "port": u.port or 5432, "user": unquote(u.username or ""),
            "password": unquote(u.password or ""), "dbname": (u.path or "/").lstrip("/") or "postgres"}


def describe(url: str) -> str:
    """Safe description for logs and reports: host, port and database — never user or password."""
    p = parts(url)
    return f"{p['host']}:{p['port']}/{p['dbname']}"


def same_database(a: str, b: str) -> bool:
    pa, pb = parts(a), parts(b)
    return (pa["host"].lower(), pa["port"], pa["dbname"]) == (pb["host"].lower(), pb["port"], pb["dbname"])


def libpq_env(url: str) -> dict:
    p = parts(url)
    env = {**os.environ, "PGHOST": p["host"], "PGPORT": str(p["port"]), "PGUSER": p["user"],
           "PGDATABASE": p["dbname"], "PGCONNECT_TIMEOUT": "15"}
    if p["password"]:
        env["PGPASSWORD"] = p["password"]
    if p["host"] not in LOCAL_HOSTS:
        root_cert = os.environ.get("DATABASE_SSL_ROOT_CERT", "")
        env["PGSSLMODE"] = "verify-full" if root_cert else "require"
        if root_cert:
            env["PGSSLROOTCERT"] = root_cert
    return env


def tool(name: str) -> str:
    found = shutil.which(name) or shutil.which(name + ".exe")
    if not found:
        raise BackupError(f"{name} was not found. Install the PostgreSQL client tools (same major version as the server or newer).")
    return found


def run_tool(args: list[str], url: str) -> str:
    result = subprocess.run(args, env=libpq_env(url), capture_output=True, text=True)
    if result.returncode != 0:
        # Tool errors can echo the host but never the password (it is not on the command line).
        raise BackupError(f"{Path(args[0]).name} failed: {result.stderr.strip()[-600:]}")
    return result.stdout


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ─── Database inspection (through the app's own driver and models) ─────────

async def _inspect(url: str) -> dict:
    from sqlalchemy import inspect, text  # noqa: PLC0415
    from sqlalchemy.ext.asyncio import create_async_engine  # noqa: PLC0415
    from sqlalchemy.pool import NullPool  # noqa: PLC0415

    from database.session import _postgres_connect_args, normalise_database_url  # noqa: PLC0415
    from models import Base  # noqa: PLC0415

    engine_url = normalise_database_url(url)
    engine = create_async_engine(engine_url, poolclass=NullPool, connect_args=_postgres_connect_args(engine_url))
    try:
        async with engine.connect() as conn:
            def schema(sync_conn):
                ins = inspect(sync_conn)
                tables = sorted(ins.get_table_names(schema="public"))
                columns = {t: sorted(c["name"] for c in ins.get_columns(t, schema="public")) for t in tables}
                return tables, columns

            tables, columns = await conn.run_sync(schema)
            counts = {}
            for table in tables:
                counts[table] = int(await conn.scalar(text(f'SELECT count(*) FROM public."{table}"')))
            migration = None
            if "alembic_version" in tables:
                migration = await conn.scalar(text("SELECT version_num FROM public.alembic_version"))
            server = await conn.scalar(text("SHOW server_version"))
    finally:
        await engine.dispose()

    missing = []
    for table in Base.metadata.sorted_tables:
        if table.name not in columns:
            missing.append(table.name)
        else:
            missing += [f"{table.name}.{c.name}" for c in table.columns if c.name not in columns[table.name]]
    return {"tables": tables, "columns": columns, "row_counts": counts, "migration": migration,
            "server_version": server, "missing_for_this_build": missing}


def inspect_db(url: str) -> dict:
    return asyncio.run(_inspect(url))


# ─── Commands ──────────────────────────────────────────────────────────────

def cmd_backup(args) -> dict:
    url = read_url(args.source_env)
    if parts(url)["port"] == TRANSACTION_POOLER_PORT:
        raise BackupError("The source uses the transaction pooler (port 6543). pg_dump needs a session-level "
                          "connection: use the Supabase session pooler (port 5432) or the direct connection.")
    out = Path(args.out).resolve()
    if out.exists():
        raise BackupError(f"{out} already exists; backups are never overwritten.")
    out.parent.mkdir(parents=True, exist_ok=True)
    before = inspect_db(url)
    version = run_tool([tool("pg_dump"), "--version"], url).strip()
    run_tool([tool("pg_dump"), "--format=custom", "--no-owner", "--no-privileges", "--schema=public",
              "--file", str(out)], url)
    after = inspect_db(url)
    os.chmod(out, 0o600)
    manifest = {
        "format": "startup-valuation-pg-backup/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": describe(url),
        "pg_dump": version,
        "server_version": after["server_version"],
        "sha256": sha256(out),
        "bytes": out.stat().st_size,
        "migration": after["migration"],
        "tables": after["tables"],
        "row_counts": after["row_counts"],
        # Counts were taken just before and just after the dump; if they differ, the
        # database was being written to and the dump reflects a point in between.
        "counts_stable": before["row_counts"] == after["row_counts"],
    }
    manifest_path = out.with_suffix(out.suffix + ".manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2))
    os.chmod(manifest_path, 0o600)
    return {"ok": True, "file": str(out), "manifest": str(manifest_path), "bytes": manifest["bytes"],
            "tables": len(manifest["tables"]), "rows": sum(manifest["row_counts"].values()),
            "counts_stable": manifest["counts_stable"], "source": manifest["source"]}


def _protected_urls() -> list[str]:
    return [os.environ[name] for name in ("DATABASE_URL", "MIGRATION_DATABASE_URL", "BACKUP_DATABASE_URL")
            if os.environ.get(name, "").startswith(("postgres", "postgresql"))]


def cmd_restore(args) -> dict:
    target = read_url(args.target_env)
    for protected in _protected_urls():
        if same_database(target, protected):
            raise BackupError("The restore target is the application's own database or the backup source. "
                              "Restore only into a separate, empty database.")
    dump = Path(args.file).resolve()
    manifest = json.loads(dump.with_suffix(dump.suffix + ".manifest.json").read_text())
    if sha256(dump) != manifest["sha256"]:
        raise BackupError("The dump file does not match its manifest checksum.")
    existing = inspect_db(target)["tables"]
    if existing:
        raise BackupError(f"The target database already has {len(existing)} table(s) in public; restore needs an empty database.")
    # Every PostgreSQL database (and every Supabase project) already has a "public" schema,
    # so the dump's CREATE SCHEMA entry is left out of the restore list.
    listing = run_tool([tool("pg_restore"), "--list", str(dump)], target)
    kept = [line for line in listing.splitlines()
            if " SCHEMA - public " not in line and " COMMENT - SCHEMA public " not in line]
    with tempfile.NamedTemporaryFile("w", suffix=".list", delete=False) as handle:
        handle.write("\n".join(kept) + "\n")
        list_path = handle.name
    try:
        run_tool([tool("pg_restore"), "--no-owner", "--no-privileges", "--exit-on-error", "--single-transaction",
                  "--use-list", list_path, "--dbname", parts(target)["dbname"], str(dump)], target)
    finally:
        os.unlink(list_path)
    return {"ok": True, "target": describe(target)}


def _app_check(target: str, email_env: str | None, password_env: str | None) -> dict:
    """Run the real API against the restored database in a separate process."""
    code = r'''
import asyncio, json, os, sys
sys.path.insert(0, os.getcwd())
from httpx import ASGITransport, AsyncClient
from main import app
async def main():
    out = {}
    async with AsyncClient(transport=ASGITransport(app=app, client=("198.18.0.10", 1)), base_url="http://restore-check") as c:
        ready = await c.get("/api/health/ready")
        out["ready_status"] = ready.status_code
        out["ready"] = {k: ready.json().get(k) for k in ("status", "database", "schema", "migration")}
        email, password = os.environ.get("CHECK_EMAIL"), os.environ.get("CHECK_PASSWORD")
        if email and password:
            r = await c.post("/api/auth/login", json={"email": email, "password": password})
            out["login_status"] = r.status_code
            if r.status_code == 200:
                c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
                for path in ("/api/account", "/api/startups", "/api/scenarios", "/api/overview"):
                    res = await c.get(path)
                    out[path] = res.status_code
    print("APPCHECK" + json.dumps(out))
asyncio.run(main())
'''
    env = {**os.environ, "DATABASE_URL": target, "ENVIRONMENT": "development", "DEBUG": "false",
           "EMAIL_PROVIDER": "disabled", "SENTRY_DSN": "", "RATE_LIMIT_ENABLED": "true",
           "CLIENT_IP_HEADER": "", "TRUSTED_PROXY_COUNT": "0", "MIGRATION_DATABASE_URL": ""}
    if email_env and password_env:
        env["CHECK_EMAIL"] = os.environ.get(email_env, "")
        env["CHECK_PASSWORD"] = os.environ.get(password_env, "")
    result = subprocess.run([sys.executable, "-c", code], cwd=str(BACKEND), env=env, capture_output=True, text=True,
                            timeout=180)
    line = next((l for l in result.stdout.splitlines() if l.startswith("APPCHECK")), None)
    if not line:
        raise BackupError("The application check did not finish: " + result.stderr.strip()[-400:])
    return json.loads(line[len("APPCHECK"):])


def cmd_verify(args) -> dict:
    target = read_url(args.target_env)
    dump = Path(args.file).resolve()
    manifest = json.loads(dump.with_suffix(dump.suffix + ".manifest.json").read_text())
    report = inspect_db(target)
    problems = []
    if sha256(dump) != manifest["sha256"]:
        problems.append("dump checksum differs from manifest")
    if report["tables"] != manifest["tables"]:
        problems.append("table list differs from the source")
    count_diff = {t: (manifest["row_counts"].get(t), report["row_counts"].get(t))
                  for t in set(manifest["row_counts"]) | set(report["row_counts"])
                  if manifest["row_counts"].get(t) != report["row_counts"].get(t)}
    if count_diff and manifest.get("counts_stable", True):
        problems.append(f"row counts differ: {count_diff}")
    if report["migration"] != manifest["migration"]:
        problems.append(f"migration {report['migration']} != source {manifest['migration']}")
    if report["missing_for_this_build"]:
        problems.append(f"schema is missing {report['missing_for_this_build'][:10]}")
    result = {"target": describe(target), "tables": len(report["tables"]), "rows": sum(report["row_counts"].values()),
              "migration": report["migration"], "row_count_differences": count_diff}
    if args.app_check and problems:
        result["app_check"] = "skipped: fix the problems above first (the app would add missing tables)"
    elif args.app_check:
        app = _app_check(target, args.login_email_env, args.login_password_env)
        result["app_check"] = app
        if app.get("ready_status") != 200:
            problems.append("readiness check failed on the restored database")
        if args.login_email_env and app.get("login_status") != 200:
            problems.append("sign-in on the restored database failed")
        if any(isinstance(v, int) and k.startswith("/api/") and v != 200 for k, v in app.items()):
            problems.append("an API read failed on the restored database")
    result["problems"] = problems
    result["ok"] = not problems
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--out", required=True)
    b.add_argument("--source-env", default="MIGRATION_DATABASE_URL")
    r = sub.add_parser("restore")
    r.add_argument("--file", required=True)
    r.add_argument("--target-env", default="RESTORE_DATABASE_URL")
    v = sub.add_parser("verify")
    v.add_argument("--file", required=True)
    v.add_argument("--target-env", default="RESTORE_DATABASE_URL")
    v.add_argument("--app-check", action="store_true", help="start the API against the restored database")
    v.add_argument("--login-email-env")
    v.add_argument("--login-password-env")
    args = parser.parse_args(argv)
    try:
        result = {"backup": cmd_backup, "restore": cmd_restore, "verify": cmd_verify}[args.command](args)
    except BackupError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    print(json.dumps(result, indent=2, default=str))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
