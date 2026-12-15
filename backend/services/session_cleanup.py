"""Remove records that can no longer be used (Phase 4A).

Only three kinds of row are ever removed, and only once they are dead:
* sessions past ``expires_at`` (they are already refused at sign-in checks);
* email tokens that expired or were used more than a day ago;
* rate-limit counters whose window has ended.
Users, workspace data and live sessions are never touched.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.security import AccountToken, AuthSession, RateLimitBucket

_last_run = 0.0
OPPORTUNISTIC_INTERVAL_SECONDS = 600


def _conditions(now: datetime):
    token_cutoff = now - timedelta(days=1)
    return {
        "expired_sessions": (AuthSession, AuthSession.expires_at <= now),
        "dead_email_tokens": (AccountToken, or_(AccountToken.expires_at <= token_cutoff,
                                                AccountToken.used_at <= token_cutoff)),
        "ended_rate_limit_windows": (RateLimitBucket, RateLimitBucket.reset_at <= int(now.timestamp())),
    }


async def purge_expired(db: AsyncSession, now: datetime | None = None, dry_run: bool = False) -> dict[str, int]:
    now = now or datetime.now(timezone.utc)
    counts: dict[str, int] = {}
    for name, (model, condition) in _conditions(now).items():
        if dry_run:
            counts[name] = int(await db.scalar(select(func.count()).select_from(model).where(condition)) or 0)
        else:
            result = await db.execute(delete(model).where(condition).execution_options(synchronize_session=False))
            counts[name] = int(result.rowcount or 0)
    return counts


async def maybe_purge(db: AsyncSession) -> dict[str, int] | None:
    """Run a purge at most once per interval per API instance (called after sign-in)."""
    global _last_run
    if time.monotonic() - _last_run < OPPORTUNISTIC_INTERVAL_SECONDS:
        return None
    _last_run = time.monotonic()
    return await purge_expired(db)
