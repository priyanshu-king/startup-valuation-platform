"""Phase 4B: readiness check, request IDs, Sentry scrubbing, pooler-safe connections,
backup/restore tooling and the production configuration checker.

The backup round-trip test needs a PostgreSQL server where it may create and drop
two scratch databases: set PG_BACKUP_TEST_URL (for example
postgresql://pg@localhost:55432/postgres). Without it that test is skipped.
"""

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine

import database.session as db_session
from core import observability
from core.config import Settings, settings
from main import app

BACKEND = Path(__file__).resolve().parents[1]


def client(**headers):
    return AsyncClient(transport=ASGITransport(app=app, client=("192.0.2.44", 1)), base_url="http://test", headers=headers)


@pytest.fixture(autouse=True)
def fresh_schema_cache():
    db_session._schema_checked_at = None
    db_session._schema_cache = {}
    yield
    db_session._schema_checked_at = None
    db_session._schema_cache = {}


# ── Readiness ───────────────────────────────────────────────────────────────

def test_expected_migration_is_the_alembic_head():
    revisions, parents = set(), set()
    for path in (BACKEND / "alembic" / "versions").glob("*.py"):
        text = path.read_text()
        revisions.add(re.search(r'^revision = "([^"]+)"', text, re.M).group(1))
        down = re.search(r'^down_revision = "([^"]+)"', text, re.M)
        if down:
            parents.add(down.group(1))
    assert revisions - parents == {db_session.EXPECTED_MIGRATION}


@pytest.mark.asyncio
async def test_ready_when_database_answers_and_schema_is_complete(signed_in, monkeypatch):
    await signed_in()
    monkeypatch.setattr(db_session, "engine", signed_in.sessions.kw["bind"])
    async with client() as c:
        response = await c.get("/api/health/ready")
    body = response.json()
    assert response.status_code == 200, body
    assert body["status"] == "ok" and body["database"] == "ok" and body["schema"] == "ok"
    assert isinstance(body["latency_ms"], int) and body["expected_migration"] == db_session.EXPECTED_MIGRATION
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.asyncio
async def test_not_ready_when_tables_are_missing_and_names_stay_private(monkeypatch, caplog):
    empty = create_async_engine("sqlite+aiosqlite:///:memory:")
    monkeypatch.setattr(db_session, "engine", empty)
    with caplog.at_level(logging.WARNING):
        async with client() as c:
            response = await c.get("/api/health/ready")
    body = response.json()
    assert response.status_code == 503 and body["schema"] == "incomplete" and body["missing_count"] > 10
    assert "users" not in json.dumps(body)              # table names are logged, not returned
    assert "users" in caplog.text
    await empty.dispose()


@pytest.mark.asyncio
async def test_not_ready_when_database_is_unreachable_without_leaking_details(monkeypatch, tmp_path):
    broken = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/no/such/dir/db.sqlite")
    monkeypatch.setattr(db_session, "engine", broken)
    async with client() as c:
        response = await c.get("/api/health/ready")
    body = response.json()
    assert response.status_code == 503 and body["status"] == "unavailable" and body["database"] == "unreachable"
    assert str(tmp_path) not in response.text
    await broken.dispose()


@pytest.mark.asyncio
async def test_slow_database_reports_timeout(monkeypatch):
    class Slow:
        def connect(self):
            class Ctx:
                async def __aenter__(self_inner):
                    await asyncio.sleep(1)
                async def __aexit__(self_inner, *a):
                    return False
            return Ctx()

    monkeypatch.setattr(db_session, "engine", Slow())
    assert await db_session.check_database(0.05) == {"database": "timeout"}


@pytest.mark.asyncio
async def test_liveness_endpoint_is_unchanged_and_needs_no_database():
    async with client() as c:
        body = (await c.get("/api/health")).json()
    assert set(body) == {"status", "service", "uptime_seconds", "timestamp"} and body["status"] == "ok"


