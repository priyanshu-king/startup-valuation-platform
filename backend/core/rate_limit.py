"""Shared authentication abuse controls (Phase 4A).

Counters live in the application database (``rate_limit_buckets``), so every
API instance — several serverless functions or several servers — sees the
same counts. The previous in-memory limiter counted per process, which
serverless hosting splits across many instances.

Fixed windows: a key's count resets when its window ends. Writes use one
atomic upsert, so concurrent requests on different instances cannot lose
increments. Counters are committed immediately, so a request that then fails
(wrong password, validation error) still counts.
"""

from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import case, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.client_ip import client_ip
from core.config import settings
from database.session import get_db
from models.security import RateLimitBucket


@dataclass(frozen=True)
class Hit:
    count: int
    limit: int
    retry_after: int

    @property
    def exceeded(self) -> bool:
        return self.count > self.limit


def _clock() -> float:
    """Current time; a separate function so tests can pin the window."""
    return time.time()


def email_key(email: str) -> str:
    """Rate-limit keys never store an email address in plain text."""
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:32]


def _insert(db: AsyncSession):
    name = db.get_bind().dialect.name
    if name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:  # pragma: no cover - only SQLite and PostgreSQL are supported
        raise RuntimeError(f"Rate limiting does not support the {name} database.")
    return insert


async def hit(db: AsyncSession, key: str, limit: int, window_seconds: int, now: float | None = None) -> Hit:
    """Count one event for ``key`` and return the count in the current window."""
    now = _clock() if now is None else now
    window = int(now // window_seconds)
    reset_at = (window + 1) * window_seconds
    insert = _insert(db)
    stmt = insert(RateLimitBucket).values(key=key, window=window, count=1, reset_at=reset_at)
    stmt = stmt.on_conflict_do_update(
        index_elements=[RateLimitBucket.key],
        set_={
            "count": case((RateLimitBucket.window == window, RateLimitBucket.count + 1), else_=1),
            "window": window,
            "reset_at": reset_at,
        },
    )
    await db.execute(stmt)
    count = await db.scalar(select(RateLimitBucket.count).where(RateLimitBucket.key == key))
    return Hit(count=int(count or 1), limit=limit, retry_after=max(1, math.ceil(reset_at - now)))


async def peek(db: AsyncSession, key: str, window_seconds: int, now: float | None = None) -> tuple[int, int]:
    """Current count for ``key`` (0 when its window has ended) and seconds until reset."""
    now = _clock() if now is None else now
    row = await db.get(RateLimitBucket, key)
    if row is None or row.window != int(now // window_seconds):
        return 0, 0
    return row.count, max(1, math.ceil(row.reset_at - now))


async def clear(db: AsyncSession, key: str) -> None:
    await db.execute(delete(RateLimitBucket).where(RateLimitBucket.key == key))


def too_many(message: str, retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=message,
        headers={"Retry-After": str(retry_after)},
    )


def wait_text(seconds: int) -> str:
    if seconds < 90:
        return "a minute"
    return f"{math.ceil(seconds / 60)} minutes"


def ip_limit(scope: str, limit: int, window_seconds: int = 60):
    """Dependency: at most ``limit`` requests per client IP per window for ``scope``."""

    async def dependency(request: Request, db: Annotated[AsyncSession, Depends(get_db)]) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return
        result = await hit(db, f"{scope}:ip:{client_ip(request)}", limit, window_seconds)
        await db.commit()
        if result.exceeded:
            raise too_many(f"Too many attempts. Wait {wait_text(result.retry_after)} before trying again.",
                           result.retry_after)

    return Depends(dependency)
