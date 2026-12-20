"""Security audit: every private route must reject anonymous and cross-site requests.

This walks the live route table, so a newly added endpoint that forgets its
authentication or CSRF dependency fails the suite automatically.
"""

import re

import pytest
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient

from main import app

PUBLIC = {
    ("GET", "/api/health"),
    ("GET", "/api/health/ready"),     # Phase 4B: read-only uptime probe; returns status words only
    ("GET", "/api/auth/session"),
    ("POST", "/api/auth/register"),
    ("POST", "/api/auth/login"),
    # Phase 4A: account recovery and verification work without a session; each one checks the
    # request origin, is rate-limited, and answers the same way whether or not an account exists.
    ("POST", "/api/auth/verify-email/confirm"),
    ("POST", "/api/auth/verify-email/resend"),
    ("POST", "/api/auth/password-reset/request"),
    ("POST", "/api/auth/password-reset/confirm"),
    # Public pricing catalog only (plan names and INR prices; never bank/UPI details).
    ("GET", "/api/payments/plans"),
}
DOCS = {"/api/docs", "/api/redoc", "/api/openapi.json", "/api/docs/oauth2-redirect"}


def private_routes():
    for route in app.routes:
        if not isinstance(route, APIRoute) or route.path in DOCS:
            continue
        for method in route.methods - {"HEAD", "OPTIONS"}:
            if (method, route.path) not in PUBLIC:
                yield method, route.path


def concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


def test_route_inventory_is_large_enough_to_be_meaningful():
    assert len(list(private_routes())) >= 40


@pytest.mark.asyncio
async def test_every_private_route_requires_a_session(signed_in):
    await signed_in()  # installs the isolated test database
    async with AsyncClient(transport=ASGITransport(app=app, client=("10.250.0.1", 1)), base_url="http://test") as anonymous:
        failures = []
        for method, path in private_routes():
            response = await anonymous.request(method, concrete(path), json={})
            if response.status_code != 401:
                failures.append((method, path, response.status_code))
        assert failures == [], failures


@pytest.mark.asyncio
async def test_every_mutating_private_route_requires_csrf(signed_in):
    client = await signed_in()
    client.headers.pop("X-CSRF-Token")
    failures = []
    for method, path in private_routes():
        if method in {"POST", "PUT", "PATCH", "DELETE"}:
            response = await client.request(method, concrete(path), json={})
            if response.status_code != 403:
                failures.append((method, path, response.status_code))
    assert failures == [], failures


def test_production_settings_refuse_insecure_configuration():
    from pydantic import ValidationError
    from core.config import Settings
    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="production", DEBUG=True, CORS_ORIGINS="https://app.example.com")
    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="production", DEBUG=False, CORS_ORIGINS="*")
    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="production", DEBUG=False, CORS_ORIGINS="http://app.example.com")
    assert Settings(ENVIRONMENT="production", DEBUG=False, CORS_ORIGINS="https://app.example.com",
                    **PRODUCTION_EMAIL_AND_PROXY).cors_origins_list == ["https://app.example.com"]


# Phase 4A: production also needs email delivery and the client-IP header (see test_phase4a_security).
PRODUCTION_EMAIL_AND_PROXY = {
    "EMAIL_PROVIDER": "resend", "RESEND_API_KEY": "re_test_not_a_real_key", "EMAIL_FROM": "Startup Valuation <no-reply@example.com>",
    "APP_BASE_URL": "https://app.example.com", "CLIENT_IP_HEADER": "x-forwarded-for",
}


@pytest.mark.asyncio
async def test_security_headers_and_no_store_on_api_responses():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.asyncio
async def test_session_cookie_flags(signed_in):
    from httpx import AsyncClient as Client
    async with Client(transport=ASGITransport(app=app, client=("10.251.0.1", 1)), base_url="http://test") as client:
        await signed_in()
        response = await client.post("/api/auth/register", json={"email": "cookie@example.com", "password": "cookie-test-password", "display_name": "Cookie Tester"})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api" in cookie
