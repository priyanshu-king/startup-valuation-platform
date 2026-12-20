"""
Database Session & Initialization
===================================
Provides:
- AsyncEngine and AsyncSession factory
- init_db() — creates all tables on startup
- get_db() — FastAPI dependency for request-scoped sessions

Local development uses SQLite (``sqlite+aiosqlite``); production can point
``DATABASE_URL`` at a hosted PostgreSQL instance (Neon, Supabase, Vercel
Postgres, …). Both drivers are supported transparently.
"""

import asyncio
import logging
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from core.config import settings

logger = logging.getLogger(__name__)

# ─── URL Normalisation ──────────────────────────────────────────────────────

_LOCAL_HOSTS = {"", "localhost", "127.0.0.1", "::1"}


def normalise_database_url(raw_url: str) -> str:
    """Return an async-driver SQLAlchemy URL for SQLite or PostgreSQL.

    Accepts the plain URLs handed out by hosting providers
    (``postgres://…``, ``postgresql://…``, ``sqlite:///…``) and rewrites
    them to the async driver equivalents (``asyncpg`` / ``aiosqlite``).
    """
    url = (raw_url or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]
    if url.startswith("sqlite:///"):
        url = url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
    return url


_BACKEND_DIR = Path(__file__).resolve().parents[1]


def resolve_sqlite_path(url: str) -> str:
    """Anchor relative SQLite paths to the backend directory.

    ``sqlite:///./data/startup_valuation.db`` used to depend on the shell's
    current directory, so starting the API from the repository root silently
    created a second, empty database. Relative paths now always resolve to
    ``backend/data/…``, which is where the existing database lives.
    """
    for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
        if url.startswith(prefix):
            raw_path, _, query = url[len(prefix):].partition("?")
            if raw_path and raw_path != ":memory:" and not Path(raw_path).is_absolute():
                absolute = (_BACKEND_DIR / raw_path).resolve()
                return prefix + absolute.as_posix() + (f"?{query}" if query else "")
    return url


_DATABASE_URL = resolve_sqlite_path(normalise_database_url(settings.DATABASE_URL))
_IS_SQLITE = _DATABASE_URL.startswith("sqlite")


# ─── SQLite: ensure the data directory exists ───────────────────────────────

if _IS_SQLITE:
    _db_path = _DATABASE_URL.replace("sqlite+aiosqlite:///", "", 1).split("?", 1)[0]
    if _db_path and _db_path != ":memory:":
        try:
            Path(_db_path).parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:  # read-only filesystems (serverless) must still boot /api/health
            logger.error("Cannot create the SQLite directory (%s). Set DATABASE_URL to a hosted database.", exc)
    if settings.ENVIRONMENT.lower() == "production":
        logger.warning("SQLite is configured in production. Use it only on a server with a persistent, backed-up disk; "
                       "serverless platforms lose SQLite data between invocations.")


# ─── Connection arguments ───────────────────────────────────────────────────


def _ssl_setting():
    if settings.DATABASE_SSL_MODE == "verify-full":
        import ssl  # noqa: PLC0415

        context = ssl.create_default_context(cafile=settings.DATABASE_SSL_ROOT_CERT)
        context.check_hostname = True
        context.verify_mode = ssl.CERT_REQUIRED
        return context
    return "require"


def _postgres_connect_args(url: str | None = None) -> dict:
    """Connection options that work with serverless connection poolers.

    Transaction poolers (Supabase Supavisor on port 6543, PgBouncer) hand each
    transaction to any backend connection, so asyncpg must not rely on named
    prepared statements surviving between transactions: caching is off and
    every statement gets a unique name.
    """
    host = urlsplit(
        (url or _DATABASE_URL).replace("postgresql+asyncpg://", "postgresql://", 1)
    ).hostname or ""
    args: dict = {
        # Serverless functions should not reuse prepared statements or hold
        # pooled connections between invocations (see NullPool below).
        "statement_cache_size": 0,
        "prepared_statement_cache_size": 0,
        "prepared_statement_name_func": lambda: f"__asyncpg_{uuid.uuid4().hex}__",
    }
    if host not in _LOCAL_HOSTS:
        args["ssl"] = _ssl_setting()
    return args


# ─── Engine ─────────────────────────────────────────────────────────────────
engine = create_async_engine(
    _DATABASE_URL,
    echo=False,                    # SQL parameters may contain confidential financial inputs.
    poolclass=None if _IS_SQLITE else NullPool,
    connect_args={"check_same_thread": False} if _IS_SQLITE else _postgres_connect_args(),
)

# ─── Session Factory ────────────────────────────────────────────────────────
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


# ─── Table Initialisation ───────────────────────────────────────────────────

def _literal_default(column, dialect) -> str | None:
    """Return a constant SQL DEFAULT clause for ``column`` or ``None``.

    Only constant defaults are emitted: SQLite cannot ``ADD COLUMN`` with a
    non-constant default such as ``CURRENT_TIMESTAMP``.
    """
    default = column.server_default
    if default is None:
        return None
    arg = getattr(default, "arg", None)
    if isinstance(arg, str):
        return "'" + arg.replace("'", "''") + "'"
    if arg is not None and arg.__class__.__name__ in {"False_", "True_"}:
        return "FALSE" if arg.__class__.__name__ == "False_" else "TRUE"
    if isinstance(arg, bool):
        return "TRUE" if arg else "FALSE"
    if isinstance(arg, (int, float)):
        return str(arg)
    return None


