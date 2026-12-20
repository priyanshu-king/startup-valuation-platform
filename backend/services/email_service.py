"""Transactional email (Phase 4A): verification and password-reset messages, plus
admin notices for new registrations and verified addresses.

Providers (``EMAIL_PROVIDER``):
* ``resend``   – sends through the Resend HTTP API with ``RESEND_API_KEY``.
* ``log``      – development default: logs that a message would be sent. The
                 link is logged only outside production, so a developer can
                 finish a flow locally without a mail account.
* ``memory``   – tests: messages are kept in ``OUTBOX``.
* ``disabled`` – sends nothing.

The API key is read from the environment, sent only in the Authorization
header, and never logged. Failures are logged by status code only.
"""

from __future__ import annotations

import html
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from core.config import settings

logger = logging.getLogger("startup_valuation.email")

RESEND_URL = "https://api.resend.com/emails"
OUTBOX: list["EmailMessage"] = []


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str
    html: str
    kind: str
    link: str | None = None


def _mask(address: str) -> str:
    name, _, domain = address.partition("@")
    return f"{name[:1]}***@{domain}" if domain else "***"


async def send_email(message: EmailMessage, transport: httpx.AsyncBaseTransport | None = None) -> bool:
    provider = settings.EMAIL_PROVIDER.lower()
    if provider == "memory":
        OUTBOX.append(message)
        return True
    if provider == "disabled":
        logger.warning("Email not sent (EMAIL_PROVIDER=disabled): %s to %s", message.kind, _mask(message.to))
        return False
    if provider == "log":
        if settings.is_production:  # configuration validation prevents this; never log links in production
            logger.error("Email provider 'log' is not allowed in production; %s not sent.", message.kind)
            return False
        logger.info("Email (development log, not sent): %s to %s — %s", message.kind, _mask(message.to),
                    message.link or message.subject)
        return True

    key = settings.RESEND_API_KEY.get_secret_value()
    if not key or not settings.EMAIL_FROM:
        logger.error("Email not sent: RESEND_API_KEY or EMAIL_FROM is not configured.")
        return False
    body: dict = {"from": settings.EMAIL_FROM, "to": [message.to], "subject": message.subject,
                  "text": message.text, "html": message.html}
    if settings.EMAIL_REPLY_TO:
        body["reply_to"] = settings.EMAIL_REPLY_TO
    try:
        async with httpx.AsyncClient(timeout=10.0, transport=transport) as client:
            response = await client.post(RESEND_URL, json=body, headers={
                "Authorization": f"Bearer {key}",
                "Idempotency-Key": uuid.uuid4().hex,
            })
    except httpx.HTTPError as exc:
        logger.error("Email not sent: %s to %s failed (%s).", message.kind, _mask(message.to), type(exc).__name__)
        return False
    if response.status_code >= 300:
        logger.error("Email not sent: Resend returned HTTP %s for %s to %s.", response.status_code, message.kind,
                     _mask(message.to))
        return False
    return True


# ─── Messages ───────────────────────────────────────────────────────────────

def _layout(title: str, paragraphs: list[str], button: tuple[str, str] | None, footer: str) -> str:
    parts = [f'<p style="margin:0 0 14px;line-height:1.55">{html.escape(p)}</p>' for p in paragraphs]
    if button:
        label, url = button
        parts.append(
            f'<p style="margin:22px 0"><a href="{html.escape(url, quote=True)}" '
            'style="background:#7c3aed;color:#ffffff;text-decoration:none;padding:12px 20px;border-radius:10px;'
            f'font-weight:600;display:inline-block">{html.escape(label)}</a></p>'
            f'<p style="margin:0 0 14px;font-size:13px;color:#555;word-break:break-all">'
            f'If the button does not work, copy this link into your browser:<br>{html.escape(url)}</p>'
        )
    return (
        '<div style="font-family:Inter,Segoe UI,Arial,sans-serif;color:#1f1f29;max-width:520px;margin:0 auto;'
        'padding:24px">'
        '<p style="margin:0 0 18px;font-weight:700;font-size:16px">Startup <span style="color:#7c3aed">Valuation</span></p>'
        f'<h1 style="font-size:20px;margin:0 0 14px">{html.escape(title)}</h1>'
        + "".join(parts)
        + f'<p style="margin:22px 0 0;font-size:12px;color:#666">{html.escape(footer)}</p></div>'
    )


def verification_email(to: str, link: str, hours: int) -> EmailMessage:
    lines = [
        "Confirm that this email address belongs to you to finish setting up your Startup Valuation account.",
        f"The link works once and expires in {hours} hours.",
    ]
    footer = "If you did not create an account, you can ignore this email — the account will stay unverified."
    return EmailMessage(
        to=to, kind="verify_email", link=link,
        subject="Confirm your email for Startup Valuation",
        text="\n\n".join([*lines, link, footer]),
        html=_layout("Confirm your email address", lines, ("Confirm email address", link), footer),
    )


