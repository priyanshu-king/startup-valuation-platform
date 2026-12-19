"""Registration, sign-in, email verification, password reset and revocable cookie sessions."""

import logging
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from routes.dependencies import (
    CurrentSession,
    CurrentUser,
    SESSION_COOKIE,
    require_csrf,
    require_trusted_origin,
)
from core.config import settings
from core.rate_limit import clear, email_key, hit, ip_limit, peek, too_many, wait_text
from core.security import hash_session_token, new_session_tokens, password_hash
from database.session import get_db
from models.security import AuthSession, User
from schemas.auth import (
    AuthResponse,
    EmailInput,
    LoginInput,
    MessageResponse,
    PasswordResetConfirm,
    PendingVerificationResponse,
    RegisterInput,
    TokenInput,
    UserResponse,
)
from services import account_tokens
from services.email_service import (
    account_exists_email,
    admin_registration_email,
    admin_verified_email,
    notify_admin,
    password_reset_email,
    send_email,
    verification_email,
)
from services.session_cleanup import maybe_purge

router = APIRouter()
logger = logging.getLogger("startup_valuation.auth")
SESSION_MAX_AGE_SECONDS = settings.SESSION_MAX_AGE_DAYS * 24 * 60 * 60
DUMMY_PASSWORD_HASH = password_hash.hash("credential-timing-only-not-a-real-account")


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=settings.is_production,
        samesite="strict",
        path="/api",
    )


async def _create_session(user: User, db: AsyncSession, response: Response, request: Request | None = None) -> AuthResponse:
    token, csrf_token = new_session_tokens()
    now = datetime.now(timezone.utc)
    session = AuthSession(
        token_hash=hash_session_token(token),
        user_id=user.id,
        csrf_token=csrf_token,
        expires_at=now + timedelta(seconds=SESSION_MAX_AGE_SECONDS),
        created_at=now,
        last_seen_at=now,
        user_agent=(request.headers.get("user-agent", "")[:300] or None) if request else None,
    )
    db.add(session)
    await db.flush()
    _set_session_cookie(response, token)
    return AuthResponse(user=UserResponse.model_validate(user), csrf_token=csrf_token)



RESET_REQUESTED = ("If an account exists for that address, we have sent a link to reset its password. "
                   "Check your inbox and spam folder.")
VERIFICATION_SENT = ("If that address needs confirming, we have sent a verification link. "
                     "Check your inbox and spam folder.")
REGISTERED_PENDING = ("Check your email to confirm your address, then sign in. "
                      "The link expires in {hours} hours.")
REGISTERED_EMAIL_FAILED = (
    "Your account was created, but we could not send the verification email right now. "
    "Please try 'Resend verification email' below shortly."
)
EMAILS_PER_ADDRESS_PER_HOUR = 3


def _link(path: str, token: str) -> str:
    # The token travels in the URL fragment, which browsers never send to servers,
    # so it does not appear in hosting logs or Referer headers.
    return f"{settings.app_base_url}{path}#token={token}"


async def _email_allowed(db: AsyncSession, scope: str, email: str) -> bool:
    """At most a few emails per address per hour, whoever asks (stops inbox flooding)."""
    result = await hit(db, f"{scope}:email:{email_key(email)}", EMAILS_PER_ADDRESS_PER_HOUR, 3600)
    return not result.exceeded


async def _send_verification(db: AsyncSession, user: User) -> bool:
    hours = settings.EMAIL_VERIFICATION_TOKEN_HOURS
    raw = await account_tokens.issue(db, user, account_tokens.VERIFY_EMAIL, timedelta(hours=hours))
    return await send_email(verification_email(user.email, _link("/verify-email", raw), hours))


async def _queue_admin_notice(db: AsyncSession, tasks: BackgroundTasks, scope: str, user: User, build) -> None:
    """Queue one admin notice, at most ADMIN_NOTIFICATIONS_PER_HOUR per kind.

    Off when ADMIN_NOTIFICATION_EMAIL is empty. The cap uses the shared rate-limit table, so it
    holds across processes; extra notices are skipped and logged with the user ID only.
    The notice is sent after the response, and a failure there cannot affect the user.
    """
    to = settings.ADMIN_NOTIFICATION_EMAIL.strip()
    if not to:
        return
    limit = settings.ADMIN_NOTIFICATIONS_PER_HOUR
    if (await hit(db, f"admin-notice:{scope}", limit, 3600)).exceeded:
        logger.warning("Admin %s notice skipped for user %s: limit of %s per hour reached.", scope, user.id, limit)
        return
    tasks.add_task(notify_admin, build(to))


