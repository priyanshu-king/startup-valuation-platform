"""Admin notices for new registrations and verified email addresses, and the optional name.

Every test runs on its own empty database and sends mail to an in-memory outbox or to a
mocked Resend API; nothing reaches a real mailbox. The checks cover content, secrets,
failure handling, missing configuration, the hourly cap and backward compatibility.
"""

import logging
from types import SimpleNamespace

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import select

from core.config import Settings, settings
from main import app
from models.security import AuthSession, RateLimitBucket, User
from services import email_service

PASSWORD = "admin-notice-password-26"
NEW_PASSWORD = "admin-notice-new-password-27"
ADMIN = "owner-inbox@example.org"
RESEND_KEY = "re_unit_test_key_must_never_appear"
_ip = iter(range(1, 10_000))


def anon() -> AsyncClient:
    n = next(_ip)
    return AsyncClient(transport=ASGITransport(app=app, client=(f"172.20.{n // 250}.{n % 250}", 5000)),
                       base_url="http://test")


def mails(kind: str, to: str | None = None):
    return [m for m in email_service.OUTBOX if m.kind == kind and (to is None or m.to == to)]


def app_logs(caplog) -> str:
    """Messages from this application's loggers (the database driver's own DEBUG output,
    which echoes SQL parameters in tests, is checked separately for keys and passwords)."""
    return "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("startup_valuation"))


def token_from(message) -> str:
    return message.link.split("#token=", 1)[1]


async def register(email: str, name="Test Founder", password: str = PASSWORD, **extra):
    body = {"email": email, "password": password, **extra}
    if name is not None:
        body["display_name"] = name
    async with anon() as client:
        return await client.post("/api/auth/register", json=body)


@pytest.fixture(autouse=True)
def pinned_rate_limit_clock(monkeypatch):
    from core import rate_limit
    monkeypatch.setattr(rate_limit, "_clock", lambda: 1_800_000_450.0)


@pytest.fixture(autouse=True)
def memory_email(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "memory")
    email_service.OUTBOX.clear()
    yield email_service.OUTBOX
    email_service.OUTBOX.clear()


@pytest.fixture
def production_like(monkeypatch):
    """Verification required (as in production) and admin notices on."""
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)
    monkeypatch.setattr(settings, "ADMIN_NOTIFICATION_EMAIL", ADMIN)
    monkeypatch.setattr(settings, "ADMIN_NOTIFICATIONS_PER_HOUR", 20)


def mock_resend(monkeypatch, handler):
    """Route the email service's HTTP calls to ``handler`` (the test client is unaffected)."""
    real = httpx.AsyncClient

    def client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(email_service, "httpx", SimpleNamespace(
        AsyncClient=client, HTTPError=httpx.HTTPError, AsyncBaseTransport=httpx.AsyncBaseTransport))
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "RESEND_API_KEY", SecretStr(RESEND_KEY))
    monkeypatch.setattr(settings, "EMAIL_FROM", "Startup Valuation <no-reply@mail.thestartupvaluation.com>")


# ── Registration notice ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_registration_notice_has_the_required_details(signed_in, production_like):
    response = await register("Founder@Example.com", name="  Ada   Lovelace ")
    assert response.status_code == 201, response.text
    async with signed_in.sessions() as db:
        user = await db.scalar(select(User).where(User.email == "founder@example.com"))
    assert user.display_name == "Ada Lovelace"
    [notice] = mails("admin_registration", ADMIN)
    assert notice.subject == f"New registration on Startup Valuation (user #{user.id})"
    for expected in (f"User ID: {user.id}", "Name: Ada Lovelace", "Email: founder@example.com",
                     "Verification status: Not required",
                     "Verification required to sign in: No"):
        assert expected in notice.text
    assert "Registered: " in notice.text and notice.text.split("Registered: ", 1)[1].split("\n")[0].endswith(" UTC")
    assert "founder@example.com" in notice.html and "Ada Lovelace" in notice.html
    assert notice.link is None
    assert mails("verify_email", "founder@example.com") == []


@pytest.mark.asyncio
async def test_notices_never_contain_passwords_hashes_tokens_or_session_data(signed_in, production_like):
    async with anon() as client:
        response = await client.post("/api/auth/register", json={
            "email": "secret@example.com", "password": PASSWORD, "display_name": "Grace"})
        assert response.status_code == 201
        cookie = client.cookies.get("valuation_session")
        csrf = response.json()["csrf_token"]
        assert (await client.post("/api/auth/verify-email/resend", json={"email": "secret@example.com"})).status_code == 202
        raw_token = token_from(mails("verify_email")[0])
        confirmed = await client.post("/api/auth/verify-email/confirm", json={"token": raw_token})
        assert confirmed.status_code == 200
    async with signed_in.sessions() as db:
        user = await db.scalar(select(User).where(User.email == "secret@example.com"))
        session = await db.scalar(select(AuthSession).where(AuthSession.user_id == user.id))
    notices = mails("admin_registration") + mails("admin_email_verified")
    assert len(notices) == 2
    forbidden = [PASSWORD, user.password_hash, raw_token, cookie, csrf, session.token_hash, "#token=", "token="]
    for notice in notices:
        for value in forbidden:
            assert value and value not in notice.subject + notice.text + notice.html


