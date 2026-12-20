"""Tests for the production authentication fixes.

Covers verified/unverified login, short invalid passwords, mandatory Full Name
on signup, legacy users with NULL display_name, session persistence, CSRF, and CORS.
Uses synthetic test accounts on an isolated in-memory database only.
"""

from datetime import datetime, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from core.config import settings
from main import app, create_application
from models.security import User
from services import email_service

PASSWORD = "dedicated-test-password-2026"
_ip_counter = iter(range(1, 5000))


def _anon(target_app=app, origin: str | None = None, base_url: str = "http://test") -> AsyncClient:
    n = next(_ip_counter)
    headers = {"Origin": origin} if origin else {}
    return AsyncClient(
        transport=ASGITransport(app=target_app, client=(f"172.24.{n // 250}.{n % 250}", 5000)),
        base_url=base_url,
        headers=headers,
    )


def _token_from(message) -> str:
    return message.link.split("#token=", 1)[1]


@pytest.fixture(autouse=True)
def _memory_mail(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "memory")
    email_service.OUTBOX.clear()
    yield
    email_service.OUTBOX.clear()


@pytest.mark.asyncio
async def test_immediate_signup_creates_session_even_if_legacy_env_flag_is_set(signed_in, monkeypatch):
    await signed_in()
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")

    # Use https:// so httpx sends back the Secure cookie issued when ENVIRONMENT=production.
    async with _anon(base_url="https://test") as client:
        reg = await client.post("/api/auth/register", json={
            "email": "verified.founder@example.com",
            "password": PASSWORD,
            "display_name": "  Verified   Founder  ",
        })
        assert reg.status_code == 201, reg.text
        cookie = reg.headers["set-cookie"].lower()
        assert "valuation_session=" in cookie
        assert "httponly" in cookie
        assert "samesite=strict" in cookie
        assert "path=/api" in cookie
        assert "secure" in cookie
        assert [m for m in email_service.OUTBOX if m.kind == "verify_email"] == []

        session = await client.get("/api/auth/session")
        assert session.status_code == 200
        assert session.json()["authenticated"] is True
        assert session.json()["user"]["display_name"] == "Verified Founder"
        assert session.json()["user"]["email_verified"] is False

        me = await client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "verified.founder@example.com"

        account = await client.get("/api/account")
        assert account.status_code == 200

        csrf = reg.json()["csrf_token"]
        assert (await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})).status_code == 204

        login = await client.post("/api/auth/login", json={
            "email": "VERIFIED.FOUNDER@example.com",
            "password": PASSWORD,
        })
        assert login.status_code == 200, login.text
        assert (await client.get("/api/auth/me")).status_code == 200


@pytest.mark.asyncio
async def test_existing_unverified_account_can_sign_in_immediately(signed_in, monkeypatch):
    await signed_in(email="unverified.founder@example.com", password=PASSWORD)
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")

    async with signed_in.sessions() as db:
        user = await db.scalar(select(User).where(User.email == "unverified.founder@example.com"))
        user.email_verified_at = None
        await db.commit()

    async with _anon(base_url="https://test") as client:
        login = await client.post("/api/auth/login", json={
            "email": "unverified.founder@example.com",
            "password": PASSWORD,
        })
        assert login.status_code == 200, login.text
        assert "valuation_session=" in login.headers["set-cookie"].lower()
        assert (await client.get("/api/auth/me")).status_code == 200
        assert (await client.get("/api/account")).status_code == 200