def _add_missing_columns(sync_conn) -> list[str]:
    """Add columns that exist on the ORM models but not in the database.

    ``create_all`` creates missing *tables* but never alters existing ones, so a
    database created by an older build (for example before ownership columns
    were introduced) would make every insert fail with "no such column". This
    routine is additive only: it never drops, renames or rewrites data, and it
    only adds columns that are nullable or have a constant default. Existing
    rows keep NULL ownership and stay invisible to private endpoints.
    """
    from models import base  # noqa: F401  (registers every model)

    inspector = inspect(sync_conn)
    existing_tables = set(inspector.get_table_names())
    added: list[str] = []
    preparer = sync_conn.dialect.identifier_preparer
    for table in base.Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        present = {column["name"] for column in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in present:
                continue
            default_sql = _literal_default(column, sync_conn.dialect)
            if not column.nullable and default_sql is None:
                logger.error(
                    "Cannot add NOT NULL column %s.%s without a constant default; run Alembic migrations.",
                    table.name, column.name,
                )
                continue
            ddl = (
                f"ALTER TABLE {preparer.quote(table.name)} ADD COLUMN "
                f"{preparer.quote(column.name)} {column.type.compile(dialect=sync_conn.dialect)}"
            )
            if default_sql is not None:
                ddl += f" DEFAULT {default_sql}"
                if not column.nullable:
                    ddl += " NOT NULL"
            sync_conn.exec_driver_sql(ddl)
            added.append(f"{table.name}.{column.name}")
            if column.index:
                index_name = f"ix_{table.name}_{column.name}"
                sync_conn.exec_driver_sql(
                    f"CREATE INDEX IF NOT EXISTS {preparer.quote(index_name)} "
                    f"ON {preparer.quote(table.name)} ({preparer.quote(column.name)})"
                )
    if added:
        logger.warning("Added missing database columns: %s", ", ".join(added))
    return added


async def init_db() -> None:
    """Create missing tables and add missing nullable columns (additive only)."""
    # Import all models so their metadata is registered before create_all.
    from models import base  # noqa: F401  (triggers model imports)

    async with engine.begin() as conn:
        await conn.run_sync(base.Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns)
        from services.company_service import backfill_companies  # noqa: PLC0415
        await conn.run_sync(backfill_companies)


_schema_ready = False


async def ensure_schema() -> None:
    """Initialise the schema once per process (serverless-safe).

    ``init_db`` already runs from the application lifespan. This helper makes
    the first request resilient on platforms that do not run ASGI lifespan
    events, and retries transient failures while a hosted database wakes up.
    """
    global _schema_ready
    if _schema_ready:
        return

    last_error: Exception | None = None
    for attempt in range(3):
        try:
            await init_db()
            _schema_ready = True
            return
        except Exception as exc:  # pragma: no cover - depends on remote DB
            last_error = exc
            logger.warning("Database initialisation attempt %s failed: %s", attempt + 1, exc)
            await asyncio.sleep(1 + attempt)
    assert last_error is not None
    raise last_error


# ─── FastAPI Dependency ──────────────────────────────────────────────────────

async def get_db() -> AsyncSession:  # type: ignore[override]
    """
    Yield a database session for the duration of a request,
    then close it automatically.
    """
    await ensure_schema()
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ─── Readiness check (Phase 4B) ─────────────────────────────────────────────

# Latest Alembic revision this build expects. tests/test_phase4b_ops.py keeps it in step
# with backend/alembic/versions.
EXPECTED_MIGRATION = "20261220_01"
_SCHEMA_CHECK_SECONDS = 300
_schema_checked_at: float | None = None
_schema_cache: dict = {}


def _schema_report(sync_conn) -> dict:
    from models import base  # noqa: PLC0415

    inspector = inspect(sync_conn)
    tables = set(inspector.get_table_names())
    missing: list[str] = []
    for table in base.Base.metadata.sorted_tables:
        if table.name not in tables:
            missing.append(table.name)
            continue
        present = {c["name"] for c in inspector.get_columns(table.name)}
        missing += [f"{table.name}.{c.name}" for c in table.columns if c.name not in present]
    return {"missing": missing, "has_alembic": "alembic_version" in tables}


async def check_database(timeout: float) -> dict:
    """Read-only readiness probe: connectivity, latency and schema completeness.

    Never creates or alters anything, and never returns error text (which could
    reveal hosts or credentials) — only short status words.
    """
    async def probe() -> dict:
        global _schema_checked_at, _schema_cache
        started = time.perf_counter()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            latency = round((time.perf_counter() - started) * 1000)
            if (_schema_checked_at is None or time.monotonic() - _schema_checked_at > _SCHEMA_CHECK_SECONDS
                    or _schema_cache.get("missing")):
                report = await conn.run_sync(_schema_report)
                migration = None
                if report["has_alembic"]:
                    migration = await conn.scalar(text("SELECT version_num FROM alembic_version"))
                _schema_cache = {"missing": report["missing"], "migration": migration}
                if report["missing"]:
                    logger.warning("Readiness check: schema is missing %s", ", ".join(report["missing"][:20]))
                _schema_checked_at = time.monotonic()
        return {"latency_ms": latency, **_schema_cache}

    try:
        result = await asyncio.wait_for(probe(), timeout=timeout)
    except asyncio.TimeoutError:
        return {"database": "timeout"}
    except Exception as exc:  # noqa: BLE001
        logger.warning("Readiness check: database unreachable (%s)", type(exc).__name__)
        return {"database": "unreachable"}
    return {"database": "ok", **result}

