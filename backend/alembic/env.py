"""Alembic environment.

Uses the same async drivers and URL normalisation as the application
(``aiosqlite`` locally, ``asyncpg`` for hosted PostgreSQL), so migrations work
with exactly the ``DATABASE_URL`` the API uses — no extra sync driver needed.
"""

import asyncio
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.config import settings  # noqa: E402
from database.session import (  # noqa: E402
    _DATABASE_URL as _APP_DATABASE_URL,
    _postgres_connect_args,
    normalise_database_url,
    resolve_sqlite_path,
)
from models import Base  # noqa: E402,F401

# MIGRATION_DATABASE_URL (optional) points migrations at a session-level connection —
# on Supabase the session pooler or direct connection — while the app itself uses the
# transaction pooler. Falls back to DATABASE_URL. The URL is never printed.
_override = settings.MIGRATION_DATABASE_URL.get_secret_value()
_DATABASE_URL = resolve_sqlite_path(normalise_database_url(_override)) if _override else _APP_DATABASE_URL
_IS_SQLITE = _DATABASE_URL.startswith("sqlite")

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=_DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_as_batch=_IS_SQLITE,
    )
    with context.begin_transaction():
        context.run_migrations()


def _run_sync(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        render_as_batch=_IS_SQLITE,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    connectable = create_async_engine(
        _DATABASE_URL,
        poolclass=NullPool,
        connect_args={} if _IS_SQLITE else _postgres_connect_args(_DATABASE_URL),
    )
    async with connectable.connect() as connection:
        await connection.run_sync(_run_sync)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