def password_reset_email(to: str, link: str, minutes: int) -> EmailMessage:
    lines = [
        "Someone asked to reset the password for your Startup Valuation account.",
        f"The link works once and expires in {minutes} minutes. Resetting signs out every device.",
    ]
    footer = "If you did not ask for this, ignore this email; your password stays the same."
    return EmailMessage(
        to=to, kind="password_reset", link=link,
        subject="Reset your Startup Valuation password",
        text="\n\n".join([*lines, link, footer]),
        html=_layout("Reset your password", lines, ("Choose a new password", link), footer),
    )


def account_exists_email(to: str, sign_in_link: str, reset_link_page: str) -> EmailMessage:
    lines = [
        "Someone tried to create a Startup Valuation account with this email address, but an account already exists.",
        "If it was you, sign in instead. If you have forgotten your password, you can reset it.",
    ]
    footer = "If it was not you, no action is needed; nothing was changed."
    return EmailMessage(
        to=to, kind="account_exists", link=sign_in_link,
        subject="You already have a Startup Valuation account",
        text="\n\n".join([*lines, f"Sign in: {sign_in_link}", f"Reset password: {reset_link_page}", footer]),
        html=_layout("You already have an account", lines, ("Sign in", sign_in_link), footer),
    )


# ─── Admin notices ──────────────────────────────────────────────────────────
# Sent to ADMIN_NOTIFICATION_EMAIL. They describe an account (ID, email, name, times,
# verification status) and nothing else: no passwords, hashes, tokens, links or session data.
# Subjects carry only the user ID, so the development "log" provider never writes an address.

ADMIN_REGISTRATION = "admin_registration"
ADMIN_EMAIL_VERIFIED = "admin_email_verified"


def _utc(moment: datetime | None) -> str:
    if moment is None:
        return "unknown"
    if moment.tzinfo is None:            # SQLite returns naive datetimes; they are stored in UTC
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _details(rows: list[tuple[str, str]]) -> tuple[str, str]:
    text = "\n".join(f"{label}: {value}" for label, value in rows)
    cells = "".join(
        '<tr><td style="padding:6px 12px 6px 0;color:#555;vertical-align:top;white-space:nowrap">'
        f'{html.escape(label)}</td><td style="padding:6px 0;word-break:break-all">{html.escape(value)}</td></tr>'
        for label, value in rows
    )
    return text, f'<table style="border-collapse:collapse;font-size:14px;margin:0 0 14px">{cells}</table>'


def _admin_message(to: str, kind: str, subject: str, title: str, intro: str,
                   rows: list[tuple[str, str]]) -> EmailMessage:
    footer = (f"Automatic notice from Startup Valuation ({settings.ENVIRONMENT}). "
              "It never contains passwords or sign-in links.")
    text_rows, table = _details(rows)
    body = (
        '<div style="font-family:Inter,Segoe UI,Arial,sans-serif;color:#1f1f29;max-width:560px;margin:0 auto;'
        'padding:24px">'
        '<p style="margin:0 0 18px;font-weight:700;font-size:16px">Startup <span style="color:#7c3aed">Valuation</span></p>'
        f'<h1 style="font-size:20px;margin:0 0 14px">{html.escape(title)}</h1>'
        f'<p style="margin:0 0 14px;line-height:1.55">{html.escape(intro)}</p>'
        f'{table}<p style="margin:22px 0 0;font-size:12px;color:#666">{html.escape(footer)}</p></div>'
    )
    return EmailMessage(to=to, kind=kind, subject=subject, text="\n\n".join([intro, text_rows, footer]), html=body)


def admin_registration_email(to: str, *, user_id: int, email: str, name: str | None,
                             registered_at: datetime | None, verified: bool,
                             verification_required: bool) -> EmailMessage:
    status = (
        "Verified"
        if verified
        else ("Not verified yet (confirmation email sent)" if verification_required else "Not required")
    )
    return _admin_message(
        to, ADMIN_REGISTRATION,
        subject=f"New registration on Startup Valuation (user #{user_id})",
        title="New account registered",
        intro="A new account was created on Startup Valuation.",
        rows=[
            ("User ID", str(user_id)),
            ("Name", name or "Not provided"),
            ("Email", email),
            ("Registered", _utc(registered_at)),
            ("Verification status", status),
            ("Verification required to sign in", "Yes" if verification_required else "No"),
        ],
    )


def admin_verified_email(to: str, *, user_id: int, email: str, name: str | None,
                         registered_at: datetime | None, verified_at: datetime | None,
                         method: str) -> EmailMessage:
    return _admin_message(
        to, ADMIN_EMAIL_VERIFIED,
        subject=f"Email verified on Startup Valuation (user #{user_id})",
        title="Email address verified",
        intro="An account's email address was confirmed.",
        rows=[
            ("User ID", str(user_id)),
            ("Name", name or "Not provided"),
            ("Email", email),
            ("Registered", _utc(registered_at)),
            ("Verified", _utc(verified_at)),
            ("Verification status", f"Verified ({method})"),
        ],
    )


async def notify_admin(message: EmailMessage) -> bool:
    """Send an admin notice from a background task. Never raises: a failed notice must not
    affect the user, and only the error type is logged (never the message, key or address)."""
    try:
        return await send_email(message)
    except Exception as exc:  # noqa: BLE001 - last line of defence for a background task
        logger.error("Admin notice not sent: %s failed (%s).", message.kind, type(exc).__name__)
        return False
