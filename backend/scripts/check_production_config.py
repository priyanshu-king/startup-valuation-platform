"""Check a production (or staging) configuration without deploying anything (Phase 4B).

    python scripts/check_production_config.py --env-file path/to/production.env
    python scripts/check_production_config.py --env-file staging.env --environment staging

Loads the variables from the file (or the current environment), builds the
API's real Settings object — which refuses unsafe production values — and adds
deployment checks. Prints only "set"/"missing", host names and verdicts; never
a secret value. Exit code 0 = no blocking problems.

With --connect it also opens the database (read-only: SELECT 1 and a schema
comparison) and, if --send-test-event is given, sends one test event to Sentry.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SECRET_KEYS = {"DATABASE_URL", "MIGRATION_DATABASE_URL", "RESEND_API_KEY", "SENTRY_DSN", "RESTORE_DATABASE_URL",
               "STAGING_TEST_DATABASE_URL", "STAGING_QA_PASSWORD"}


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.split(" #", 1)[0].strip().strip('"').strip("'")
        values[key.strip()] = value
    return values


def host_of(url: str) -> tuple[str, int | None]:
    u = urlsplit(url.replace("postgresql+asyncpg://", "postgresql://").replace("postgres://", "postgresql://"))
    return (u.hostname or ""), u.port


def checks(env: dict[str, str], environment: str) -> list[tuple[str, str, str]]:
    """Returns (level, check, detail) with level in {ok, warn, fail}."""
    out: list[tuple[str, str, str]] = []
    add = out.append

    os.environ.update(env)
    os.environ["ENVIRONMENT"] = environment
    try:
        from core.config import Settings  # noqa: PLC0415
        s = Settings()
        add(("ok", "Settings validation", f"the API would start with ENVIRONMENT={environment}"))
    except Exception as exc:  # noqa: BLE001
        messages = [e.get("msg", str(e)) for e in getattr(exc, "errors", lambda: [])()] or [str(exc)]
        for message in messages:
            add(("fail", "Settings validation", message.replace("Value error, ", "")))
        s = None

    db = env.get("DATABASE_URL", "")
    if not db:
        add(("fail", "DATABASE_URL", "missing"))
    elif db.startswith("sqlite"):
        add(("fail", "DATABASE_URL", "SQLite: serverless hosts lose the file; use hosted PostgreSQL"))
    else:
        host, port = host_of(db)
        add(("ok", "DATABASE_URL", f"PostgreSQL at {host}:{port or 5432}"))
        if "pooler.supabase.com" in host and port != 6543:
            add(("warn", "DATABASE_URL", "for Vercel functions use the Supabase transaction pooler (port 6543)"))
        if "@" not in db:
            add(("warn", "DATABASE_URL", "no credentials in the URL"))
    migration = env.get("MIGRATION_DATABASE_URL", "")
    if not migration:
        add(("warn", "MIGRATION_DATABASE_URL", "missing: Alembic and pg_dump would use DATABASE_URL "
                                               "(not possible through a transaction pooler)"))
    else:
        host, port = host_of(migration)
        level = "fail" if port == 6543 else "ok"
        add((level, "MIGRATION_DATABASE_URL", f"{host}:{port or 5432}" + (" is the transaction pooler; use 5432" if level == "fail" else "")))
    if env.get("DATABASE_SSL_MODE", "require") == "verify-full":
        cert = env.get("DATABASE_SSL_ROOT_CERT", "")
        add(("ok" if cert and Path(cert).exists() else "fail", "DATABASE_SSL_ROOT_CERT",
             "found" if cert and Path(cert).exists() else "file not found"))
    else:
        add(("warn", "DATABASE_SSL_MODE", "require (encrypted, certificate not verified); verify-full is stronger"))

    sentry = env.get("SENTRY_DSN", "")
    add(("ok" if sentry else "warn", "SENTRY_DSN", "set" if sentry else "missing: errors will only reach the host's logs"))

    base = env.get("APP_BASE_URL", "")
    origins = [o.strip().rstrip("/") for o in env.get("CORS_ORIGINS", "").split(",") if o.strip()]
    if base and base.rstrip("/") not in origins:
        add(("fail", "APP_BASE_URL", "is not listed in CORS_ORIGINS"))
    ip_header = env.get("CLIENT_IP_HEADER", "").strip().lower()
    if ip_header == "cf-connecting-ip":
        # Render (and any host behind Cloudflare): Cloudflare sets this header to the visitor's
        # address and refuses requests that try to send their own (error 1000).
        add(("ok", "CLIENT_IP_HEADER", "cf-connecting-ip (set by Cloudflare, e.g. on Render)"))
    elif ip_header not in {"", "x-forwarded-for", "x-real-ip", "x-vercel-forwarded-for"}:
        add(("warn", "CLIENT_IP_HEADER", "unusual header; check that your host sets and overwrites it"))
    sender = env.get("EMAIL_FROM", "")
    if sender and ("resend.dev" in sender):
        add(("fail" if environment == "production" else "warn", "EMAIL_FROM",
             "uses Resend's test domain: it can only send to your own Resend account address"))
    admin = env.get("ADMIN_NOTIFICATION_EMAIL", "").strip()
    if admin:
        add(("ok", "ADMIN_NOTIFICATION_EMAIL", "set: registration and verification notices are on"))
    else:
        add(("warn", "ADMIN_NOTIFICATION_EMAIL", "empty: no admin notices for new registrations"))
    if sender and environment == "production" and "@mail.thestartupvaluation.com" not in sender:
        add(("warn", "EMAIL_FROM", "is not on mail.thestartupvaluation.com, the domain verified in Resend"))
    for key in sorted(SECRET_KEYS & env.keys()):
        add(("ok", key, "set (value not shown)") if env[key] else ("warn", key, "empty"))
    if s is not None and s.DEBUG:
        add(("fail", "DEBUG", "must be false"))
    return out


def connect_checks(send_test_event: bool) -> list[tuple[str, str, str]]:
    import asyncio  # noqa: PLC0415
    from database.session import check_database  # noqa: PLC0415

    out = []
    report = asyncio.run(check_database(10))
    if report["database"] != "ok":
        out.append(("fail", "Database connection", report["database"]))
    else:
        out.append(("ok", "Database connection", f"{report.get('latency_ms')} ms"))
        missing = report.get("missing") or []
        out.append(("ok" if not missing else "fail", "Schema", "complete" if not missing else f"missing {len(missing)} item(s)"))
        out.append(("ok" if report.get("migration") else "warn", "Alembic revision", str(report.get("migration"))))
    if send_test_event:
        from core.observability import init_sentry  # noqa: PLC0415
        if init_sentry():
            import sentry_sdk  # noqa: PLC0415
            event_id = sentry_sdk.capture_message("Startup Valuation configuration check (test event)", level="info")
            sentry_sdk.flush(timeout=10)
            out.append(("ok", "Sentry test event", f"sent, event id {event_id}"))
        else:
            out.append(("warn", "Sentry test event", "SENTRY_DSN not set"))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--environment", default="production")
    parser.add_argument("--connect", action="store_true")
    parser.add_argument("--send-test-event", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    env = load_env_file(args.env_file) if args.env_file else dict(os.environ)
    results = checks(env, args.environment)
    if args.connect and not any(level == "fail" and name == "Settings validation" for level, name, _ in results):
        results += connect_checks(args.send_test_event)
    if args.json:
        print(json.dumps([{"level": l, "check": c, "detail": d} for l, c, d in results], indent=2))
    else:
        for level, name, detail in results:
            print(f"[{level.upper():4}] {name}: {detail}")
    failed = sum(1 for level, *_ in results if level == "fail")
    print(f"\n{failed} blocking problem(s).")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