@pytest.mark.asyncio
async def test_registration_without_name_is_rejected(signed_in, production_like):
    response = await register("plain@example.com", name=None)
    assert response.status_code == 422
    assert mails("admin_registration") == []
    async with signed_in.sessions() as db:
        assert await db.scalar(select(User).where(User.email == "plain@example.com")) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["", "   ", "\t\n"])
async def test_empty_or_whitespace_names_are_rejected(signed_in, name):
    response = await register(f"empty{abs(hash(name))}@example.com", name=name)
    assert response.status_code == 422
    async with signed_in.sessions() as db:
        assert await db.scalar(select(User).where(User.email == f"empty{abs(hash(name))}@example.com")) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("name, stored", [("\tAda\n\nL.\x00", "Ada L."), ("Zoë Ångström", "Zoë Ångström")])
async def test_names_are_tidied(signed_in, name, stored):
    assert (await register(f"tidy{abs(hash(name))}@example.com", name=name)).status_code == 201
    async with signed_in.sessions() as db:
        user = await db.scalar(select(User).where(User.email == f"tidy{abs(hash(name))}@example.com"))
    assert user.display_name == stored


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["x" * 81, 42, ["Ada"]])
async def test_invalid_names_are_rejected_without_creating_an_account(signed_in, name):
    assert (await register("bad-name@example.com", name=name)).status_code == 422
    async with signed_in.sessions() as db:
        assert await db.scalar(select(User).where(User.email == "bad-name@example.com")) is None


@pytest.mark.asyncio
async def test_html_in_names_is_escaped(signed_in, production_like):
    await register("xss@example.com", name='<img src=x onerror="alert(1)">')
    notice = mails("admin_registration")[0]
    assert "<img" not in notice.html and "&lt;img" in notice.html


@pytest.mark.asyncio
async def test_existing_account_attempt_sends_no_admin_notice(signed_in, production_like):
    await register("taken@example.com", name="First")
    email_service.OUTBOX.clear()
    again = await register("taken@example.com", name="Somebody else")
    assert again.status_code == 409
    assert mails("admin_registration") == []
    assert mails("account_exists", "taken@example.com") == []
    async with signed_in.sessions() as db:
        user = await db.scalar(select(User).where(User.email == "taken@example.com"))
    assert user.display_name == "First"                               # a second attempt cannot rename an account


@pytest.mark.asyncio
async def test_notices_are_off_when_no_admin_address_is_set(signed_in, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)
    assert settings.ADMIN_NOTIFICATION_EMAIL == ""
    assert (await register("quiet@example.com", name="Q")).status_code == 201
    assert mails("admin_registration") == [] and mails("admin_email_verified") == []
    async with signed_in.sessions() as db:                             # and no cap bucket is used
        keys = (await db.scalars(select(RateLimitBucket.key))).all()
    assert not [k for k in keys if k.startswith("admin-notice:")]


# ── Verification notice ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_verification_notice_is_sent_once(signed_in, production_like):
    await register("verify@example.com", name="Vera")
    async with anon() as client:
        assert (await client.post("/api/auth/verify-email/resend", json={"email": "verify@example.com"})).status_code == 202
        raw = token_from(mails("verify_email")[0])
        assert (await client.post("/api/auth/verify-email/confirm", json={"token": raw})).status_code == 200
        assert (await client.post("/api/auth/verify-email/confirm", json={"token": raw})).status_code == 400
        resent = await client.post("/api/auth/verify-email/resend", json={"email": "verify@example.com"})
        assert resent.status_code == 202
    [notice] = mails("admin_email_verified", ADMIN)
    async with signed_in.sessions() as db:
        user = await db.scalar(select(User).where(User.email == "verify@example.com"))
    assert notice.subject == f"Email verified on Startup Valuation (user #{user.id})"
    for expected in (f"User ID: {user.id}", "Name: Vera", "Email: verify@example.com",
                     "Verification status: Verified (confirmation link)"):
        assert expected in notice.text
    assert "Verified: " in notice.text and "Registered: " in notice.text