# ── Request IDs and logging ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_request_ids_are_echoed_only_when_safe():
    async with client() as c:
        good = await c.get("/api/health", headers={"X-Request-ID": "support-ticket-1234"})
        evil = await c.get("/api/health", headers={"X-Request-ID": "x\r\nFAKE LOG LINE"[:12] + "a" * 80})
        none = await c.get("/api/health")
    assert good.headers["x-request-id"] == "support-ticket-1234"
    assert re.fullmatch(r"[0-9a-f]{12}", evil.headers["x-request-id"])
    assert re.fullmatch(r"[0-9a-f]{12}", none.headers["x-request-id"])


@pytest.mark.asyncio
async def test_log_lines_during_a_request_carry_its_id(caplog):
    probe = logging.getLogger("startup_valuation.test")

    async def noisy():
        probe.warning("inside the request")
        raise RuntimeError("boom for the log test")

    app.add_api_route("/api/__phase4b_log_probe", noisy)
    try:
        with caplog.at_level(logging.WARNING):
            async with client() as c:
                response = await c.get("/api/__phase4b_log_probe", headers={"X-Request-ID": "trace-abc-123"})
    finally:
        app.router.routes = [r for r in app.router.routes if getattr(r, "path", "") != "/api/__phase4b_log_probe"]
    assert response.status_code == 500 and response.json()["request_id"] == "trace-abc-123"
    ids = {getattr(r, "request_id", None) for r in caplog.records if "inside the request" in r.getMessage()
           or "Unhandled error" in r.getMessage()}
    assert ids == {"trace-abc-123"}
    assert "boom for the log test" not in response.text


def test_log_format_includes_the_request_id():
    root = logging.getLogger()
    assert any(isinstance(f, observability.RequestIdFilter) for h in root.handlers for f in h.filters)
    assert "%(request_id)s" in observability.LOG_FORMAT


# ── Sentry ──────────────────────────────────────────────────────────────────

def test_sentry_events_are_scrubbed_of_personal_and_financial_data():
    event = {
        "request": {
            "url": "https://app.example.com/api/auth/password-reset/confirm?token=abc#frag",
            "headers": {"Cookie": "valuation_session=secret", "X-CSRF-Token": "csrf", "Authorization": "Bearer x",
                        "User-Agent": "Mozilla"},
            "data": {"password": "hunter2-hunter2", "openingCash": 5_000_000},
            "cookies": {"valuation_session": "secret"},
            "query_string": "token=abc",
        },
        "user": {"id": 7, "email": "founder@example.com", "ip_address": "203.0.113.9"},
    }
    cleaned = observability.scrub_event(event)
    text = json.dumps(cleaned)
    for secret in ("secret", "csrf", "Bearer", "hunter2", "5000000", "token=abc", "founder@example.com", "203.0.113.9"):
        assert secret not in text, secret
    assert cleaned["request"]["url"] == "https://app.example.com/api/auth/password-reset/confirm"
    assert cleaned["user"] == {"id": 7} and cleaned["request"]["headers"]["User-Agent"] == "Mozilla"


