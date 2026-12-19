"""Shared fixtures for the newer API test modules.

``signed_in`` returns a factory that registers a fresh user (unique email and
client IP, so auth rate limits never interfere) on an isolated in-memory
database and yields an ``AsyncClient`` carrying that user's session cookie and
CSRF header.
"""

import itertools
import os
import sys

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from database.session import get_db  # noqa: E402
from main import app  # noqa: E402
from models.base import Base  # noqa: E402

TEST_PASSWORD = "shared-test-password-2026"


@pytest.fixture(autouse=True)
def _never_touch_configured_databases(monkeypatch):
    """Tests use only their own databases (in-memory SQLite or TEST_DATABASE_URL).

    A MIGRATION_DATABASE_URL inherited from the environment (for example from a
    staging configuration) would make the Alembic tests migrate that database,
    so it is blanked for every test. Email and Sentry are switched off too.
    """
    from pydantic import SecretStr
    from core.config import settings
    monkeypatch.setattr(settings, "MIGRATION_DATABASE_URL", SecretStr(""))
    monkeypatch.setattr(settings, "SENTRY_DSN", SecretStr(""))
    monkeypatch.setattr(settings, "RESEND_API_KEY", SecretStr(""))
    monkeypatch.setattr(settings, "ADMIN_NOTIFICATION_EMAIL", "")   # never email a real admin inbox from tests
    if settings.EMAIL_PROVIDER.lower() == "resend":
        monkeypatch.setattr(settings, "EMAIL_PROVIDER", "memory")
    for name in ("MIGRATION_DATABASE_URL", "RESTORE_DATABASE_URL", "STAGING_TEST_DATABASE_URL", "SENTRY_DSN", "RESEND_API_KEY",
                 "ADMIN_NOTIFICATION_EMAIL"):
        monkeypatch.delenv(name, raising=False)
_counter = itertools.count(1)


@pytest_asyncio.fixture
async def signed_in():
    import models  # noqa: F401

    # TEST_DATABASE_URL (optional) runs these API tests against another database, e.g. a local
    # PostgreSQL, to check production compatibility. Each test starts from empty tables.
    test_url = os.environ.get("TEST_DATABASE_URL")
    if test_url:
        from sqlalchemy.pool import NullPool
        from database.session import normalise_database_url
        engine = create_async_engine(normalise_database_url(test_url), poolclass=NullPool)
    else:
        engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool,
        )
    sessions = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        if test_url:
            await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    async def override_get_db():
        async with sessions() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db
    clients: list[AsyncClient] = []

    async def make(email: str | None = None, password: str = TEST_PASSWORD) -> AsyncClient:
        n = next(_counter)
        client = AsyncClient(
            transport=ASGITransport(app=app, client=(f"10.{n // 250 % 250}.{n % 250}.7", 40000)),
            base_url="http://test",
        )
        clients.append(client)
        response = await client.post("/api/auth/register", json={
            "email": email or f"user{n}@example.com", "password": password, "display_name": "Test Founder",
        })
        assert response.status_code == 201, response.text
        client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        client.user = response.json()["user"]  # type: ignore[attr-defined]
        return client

    make.sessions = sessions  # type: ignore[attr-defined]
    yield make
    for client in clients:
        await client.aclose()
    app.dependency_overrides.pop(get_db, None)
    await engine.dispose()