@pytest.mark.asyncio
async def test_password_reset_that_verifies_an_address_sends_a_notice_once(signed_in, production_like):
    await register("reset@example.com")
    async with anon() as client:
        await client.post("/api/auth/password-reset/request", json={"email": "reset@example.com"})
        raw = token_from(mails("password_reset")[0])
        assert (await client.post("/api/auth/password-reset/confirm",
                                  json={"token": raw, "password": NEW_PASSWORD})).status_code == 200
        # A second reset on the now-verified account must not notify again.
        await client.post("/api/auth/password-reset/request", json={"email": "reset@example.com"})
        raw2 = token_from(mails("password_reset")[1])
        assert (await client.post("/api/auth/password-reset/confirm",
                                  json={"token": raw2, "password": PASSWORD})).status_code == 200
    [notice] = mails("admin_email_verified")
    assert "Verification status: Verified (password reset link)" in notice.text
    assert "Name: Test Founder" in notice.text


# ── Failures and missing configuration ──────────────────────────────────────

@pytest.mark.asyncio
async def test_resend_success_sends_the_notice_to_the_admin(signed_in, production_like, monkeypatch, caplog):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"id": "email_1"})

    mock_resend(monkeypatch, handler)
    caplog.set_level(logging.DEBUG)
    assert (await register("sent@example.com", name="Sam")).status_code == 201
    import json
    bodies = [json.loads(r.content) for r in seen]
    admin = [b for b in bodies if b["to"] == [ADMIN]]
    assert len(admin) == 1 and admin[0]["from"].endswith("@mail.thestartupvaluation.com>")
    assert admin[0]["subject"].startswith("New registration on Startup Valuation (user #")
    assert all(r.headers["authorization"] == f"Bearer {RESEND_KEY}" for r in seen)
    assert all(str(r.url) == email_service.RESEND_URL for r in seen)
    assert PASSWORD not in json.dumps(bodies)
    assert RESEND_KEY not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["http_500", "network"])
async def test_resend_failure_never_blocks_registration_or_leaks(signed_in, production_like, monkeypatch, caplog, failure):
    def handler(request):
        if failure == "network":
            raise httpx.ConnectError("connection refused", request=request)
        return httpx.Response(500, json={"message": f"internal error for {RESEND_KEY}"})

    mock_resend(monkeypatch, handler)
    caplog.set_level(logging.DEBUG)
    response = await register("fails@example.com", name="Fay")
    assert response.status_code == 201
    async with signed_in.sessions() as db:
        assert await db.scalar(select(User).where(User.email == "fails@example.com")) is not None
    logs = app_logs(caplog)
    assert "admin_registration" in logs and "Email not sent" in logs
    for secret in (RESEND_KEY, PASSWORD):
        assert secret not in caplog.text
    for address in ("fails@example.com", ADMIN):
        assert address not in logs


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["RESEND_API_KEY", "EMAIL_FROM"])
async def test_missing_resend_configuration_skips_the_notice_safely(signed_in, production_like, monkeypatch, caplog, missing):
    mock_resend(monkeypatch, lambda request: pytest.fail("no request may be sent"))
    monkeypatch.setattr(settings, missing, SecretStr("") if missing == "RESEND_API_KEY" else "")
    caplog.set_level(logging.DEBUG)
    assert (await register("unconfigured@example.com")).status_code == 201
    assert "RESEND_API_KEY or EMAIL_FROM is not configured" in app_logs(caplog)
    assert "unconfigured@example.com" not in app_logs(caplog)
    assert RESEND_KEY not in caplog.text


@pytest.mark.asyncio
async def test_unexpected_errors_in_the_notice_are_contained(monkeypatch, caplog):
    async def explode(message, transport=None):
        raise RuntimeError(f"boom {RESEND_KEY} {message.to}")

    monkeypatch.setattr(email_service, "send_email", explode)
    caplog.set_level(logging.DEBUG)
    message = email_service.admin_registration_email(
        ADMIN, user_id=7, email="u@example.com", name=None, registered_at=None, verified=False,
        verification_required=True)
    assert await email_service.notify_admin(message) is False
    assert "Admin notice not sent: admin_registration failed (RuntimeError)" in caplog.text
    assert RESEND_KEY not in caplog.text and ADMIN not in app_logs(caplog)


@pytest.mark.asyncio
async def test_development_log_provider_never_logs_the_users_address(signed_in, production_like, monkeypatch, caplog):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "log")
    caplog.set_level(logging.DEBUG)
    assert (await register("devlog@example.com", name="Dev")).status_code == 201
    logs = app_logs(caplog)
    assert "New registration on Startup Valuation (user #" in logs
    assert "admin_registration to o***@example.org" in logs              # masked, as for every email
    assert "devlog@example.com" not in logs and ADMIN not in logs