async def _notify_verified(db: AsyncSession, tasks: BackgroundTasks, user: User, method: str) -> None:
    await _queue_admin_notice(db, tasks, "verified", user, lambda to: admin_verified_email(
        to, user_id=user.id, email=user.email, name=user.display_name, registered_at=user.created_at,
        verified_at=user.email_verified_at, method=method))


@router.post(
    "/register",
    response_model=AuthResponse | PendingVerificationResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[ip_limit("register", 5)],
)
async def register(
    request: Request,
    payload: RegisterInput,
    response: Response,
    tasks: BackgroundTasks,
    _: Annotated[None, Depends(require_trusted_origin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse | JSONResponse:
    email = str(payload.email).strip().lower()
    required = settings.email_verification_required
    pending = PendingVerificationResponse(
        message=REGISTERED_PENDING.format(hours=settings.EMAIL_VERIFICATION_TOKEN_HOURS))
    existing = await db.scalar(select(User).where(User.email == email))
    if existing is not None:
        if not required:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")
        # Same answer as a new registration, so the form cannot be used to discover accounts.
        # The owner gets a notice instead (rate-limited per address).
        if await _email_allowed(db, "register-notice", email):
            tasks.add_task(send_email, account_exists_email(email, f"{settings.app_base_url}/login",
                                                            f"{settings.app_base_url}/forgot-password"))
        await run_in_threadpool(password_hash.hash, payload.password)  # similar timing to a real registration
        return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=pending.model_dump())
    hashed = await run_in_threadpool(password_hash.hash, payload.password)
    user = User(email=email, password_hash=hashed, display_name=payload.display_name)
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        if required:
            return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=pending.model_dump())
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.") from exc
    verification_sent = await _send_verification(db, user)
    await db.refresh(user, attribute_names=["created_at"])   # set by the database
    await _queue_admin_notice(db, tasks, "registration", user, lambda to: admin_registration_email(
        to, user_id=user.id, email=user.email, name=user.display_name, registered_at=user.created_at,
        verified=user.email_verified_at is not None, verification_required=required))
    if required:
        if not verification_sent:
            failed = PendingVerificationResponse(message=REGISTERED_EMAIL_FAILED, email_sent=False)
            return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=failed.model_dump())
        return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=pending.model_dump())
    return await _create_session(user, db, response, request)