@pytest.mark.asyncio
async def test_duplicate_email_signup_returns_409(signed_in, monkeypatch):
    await signed_in()
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)

    async with _anon(base_url="https://test") as client:
        first = await client.post("/api/auth/register", json={
            "email": "duplicate.founder@example.com",
            "password": PASSWORD,
            "display_name": "First Founder",
        })
        assert first.status_code == 201, first.text

    async with _anon(base_url="https://test") as client:
        second = await client.post("/api/auth/register", json={
            "email": "DUPLICATE.FOUNDER@example.com",
            "password": PASSWORD,
            "display_name": "Second Founder",
        })
        assert second.status_code == 409, second.text
        assert "already exists" in second.json()["detail"].lower()
        assert "set-cookie" not in second.headers

    async with signed_in.sessions() as db:
        user = await db.scalar(select(User).where(User.email == "duplicate.founder@example.com"))
        assert user is not None and user.display_name == "First Founder"


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_password", ["short", "wrong-password-123456"])
async def test_invalid_password_returns_401_never_422(signed_in, monkeypatch, bad_password):
    await signed_in()
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)

    async with _anon(base_url="https://test") as client:
        reg = await client.post("/api/auth/register", json={
            "email": "creds.check@example.com",
            "password": PASSWORD,
            "display_name": "Creds Check",
        })
        assert reg.status_code == 201

    async with _anon(base_url="https://test") as client:
        login = await client.post("/api/auth/login", json={
            "email": "creds.check@example.com",
            "password": bad_password,
        })
        assert login.status_code == 401
        assert login.json()["detail"] == "Email or password is incorrect."
        assert "set-cookie" not in login.headers


@pytest.mark.asyncio
async def test_signup_with_valid_full_name_trims_and_persists(signed_in):
    await signed_in()
    # Use https:// so httpx sends back the Secure cookie issued when ENVIRONMENT=production.
    async with _anon(base_url="https://test") as client:
        reg = await client.post("/api/auth/register", json={
            "email": "trimmed.name@example.com",
            "password": PASSWORD,
            "display_name": "   Priya   Sharma \n ",
        })
        assert reg.status_code == 201, reg.text
        assert reg.json()["user"]["display_name"] == "Priya Sharma"
    async with signed_in.sessions() as db:
        user = await db.scalar(select(User).where(User.email == "trimmed.name@example.com"))
    assert user is not None and user.display_name == "Priya Sharma"


@pytest.mark.asyncio
@pytest.mark.parametrize("payload_extra", [{}, {"display_name": None}, {"display_name": ""}, {"display_name": "   \t\n  "}])
async def test_signup_missing_or_blank_full_name_rejected(signed_in, payload_extra):
    await signed_in()
    # Use https:// so httpx sends back the Secure cookie issued when ENVIRONMENT=production.
    async with _anon(base_url="https://test") as client:
        reg = await client.post("/api/auth/register", json={
            "email": "missing.name@example.com",
            "password": PASSWORD,
            **payload_extra,
        })
        assert reg.status_code == 422
        assert any(err.get("loc", [])[-1:] == ["display_name"] for err in reg.json()["detail"])
    async with signed_in.sessions() as db:
        assert await db.scalar(select(User).where(User.email == "missing.name@example.com")) is None


@pytest.mark.asyncio
async def test_existing_legacy_user_without_full_name_can_still_login(signed_in, monkeypatch):
    await signed_in(email="legacy.noname@example.com", password=PASSWORD)
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)
    async with signed_in.sessions() as db:
        user = await db.scalar(select(User).where(User.email == "legacy.noname@example.com"))
        user.display_name = None
        user.email_verified_at = None
        await db.commit()

    # Use https:// so httpx sends back the Secure cookie issued when ENVIRONMENT=production.
    async with _anon(base_url="https://test") as client:
        login = await client.post("/api/auth/login", json={
            "email": "legacy.noname@example.com",
            "password": PASSWORD,
        })
        assert login.status_code == 200, login.text
        assert login.json()["user"]["display_name"] is None
        assert (await client.get("/api/auth/me")).status_code == 200
        assert (await client.get("/api/account")).status_code == 200


