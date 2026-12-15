"""Single-use, hashed email tokens (password reset and email verification).

* The raw token (256 bits from ``secrets``) appears only in the email link;
  the database keeps its SHA-256 hash.
* Issuing a token retires every earlier unused token of the same purpose for
  that user, so only the newest link works.
* Consuming is one conditional UPDATE (unused, not expired, right purpose),
  so two simultaneous uses cannot both succeed.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import hash_session_token
from models.security import AccountToken, User

PASSWORD_RESET = "password_reset"
VERIFY_EMAIL = "verify_email"


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def issue(db: AsyncSession, user: User, purpose: str, lifetime: timedelta) -> str:
    now = _now()
    await db.execute(
        update(AccountToken)
        .where(AccountToken.user_id == user.id, AccountToken.purpose == purpose, AccountToken.used_at.is_(None))
        .values(used_at=now)
    )
    raw = secrets.token_urlsafe(32)
    db.add(AccountToken(
        token_hash=hash_session_token(raw), user_id=user.id, purpose=purpose, email=user.email,
        created_at=now, expires_at=now + lifetime,
    ))
    await db.flush()
    return raw


async def consume(db: AsyncSession, raw: str, purpose: str) -> User | None:
    """Mark the token used and return its user, or ``None`` if it is invalid,
    expired, already used, for another purpose, or issued to an old address."""
    if not raw or len(raw) > 200:
        return None
    token_hash = hash_session_token(raw)
    now = _now()
    result = await db.execute(
        update(AccountToken)
        .where(AccountToken.token_hash == token_hash, AccountToken.purpose == purpose,
               AccountToken.used_at.is_(None), AccountToken.expires_at > now)
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        return None
    token = await db.scalar(select(AccountToken).where(AccountToken.token_hash == token_hash))
    user = await db.get(User, token.user_id) if token else None
    if user is None or user.email != token.email:
        return None
    return user


async def retire_all(db: AsyncSession, user_id: int, purpose: str) -> None:
    await db.execute(
        update(AccountToken)
        .where(AccountToken.user_id == user_id, AccountToken.purpose == purpose, AccountToken.used_at.is_(None))
        .values(used_at=_now())
    )