@pytest.mark.asyncio
async def test_unhandled_errors_reach_sentry_with_the_request_id_and_no_body(monkeypatch):
    import sentry_sdk
    from sentry_sdk.transport import Transport

    sent = []

    class Capture(Transport):
        def capture_envelope(self, envelope):
            sent.extend(item.payload.json for item in envelope.items if item.payload.json)

    sentry_sdk.init(dsn="https://public@o0.ingest.example.invalid/1", transport=Capture, before_send=observability.scrub_event,
                    send_default_pii=False, max_request_body_size="never", traces_sample_rate=0,
                    include_local_variables=False)
    monkeypatch.setattr(observability, "_sentry_enabled", True)

    async def failing():
        raise ValueError("sentry probe failure")

    app.add_api_route("/api/__phase4b_sentry_probe", failing, methods=["POST"])
    try:
        async with client(Cookie="valuation_session=top-secret") as c:
            response = await c.post("/api/__phase4b_sentry_probe", json={"password": "do-not-send-this"},
                                    headers={"X-Request-ID": "sentry-req-0001"})
        sentry_sdk.flush()
    finally:
        app.router.routes = [r for r in app.router.routes if getattr(r, "path", "") != "/api/__phase4b_sentry_probe"]
        sentry_sdk.init(dsn=None)
    assert response.status_code == 500
    events = [e for e in sent if e.get("exception")]
    assert len(events) == 1, "expected exactly one event (no duplicate from the log line)"
    frames = [f for v in events[0]["exception"]["values"] for f in (v.get("stacktrace") or {}).get("frames", [])]
    assert frames and all("vars" not in f for f in frames)       # local variables are never sent
    for value in events[0]["exception"]["values"]:      # source-code context lines are not data
        for frame in (value.get("stacktrace") or {}).get("frames", []):
            for key in ("pre_context", "context_line", "post_context", "vars"):
                frame.pop(key, None)
    text = json.dumps(events)
    assert "sentry probe failure" in text and "sentry-req-0001" in text
    assert "top-secret" not in text and "do-not-send-this" not in text
    assert events[0]["tags"]["request_id"] == "sentry-req-0001"


def test_sentry_is_off_without_a_dsn_and_settings_are_validated():
    from pydantic import ValidationError
    assert settings.SENTRY_DSN.get_secret_value() == "" and observability.init_sentry() is False
    for bad in ({"SENTRY_DSN": "http://key@sentry.example.com/1"}, {"SENTRY_TRACES_SAMPLE_RATE": 1.5},
                {"DATABASE_SSL_MODE": "verify-full"}, {"DATABASE_SSL_MODE": "disable"}, {"LOG_LEVEL": "LOUD"}):
        with pytest.raises(ValidationError):
            Settings(**bad)
    assert "dsnsecret" not in repr(Settings(SENTRY_DSN="https://dsnsecret@o1.ingest.sentry.io/2"))


# ── Connection settings for the Supabase transaction pooler ─────────────────

def test_pooler_safe_connection_arguments():
    args = db_session._postgres_connect_args("postgresql+asyncpg://u:p@aws-0-ap-south-1.pooler.supabase.com:6543/postgres")
    assert args["statement_cache_size"] == 0 and args["prepared_statement_cache_size"] == 0
    names = {args["prepared_statement_name_func"]() for _ in range(50)}
    assert len(names) == 50                         # unique statement names: safe with transaction pooling
    assert args["ssl"] == "require"
    local = db_session._postgres_connect_args("postgresql+asyncpg://pg@localhost:5432/x")
    assert "ssl" not in local


def test_verify_full_builds_a_certificate_checking_context(monkeypatch, tmp_path):
    import ssl
    import certifi
    monkeypatch.setattr(settings, "DATABASE_SSL_MODE", "verify-full")
    monkeypatch.setattr(settings, "DATABASE_SSL_ROOT_CERT", certifi.where())
    context = db_session._postgres_connect_args("postgresql+asyncpg://u:p@db.example.com:5432/x")["ssl"]
    assert isinstance(context, ssl.SSLContext) and context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED


# ── Backup tooling ──────────────────────────────────────────────────────────

def test_backup_helpers_never_reveal_credentials():
    sys.path.insert(0, str(BACKEND / "scripts"))
    import pg_backup
    url = "postgresql://postgres.ref:S3cr3t%21pw@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    assert pg_backup.describe(url) == "aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    assert pg_backup.parts(url)["password"] == "S3cr3t!pw"
    env = pg_backup.libpq_env(url)
    assert env["PGSSLMODE"] == "require" and env["PGPASSWORD"] == "S3cr3t!pw"
    assert pg_backup.same_database(url, url.replace("S3cr3t%21pw", "other"))
    assert not pg_backup.same_database(url, url.replace("/postgres", "/restore_check"))