# ── Hourly cap ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_registration_notices_are_capped_per_hour(signed_in, production_like, monkeypatch, caplog):
    monkeypatch.setattr(settings, "ADMIN_NOTIFICATIONS_PER_HOUR", 3)
    caplog.set_level(logging.WARNING)
    for n in range(5):
        assert (await register(f"burst{n}@example.com")).status_code == 201
    assert len(mails("admin_registration")) == 3
    assert app_logs(caplog).count("Admin registration notice skipped") == 2
    assert "limit of 3 per hour reached" in app_logs(caplog)
    assert "burst" not in app_logs(caplog)                                 # user IDs only, never addresses

    from core import rate_limit                                        # the next hour starts a new window
    monkeypatch.setattr(rate_limit, "_clock", lambda: 1_800_000_450.0 + 3600)
    assert (await register("nexthour@example.com")).status_code == 201
    assert len(mails("admin_registration")) == 4


@pytest.mark.asyncio
async def test_the_default_cap_is_twenty_and_verification_notices_have_their_own(signed_in, production_like):
    assert settings.ADMIN_NOTIFICATIONS_PER_HOUR == 20
    for n in range(21):
        await register(f"many{n}@example.com")
    assert len(mails("admin_registration")) == 20
    async with anon() as client:
        assert (await client.post("/api/auth/verify-email/resend", json={"email": "many0@example.com"})).status_code == 202
        raw = token_from(mails("verify_email", "many0@example.com")[0])
        assert (await client.post("/api/auth/verify-email/confirm", json={"token": raw})).status_code == 200
    assert len(mails("admin_email_verified")) == 1                    # a full registration cap does not block it


@pytest.mark.asyncio
async def test_cap_survives_rate_limiting_being_switched_off(signed_in, production_like, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)          # inbox protection is not a rate limit
    monkeypatch.setattr(settings, "ADMIN_NOTIFICATIONS_PER_HOUR", 2)
    for n in range(4):
        await register(f"nolimit{n}@example.com")
    assert len(mails("admin_registration")) == 2


# ── Backward compatibility and configuration ───────────────────────────────

@pytest.mark.asyncio
async def test_existing_flows_are_unchanged_with_notices_on(signed_in, production_like, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", False)
    client = await signed_in(email="compat@example.com")
    async with signed_in.sessions() as db:
        user = await db.scalar(select(User).where(User.email == "compat@example.com"))
        user.display_name = None  # simulate legacy pre-fix account without a full name
        await db.commit()
    async with anon() as other:                                        # sign-in ignores a stray name field
        login = await other.post("/api/auth/login", json={
            "email": "compat@example.com", "password": "shared-test-password-2026", "display_name": "ignored"})
    assert login.status_code == 200 and login.json()["user"]["display_name"] is None
    updated = await client.patch("/api/account/profile", json={"display_name": "Later Name"})
    assert updated.status_code == 200, updated.text
    assert (await client.get("/api/auth/me")).json()["user"]["display_name"] == "Later Name"


@pytest.mark.asyncio
async def test_registration_response_shape_is_unchanged(signed_in, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", False)
    response = await register("shape@example.com", name="Shape")
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"user", "csrf_token"}
    assert set(body["user"]) == {
        "id", "email", "display_name", "created_at", "email_verified_at", "email_verified",
        "is_admin", "current_plan", "plan_expires_at",
    }
    assert body["user"]["display_name"] == "Shape"
    assert body["user"]["is_admin"] is False
    assert body["user"]["current_plan"] == "free"


def _production(**overrides):
    values = dict(ENVIRONMENT="production", DEBUG=False, CORS_ORIGINS="https://app.example.com",
                  EMAIL_PROVIDER="resend", RESEND_API_KEY="re_x", EMAIL_FROM="no-reply@mail.example.com",
                  APP_BASE_URL="https://app.example.com", CLIENT_IP_HEADER="cf-connecting-ip")
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.mark.parametrize("address", ["admin@example.com", "ops@mail.example.co.uk", ""])
def test_valid_admin_addresses_are_accepted(address):
    assert _production(ADMIN_NOTIFICATION_EMAIL=address).ADMIN_NOTIFICATION_EMAIL == address


@pytest.mark.parametrize("address", ["admin", "admin@localhost", "Admin <admin@example.com>",
                                     "a@example.com,b@example.com", "a b@example.com", "a@example.com; x"])
def test_invalid_admin_addresses_are_rejected(address):
    with pytest.raises(ValidationError):
        _production(ADMIN_NOTIFICATION_EMAIL=address)


@pytest.mark.parametrize("cap", [0, 201])
def test_cap_must_be_sensible(cap):
    with pytest.raises(ValidationError):
        _production(ADMIN_NOTIFICATIONS_PER_HOUR=cap)
