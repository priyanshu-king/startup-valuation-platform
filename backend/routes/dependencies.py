"""Authentication and CSRF dependencies for private API routes."""

from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from database.session import get_db
from core.security import hash_session_token, verify_csrf_token
from core.config import settings
from models.security import AuthSession, User

SESSION_COOKIE = "valuation_session"


async def get_current_session(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthSession:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in is required.")
    session = await db.get(AuthSession, hash_session_token(token))
    if session is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session is invalid or expired.")

    expiry = session.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if expiry <= datetime.now(timezone.utc):
        await db.delete(session)
        # Commit now: the 401 below makes the request's session roll back, which
        # previously left every expired session row in place.
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session is invalid or expired.")
    now = datetime.now(timezone.utc)
    last_seen = session.last_seen_at
    if last_seen is not None and last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=timezone.utc)
    if last_seen is None or now - last_seen > timedelta(minutes=5):  # throttled to avoid a write per request
        session.last_seen_at = now
    return session


async def get_current_user(
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    user = await db.get(User, session.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session is invalid or expired.")
    return user


async def require_csrf(
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> None:
    csrf_token = request.headers.get("x-csrf-token", "")
    if not verify_csrf_token(csrf_token, session.csrf_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed.")


async def require_trusted_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin:
        return
    if origin.rstrip("/") in {o.rstrip("/") for o in settings.cors_origins_list}:
        return

    # Same-origin requests are always trusted. This keeps preview deployments
    # and custom domains working without listing every generated URL, while
    # still rejecting requests that originate from another site.
    host = request.headers.get("host", "")
    same_origin = f"{request.url.scheme}://{host}"
    if origin.rstrip("/") == same_origin.rstrip("/"):
        return

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Request origin is not allowed.")


def is_user_admin(user: User) -> bool:
    """Explicit admin check: database flag or ADMIN_EMAILS allowlist only.

    Never grants admin access from ADMIN_NOTIFICATION_EMAIL.
    """
    if bool(getattr(user, "is_admin", False)):
        return True
    email = (user.email or "").strip().lower()
    return bool(email and email in settings.admin_emails_set)


async def require_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if not is_user_admin(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access is required.",
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
CurrentAdmin = Annotated[User, Depends(require_admin)]
CurrentSession = Annotated[AuthSession, Depends(get_current_session)]
CsrfProtected = Annotated[None, Depends(require_csrf)]