def test_backup_refuses_the_transaction_pooler(monkeypatch, capsys):
    sys.path.insert(0, str(BACKEND / "scripts"))
    import pg_backup
    monkeypatch.setenv("POOLER_URL", "postgresql://u:topsecretpw@aws-0.pooler.supabase.com:6543/postgres")
    assert pg_backup.main(["backup", "--out", "/tmp/never.dump", "--source-env", "POOLER_URL"]) == 1
    out = capsys.readouterr().out
    assert "transaction pooler" in out and "topsecretpw" not in out


@pytest.mark.skipif(not os.environ.get("PG_BACKUP_TEST_URL") or not shutil.which("pg_dump"),
                    reason="needs PG_BACKUP_TEST_URL and PostgreSQL client tools")
def test_backup_restore_verify_round_trip(tmp_path):
    admin = os.environ["PG_BACKUP_TEST_URL"]
    base = admin.rsplit("/", 1)[0]
    suffix = uuid.uuid4().hex[:8]
    source, target, other = (f"{base}/bk_src_{suffix}", f"{base}/bk_dst_{suffix}", f"{base}/bk_dst2_{suffix}")

    async def admin_sql(statements):
        engine = create_async_engine(admin.replace("postgresql://", "postgresql+asyncpg://"), isolation_level="AUTOCOMMIT")
        from sqlalchemy import text
        async with engine.connect() as conn:
            for statement in statements:
                await conn.execute(text(statement))
        await engine.dispose()

    names = [f"bk_src_{suffix}", f"bk_dst_{suffix}", f"bk_dst2_{suffix}"]
    asyncio.run(admin_sql([f'CREATE DATABASE "{n}"' for n in names]))
    try:
        env = {**os.environ, "MIGRATION_DATABASE_URL": source, "DATABASE_URL": source, "RESTORE_DATABASE_URL": target,
               "OTHER_TARGET": other, "STAGING_QA_EMAIL": "roundtrip@example.com", "STAGING_QA_PASSWORD": "roundtrip-pass-2026"}
        run = lambda *a: subprocess.run([sys.executable, *a], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=300)  # noqa: E731
        assert run("-m", "alembic", "-c", "../alembic.ini", "upgrade", "head").returncode == 0
        assert run("scripts/seed_staging.py", "--staging").returncode == 0
        dump = tmp_path / "roundtrip.dump"
        backup = run("scripts/pg_backup.py", "backup", "--out", str(dump))
        assert backup.returncode == 0, backup.stdout + backup.stderr
        assert "roundtrip-pass" not in backup.stdout and "@" not in json.loads(backup.stdout)["source"]
        assert oct(dump.stat().st_mode)[-3:] == "600"
        assert run("scripts/pg_backup.py", "restore", "--file", str(dump)).returncode == 0
        verify = run("scripts/pg_backup.py", "verify", "--file", str(dump), "--app-check",
                     "--login-email-env", "STAGING_QA_EMAIL", "--login-password-env", "STAGING_QA_PASSWORD")
        result = json.loads(verify.stdout)
        assert verify.returncode == 0 and result["ok"], result
        assert result["app_check"]["login_status"] == 200 and result["migration"] == db_session.EXPECTED_MIGRATION
        again = run("scripts/pg_backup.py", "restore", "--file", str(dump))          # target no longer empty
        assert again.returncode == 1 and "empty database" in again.stdout
        into_source = run("scripts/pg_backup.py", "restore", "--file", str(dump), "--target-env", "DATABASE_URL")
        assert into_source.returncode == 1 and "separate, empty database" in into_source.stdout
        dump.write_bytes(dump.read_bytes() + b"x")                                    # tampered file
        tampered = run("scripts/pg_backup.py", "restore", "--file", str(dump), "--target-env", "OTHER_TARGET")
        assert tampered.returncode == 1 and "checksum" in tampered.stdout
    finally:
        asyncio.run(admin_sql([f'DROP DATABASE IF EXISTS "{n}" WITH (FORCE)' for n in names]))