@router.post("/login", response_model=AuthResponse, dependencies=[ip_limit("login", 5)])
async def login(
    request: Request,
    payload: LoginInput,
    response: Response,
    _: Annotated[None, Depends(require_trusted_origin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    email = str(payload.email).strip().lower()
    # Per-account throttle: counts failed sign-ins for this address from every IP,
    # whether or not an account exists, so it reveals nothing about which addresses are registered.
    fail_key = f"login-fail:email:{email_key(email)}"
    window = settings.LOGIN_FAILURE_WINDOW_MINUTES * 60
    failures, retry_after = await peek(db, fail_key, window)
    if settings.RATE_LIMIT_ENABLED and failures >= settings.LOGIN_FAILURES_PER_ACCOUNT:
        raise too_many("Too many failed sign-in attempts for this account. "
                       f"Try again in {wait_text(retry_after)}, or reset your password.", retry_after)
    user = await db.scalar(select(User).where(User.email == email))
    stored_hash = user.password_hash if user else DUMMY_PASSWORD_HASH
    valid = await run_in_threadpool(password_hash.verify, payload.password, stored_hash)
    if user is None or not valid:
        if settings.RATE_LIMIT_ENABLED:
            await hit(db, fail_key, settings.LOGIN_FAILURES_PER_ACCOUNT, window)
            await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email or password is incorrect.")
    await clear(db, fail_key)
    if settings.email_verification_required and user.email_verified_at is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={
            "code": "email_not_verified",
            "message": "Confirm your email address before signing in. We can send you a new link.",
        })
    await maybe_purge(db)
    return await _create_session(user, db, response, request)


@router.post("/verify-email/confirm", response_model=MessageResponse, dependencies=[ip_limit("verify-confirm", 10)])
async def confirm_email(
    payload: TokenInput,
    tasks: BackgroundTasks,
    _: Annotated[None, Depends(require_trusted_origin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    user = await account_tokens.consume(db, payload.token, account_tokens.VERIFY_EMAIL)
    if user is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="This verification link is invalid, already used or expired. Request a new one.")
    newly_verified = user.email_verified_at is None
    if newly_verified:
        user.email_verified_at = datetime.now(timezone.utc)
    await account_tokens.retire_all(db, user.id, account_tokens.VERIFY_EMAIL)
    await db.flush()
    if newly_verified:
        await _notify_verified(db, tasks, user, "confirmation link")
    return MessageResponse(message="Your email address is confirmed. You can sign in.")


@router.post("/verify-email/resend", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED,
             dependencies=[ip_limit("verify-resend", 5)])
async def resend_verification(
    payload: EmailInput,
    tasks: BackgroundTasks,
    _: Annotated[None, Depends(require_trusted_origin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    email = str(payload.email).strip().lower()
    if await _email_allowed(db, "verify-resend", email):
        user = await db.scalar(select(User).where(User.email == email))
        if user is not None and user.email_verified_at is None:
            sent = await _send_verification(db, user)
            if not sent:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="We could not send a verification email right now. Please try again shortly.",
                )
    return MessageResponse(message=VERIFICATION_SENT)


@router.post("/password-reset/request", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED,
             dependencies=[ip_limit("reset-request", 5)])
async def request_password_reset(
    payload: EmailInput,
    tasks: BackgroundTasks,
    _: Annotated[None, Depends(require_trusted_origin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    email = str(payload.email).strip().lower()
    # The same answer whether or not the account exists; the email is sent after the response.
    if await _email_allowed(db, "reset-request", email):
        user = await db.scalar(select(User).where(User.email == email))
        if user is not None:
            minutes = settings.PASSWORD_RESET_TOKEN_MINUTES
            raw = await account_tokens.issue(db, user, account_tokens.PASSWORD_RESET, timedelta(minutes=minutes))
            tasks.add_task(send_email, password_reset_email(email, _link("/reset-password", raw), minutes))
    return MessageResponse(message=RESET_REQUESTED)


@router.post("/password-reset/confirm", response_model=MessageResponse, dependencies=[ip_limit("reset-confirm", 10)])
async def confirm_password_reset(
    payload: PasswordResetConfirm,
    tasks: BackgroundTasks,
    _: Annotated[None, Depends(require_trusted_origin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    user = await account_tokens.consume(db, payload.token, account_tokens.PASSWORD_RESET)
    if user is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="This reset link is invalid, already used or expired. Request a new one.")
    user.password_hash = await run_in_threadpool(password_hash.hash, payload.password)
    # Using the link proves control of the inbox, which also confirms the address.
    newly_verified = user.email_verified_at is None
    if newly_verified:
        user.email_verified_at = datetime.now(timezone.utc)
    await account_tokens.retire_all(db, user.id, account_tokens.PASSWORD_RESET)
    await db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))   # sign out every device
    await clear(db, f"login-fail:email:{email_key(user.email)}")
    await db.flush()
    if newly_verified:
        await _notify_verified(db, tasks, user, "password reset link")
    return MessageResponse(message="Your password has been reset and every device was signed out. Sign in with the new password.")


@router.get("/session", summary="Session status without a 401 for signed-out visitors")
async def session_status(request: Request, db: Annotated[AsyncSession, Depends(get_db)]) -> dict:
    """Lets the app check sign-in state on every page load without logging
    browser console errors for anonymous visitors."""
    from routes.dependencies import get_current_session, get_current_user
    try:
        session = await get_current_session(request, db)
        user = await get_current_user(session, db)
    except HTTPException:
        return {"authenticated": False}
    return {"authenticated": True, **AuthResponse(user=UserResponse.model_validate(user), csrf_token=session.csrf_token).model_dump(mode="json")}


@router.get("/me", response_model=AuthResponse)
async def current_user(
    user: CurrentUser,
    session: CurrentSession,
) -> AuthResponse:
    return AuthResponse(user=UserResponse.model_validate(user), csrf_token=session.csrf_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    session: CurrentSession,
    _: Annotated[None, Depends(require_csrf)],
    __: Annotated[None, Depends(require_trusted_origin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    await db.delete(session)
    response.delete_cookie(SESSION_COOKIE, path="/api", httponly=True, samesite="strict",
                           secure=settings.is_production)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