@pytest.mark.asyncio
async def test_csrf_and_production_cors_enforced(signed_in, monkeypatch):
    await signed_in()
    monkeypatch.setattr(settings, "CORS_ORIGINS", "https://thestartupvaluation.com,https://www.thestartupvaluation.com")
    prod_app = create_application()
    prod_app.dependency_overrides = dict(app.dependency_overrides)

    async with _anon(target_app=prod_app, origin="https://thestartupvaluation.com") as trusted:
        preflight = await trusted.options("/api/auth/login", headers={
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-csrf-token",
        })
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == "https://thestartupvaluation.com"
        assert preflight.headers["access-control-allow-credentials"] == "true"

        reg = await trusted.post("/api/auth/register", json={
            "email": "csrf.cors@example.com",
            "password": PASSWORD,
            "display_name": "CSRF Tester",
        })
        assert reg.status_code == 201
        csrf = reg.json()["csrf_token"]
        assert (await trusted.post("/api/auth/logout")).status_code == 403
        assert (await trusted.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})).status_code == 204

    async with _anon(target_app=prod_app, origin="https://evil.example") as untrusted:
        blocked = await untrusted.post("/api/auth/login", json={
            "email": "csrf.cors@example.com",
            "password": PASSWORD,
        })
        assert blocked.status_code == 403
        assert "access-control-allow-origin" not in blocked.headers


@pytest.mark.asyncio
async def test_signup_succeeds_even_when_email_provider_is_disabled(signed_in, monkeypatch):
    await signed_in()
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "disabled")

    async with _anon(base_url="https://test") as client:
        reg = await client.post("/api/auth/register", json={
            "email": "delivery.fail@example.com",
            "password": PASSWORD,
            "display_name": "Delivery Fail",
        })
        assert reg.status_code == 201, reg.text
        assert "valuation_session=" in reg.headers["set-cookie"].lower()
        assert reg.json()["user"]["email"] == "delivery.fail@example.com"


@pytest.mark.asyncio
async def test_resend_verification_returns_503_when_email_delivery_fails(signed_in, monkeypatch):
    await signed_in()
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "disabled")

    async with _anon(base_url="https://test") as client:
        reg = await client.post("/api/auth/register", json={
            "email": "resend.fail@example.com",
            "password": PASSWORD,
            "display_name": "Resend Fail",
        })
        assert reg.status_code == 201

        resend = await client.post("/api/auth/verify-email/resend", json={
            "email": "resend.fail@example.com",
        })
        assert resend.status_code == 503
        assert "could not send a verification email" in resend.json()["detail"].lower()


@pytest.mark.asyncio
async def test_user_can_sign_in_repeatedly_without_verifying(signed_in, monkeypatch):
    await signed_in()
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")

    async with _anon(base_url="https://test") as client:
        reg = await client.post("/api/auth/register", json={
            "email": "repeat.login@example.com",
            "password": PASSWORD,
            "display_name": "Repeat Login",
        })
        assert reg.status_code == 201
        csrf = reg.json()["csrf_token"]
        assert (await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})).status_code == 204

        for _ in range(2):
            login = await client.post("/api/auth/login", json={
                "email": "repeat.login@example.com",
                "password": PASSWORD,
            })
            assert login.status_code == 200
            assert (await client.get("/api/account")).status_code == 200
            csrf = login.json()["csrf_token"]
            assert (await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})).status_code == 204


@pytest.mark.asyncio
async def test_protected_routes_reject_anonymous_and_allow_new_signup(signed_in):
    await signed_in()
    async with _anon(base_url="https://test") as client:
        assert (await client.get("/api/account")).status_code == 401
        assert (await client.get("/api/auth/me")).status_code == 401
        reg = await client.post("/api/auth/register", json={
            "email": "workspace.new@example.com",
            "password": PASSWORD,
            "display_name": "Workspace Founder",
        })
        assert reg.status_code == 201
        assert (await client.get("/api/auth/me")).status_code == 200
        assert (await client.get("/api/account")).status_code == 200