# ── Production configuration checker ───────────────────────────────────────

GOOD_ENV = """ENVIRONMENT=production
DEBUG=false
DATABASE_URL=postgresql://postgres.ref:PW_SHOULD_NOT_PRINT@aws-0-ap-south-1.pooler.supabase.com:6543/postgres
MIGRATION_DATABASE_URL=postgresql://postgres.ref:PW_SHOULD_NOT_PRINT@aws-0-ap-south-1.pooler.supabase.com:5432/postgres
CORS_ORIGINS=https://app.example.com
APP_BASE_URL=https://app.example.com
EMAIL_PROVIDER=resend
RESEND_API_KEY=re_KEY_SHOULD_NOT_PRINT
EMAIL_FROM=Startup Valuation <no-reply@example.com>
CLIENT_IP_HEADER=x-forwarded-for
SENTRY_DSN=https://DSN_SHOULD_NOT_PRINT@o0.ingest.sentry.io/0
"""


def run_checker(tmp_path, content: str):
    path = tmp_path / "production.env"
    path.write_text(content)
    clean = {k: v for k, v in os.environ.items() if k in {"PATH", "HOME", "SYSTEMROOT", "TEMP", "TMP"}}
    return subprocess.run([sys.executable, "scripts/check_production_config.py", "--env-file", str(path)],
                          cwd=BACKEND, env=clean, capture_output=True, text=True, timeout=60)


def test_config_checker_passes_a_complete_production_setup_without_printing_secrets(tmp_path):
    result = run_checker(tmp_path, GOOD_ENV)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SHOULD_NOT_PRINT" not in result.stdout + result.stderr
    assert "0 blocking problem(s)" in result.stdout


def test_config_checker_accepts_cloudflare_client_ip_header_for_render(tmp_path):
    result = run_checker(tmp_path, GOOD_ENV.replace("CLIENT_IP_HEADER=x-forwarded-for", "CLIENT_IP_HEADER=cf-connecting-ip"))
    assert result.returncode == 0, result.stdout + result.stderr
    line = next(l for l in result.stdout.splitlines() if "CLIENT_IP_HEADER" in l)
    assert line.startswith("[OK") and "cf-connecting-ip" in line and "unusual" not in line
    assert "SHOULD_NOT_PRINT" not in result.stdout


def test_config_checker_still_warns_about_an_unknown_client_ip_header(tmp_path):
    result = run_checker(tmp_path, GOOD_ENV.replace("CLIENT_IP_HEADER=x-forwarded-for", "CLIENT_IP_HEADER=x-made-up-ip"))
    assert result.returncode == 0
    assert "[WARN] CLIENT_IP_HEADER: unusual header" in result.stdout


@pytest.mark.parametrize("change,expected", [
    (("CLIENT_IP_HEADER=x-forwarded-for", "CLIENT_IP_HEADER="), "CLIENT_IP_HEADER"),
    (("5432/postgres", "6543/postgres"), "transaction pooler"),
    (("APP_BASE_URL=https://app.example.com", "APP_BASE_URL=https://other.example.com"), "CORS_ORIGINS"),
    (("DATABASE_URL=postgresql://postgres.ref:PW_SHOULD_NOT_PRINT@aws-0-ap-south-1.pooler.supabase.com:6543/postgres",
      "DATABASE_URL=sqlite:///./data/x.db"), "SQLite"),
    (("EMAIL_FROM=Startup Valuation <no-reply@example.com>", "EMAIL_FROM=onboarding@resend.dev"), "test domain"),
])
def test_config_checker_blocks_unsafe_setups(tmp_path, change, expected):
    result = run_checker(tmp_path, GOOD_ENV.replace(*change))
    assert result.returncode == 1 and expected in result.stdout, result.stdout
    assert "SHOULD_NOT_PRINT" not in result.stdout
