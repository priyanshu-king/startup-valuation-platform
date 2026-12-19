"""Phase 4A: email verification, password reset, shared rate limits, per-account
throttling, proxy IP handling, CSP, expired-session cleanup and session expiry.

Every test runs on its own empty database (the ``signed_in`` fixture) and sends
email to an in-memory outbox; nothing touches a real account or mailbox.
"""

import asyncio
import hashlib
import logging
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from core.config import Settings, settings
from main import app
from models.security import AccountToken, AuthSession, RateLimitBucket, User
from services import email_service

PASSWORD = "phase4a-strong-password"
NEW_PASSWORD = "phase4a-new-password-26"
_ip = iter(range(1, 10_000))


def anon(ip: str | None = None, **headers) -> AsyncClient:
    n = next(_ip)
    return AsyncClient(transport=ASGITransport(app=app, client=(ip or f"172.16.{n // 250}.{n % 250}", 5000)),
                       base_url="http://test", headers=headers)


def token_from(message) -> str:
    assert "#token=" in message.link and "?" not in message.link, message.link   # fragment, never a query string
    return message.link.split("#token=", 1)[1]


@pytest.fixture(autouse=True)
def pinned_rate_limit_clock(monkeypatch):
    """Fixed windows reset on the clock; pin it mid-window so no test straddles a boundary."""
    from core import rate_limit
    monkeypatch.setattr(rate_limit, "_clock", lambda: 1_800_000_450.0)


@pytest.fixture(autouse=True)
def memory_email(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "memory")
    email_service.OUTBOX.clear()
    yield email_service.OUTBOX
    email_service.OUTBOX.clear()


def mails(kind: str, to: str | None = None):
    return [m for m in email_service.OUTBOX if m.kind == kind and (to is None or m.to == to)]


async def register(email: str, password: str = PASSWORD, display_name: str = "Test Founder"):
    async with anon() as client:
        return await client.post("/api/auth/register", json={"email": email, "password": password, "display_name": display_name})


async def login(email: str, password: str = PASSWORD, ip: str | None = None):
    async with anon(ip) as client:
        return await client.post("/api/auth/login", json={"email": email, "password": password})


# ── Password reset ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_reset_request_answers_identically_for_known_and_unknown_addresses(signed_in):
    owner = await signed_in(email="owner@example.com")
    async with anon() as client:
        known = await client.post("/api/auth/password-reset/request", json={"email": "owner@example.com"})
        unknown = await client.post("/api/auth/password-reset/request", json={"email": "nobody@example.com"})
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert len(mails("password_reset", "owner@example.com")) == 1
    assert mails("password_reset", "nobody@example.com") == []
    assert owner.user["email"] == "owner@example.com"


@pytest.mark.asyncio
async def test_reset_token_is_stored_only_as_a_hash_and_expires_in_30_minutes(signed_in):
    await signed_in(email="hash@example.com")
    async with anon() as client:
        await client.post("/api/auth/password-reset/request", json={"email": "hash@example.com"})
    raw = token_from(mails("password_reset")[0])
    async with signed_in.sessions() as db:
        rows = (await db.scalars(select(AccountToken).where(AccountToken.purpose == "password_reset"))).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.token_hash == hashlib.sha256(raw.encode()).hexdigest()
    assert raw not in (row.token_hash, row.email)
    lifetime = row.expires_at - row.created_at
    assert timedelta(minutes=30) == lifetime
    assert len(raw) >= 40   # 32 random bytes, URL-safe


@pytest.mark.asyncio
async def test_reset_changes_password_signs_out_everywhere_and_verifies_email(signed_in):
    client = await signed_in(email="reset@example.com")
    assert (await client.get("/api/auth/me")).json()["user"]["email_verified"] is False
    async with anon() as other:
        await other.post("/api/auth/password-reset/request", json={"email": "reset@example.com"})
        raw = token_from(mails("password_reset")[0])
        done = await other.post("/api/auth/password-reset/confirm", json={"token": raw, "password": NEW_PASSWORD})
    assert done.status_code == 200, done.text
    assert (await client.get("/api/auth/me")).status_code == 401          # the old session is gone
    assert (await login("reset@example.com", "shared-test-password-2026")).status_code == 401
    fresh = await login("reset@example.com", NEW_PASSWORD)
    assert fresh.status_code == 200 and fresh.json()["user"]["email_verified"] is True


@pytest.mark.asyncio
async def test_reset_token_is_single_use(signed_in):
    await signed_in(email="once@example.com")
    async with anon() as client:
        await client.post("/api/auth/password-reset/request", json={"email": "once@example.com"})
        raw = token_from(mails("password_reset")[0])
        first = await client.post("/api/auth/password-reset/confirm", json={"token": raw, "password": NEW_PASSWORD})
        second = await client.post("/api/auth/password-reset/confirm", json={"token": raw, "password": "another-password-99"})
    assert first.status_code == 200
    assert second.status_code == 400
    assert (await login("once@example.com", NEW_PASSWORD)).status_code == 200


@pytest.mark.asyncio
async def test_two_simultaneous_uses_of_one_token_cannot_both_succeed(signed_in):
    await signed_in(email="race@example.com")
    async with anon() as client:
        await client.post("/api/auth/password-reset/request", json={"email": "race@example.com"})
    raw = token_from(mails("password_reset")[0])
    from services.account_tokens import PASSWORD_RESET, consume
    async with signed_in.sessions() as db:
        first = await consume(db, raw, PASSWORD_RESET)
        second = await consume(db, raw, PASSWORD_RESET)
        await db.commit()
    assert first is not None and second is None


@pytest.mark.asyncio
async def test_expired_reset_token_is_refused(signed_in):
    await signed_in(email="late@example.com")
    async with anon() as client:
        await client.post("/api/auth/password-reset/request", json={"email": "late@example.com"})
        raw = token_from(mails("password_reset")[0])
        async with signed_in.sessions() as db:
            await db.execute(update(AccountToken).values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
            await db.commit()
        response = await client.post("/api/auth/password-reset/confirm", json={"token": raw, "password": NEW_PASSWORD})
    assert response.status_code == 400
    assert "expired" in response.json()["detail"]


@pytest.mark.asyncio
async def test_a_newer_reset_link_retires_the_older_one(signed_in):
    await signed_in(email="newer@example.com")
    async with anon() as client:
        await client.post("/api/auth/password-reset/request", json={"email": "newer@example.com"})
        await client.post("/api/auth/password-reset/request", json={"email": "newer@example.com"})
        old, new = (token_from(m) for m in mails("password_reset"))
        assert (await client.post("/api/auth/password-reset/confirm", json={"token": old, "password": NEW_PASSWORD})).status_code == 400
        assert (await client.post("/api/auth/password-reset/confirm", json={"token": new, "password": NEW_PASSWORD})).status_code == 200


@pytest.mark.asyncio
async def test_reset_and_verification_tokens_are_not_interchangeable(signed_in):
    await signed_in(email="purpose@example.com")
    verify_raw = token_from(mails("verify_email", "purpose@example.com")[0])
    async with anon() as client:
        await client.post("/api/auth/password-reset/request", json={"email": "purpose@example.com"})
        reset_raw = token_from(mails("password_reset")[0])
        assert (await client.post("/api/auth/password-reset/confirm", json={"token": verify_raw, "password": NEW_PASSWORD})).status_code == 400
        assert (await client.post("/api/auth/verify-email/confirm", json={"token": reset_raw})).status_code == 400


@pytest.mark.asyncio
async def test_reset_requires_a_strong_password_and_a_wellformed_token(signed_in):
    await signed_in(email="weak@example.com")
    async with anon() as client:
        await client.post("/api/auth/password-reset/request", json={"email": "weak@example.com"})
        raw = token_from(mails("password_reset")[0])
        assert (await client.post("/api/auth/password-reset/confirm", json={"token": raw, "password": "short"})).status_code == 422
        assert (await client.post("/api/auth/password-reset/confirm", json={"token": "x" * 40, "password": NEW_PASSWORD})).status_code == 400
        # the failed attempts did not consume the real token
        assert (await client.post("/api/auth/password-reset/confirm", json={"token": raw, "password": NEW_PASSWORD})).status_code == 200


@pytest.mark.asyncio
async def test_changing_password_retires_outstanding_reset_links(signed_in):
    client = await signed_in(email="change@example.com")
    async with anon() as other:
        await other.post("/api/auth/password-reset/request", json={"email": "change@example.com"})
    raw = token_from(mails("password_reset")[0])
    changed = await client.post("/api/account/password", json={"current_password": "shared-test-password-2026",
                                                                "new_password": NEW_PASSWORD})
    assert changed.status_code == 200, changed.text
    async with anon() as other:
        assert (await other.post("/api/auth/password-reset/confirm", json={"token": raw, "password": "yet-another-pass-1"})).status_code == 400


# ── Email verification ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_registration_sends_a_verification_link_that_confirms_once(signed_in):
    client = await signed_in(email="verify@example.com")
    raw = token_from(mails("verify_email", "verify@example.com")[0])
    async with anon() as other:
        assert (await other.post("/api/auth/verify-email/confirm", json={"token": raw})).status_code == 200
        assert (await other.post("/api/auth/verify-email/confirm", json={"token": raw})).status_code == 400
    me = (await client.get("/api/auth/me")).json()["user"]
    assert me["email_verified"] is True and me["email_verified_at"]
    assert (await client.get("/api/account")).json()["email_verified"] is True


@pytest.mark.asyncio
async def test_resend_is_generic_and_capped_per_address(signed_in):
    await signed_in(email="resend@example.com")
    email_service.OUTBOX.clear()
    async with anon() as client:
        answers = [await client.post("/api/auth/verify-email/resend", json={"email": "resend@example.com"}) for _ in range(3)]
        unknown = await client.post("/api/auth/verify-email/resend", json={"email": "ghost@example.com"})
    assert {a.status_code for a in answers} == {202} and unknown.status_code == 202
    assert answers[0].json() == unknown.json()
    async with anon() as client:   # a different IP: the per-address cap still applies
        for _ in range(3):
            await client.post("/api/auth/verify-email/resend", json={"email": "resend@example.com"})
    assert len(mails("verify_email", "resend@example.com")) == 3
    assert mails("verify_email", "ghost@example.com") == []


@pytest.mark.asyncio
async def test_required_mode_blocks_unverified_sign_in_until_confirmed(signed_in, monkeypatch):
    await signed_in()                                    # installs the test database
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)
    created = await register("founder@example.com")
    assert created.status_code == 202 and created.json()["verification_required"] is True
    assert "set-cookie" not in created.headers
    blocked = await login("founder@example.com")
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "email_not_verified"
    raw = token_from(mails("verify_email", "founder@example.com")[0])
    async with anon() as client:
        assert (await client.post("/api/auth/verify-email/confirm", json={"token": raw})).status_code == 200
    assert (await login("founder@example.com")).status_code == 200


@pytest.mark.asyncio
async def test_required_mode_duplicate_registration_reveals_nothing_and_notifies_owner(signed_in, monkeypatch):
    await signed_in()
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)
    first = await register("taken@example.com")
    second = await register("taken@example.com", "a-different-password-1")
    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    assert len(mails("account_exists", "taken@example.com")) == 1
    assert len(mails("verify_email", "taken@example.com")) == 1   # the second attempt gets no verification link


@pytest.mark.asyncio
async def test_owner_reclaims_an_address_someone_else_registered(signed_in, monkeypatch):
    """Someone registers the owner's address; the owner resets the password from their inbox."""
    await signed_in()
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)
    await register("victim@example.com", "squatter-password-1")
    async with anon() as client:
        await client.post("/api/auth/password-reset/request", json={"email": "victim@example.com"})
        raw = token_from(mails("password_reset", "victim@example.com")[0])
        assert (await client.post("/api/auth/password-reset/confirm", json={"token": raw, "password": NEW_PASSWORD})).status_code == 200
    assert (await login("victim@example.com", "squatter-password-1")).status_code == 401
    assert (await login("victim@example.com", NEW_PASSWORD)).status_code == 200


@pytest.mark.asyncio
async def test_required_mode_refuses_existing_sessions_of_unverified_accounts(signed_in, monkeypatch):
    client = await signed_in(email="before@example.com")       # created while verification was optional
    assert (await client.get("/api/auth/me")).status_code == 200
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_REQUIRED", True)
    assert (await client.get("/api/auth/me")).status_code == 401
    assert (await client.get("/api/auth/session")).json() == {"authenticated": False}


# ── Shared rate limiting and client IP ─────────────────────────────────────

@pytest.mark.asyncio
async def test_login_ip_limit_returns_429_with_retry_after(signed_in):
    await signed_in(email="ip@example.com")
    async with anon("198.51.100.7") as client:
        codes = [(await client.post("/api/auth/login", json={"email": "ip@example.com", "password": PASSWORD})).status_code
                 for _ in range(6)]
        last = await client.post("/api/auth/login", json={"email": "ip@example.com", "password": PASSWORD})
    assert codes[:5] == [401] * 5 and codes[5] == 429
    assert last.status_code == 429 and int(last.headers["retry-after"]) >= 1


@pytest.mark.asyncio
async def test_counters_live_in_the_database_so_every_instance_shares_them(signed_in):
    """Two independent database sessions stand in for two API instances."""
    await signed_in()
    from core.rate_limit import hit
    now = 1_800_000_000.0
    async with signed_in.sessions() as instance_a:
        first = await hit(instance_a, "login:ip:203.0.113.5", 5, 60, now)
        await instance_a.commit()
    async with signed_in.sessions() as instance_b:
        second = await hit(instance_b, "login:ip:203.0.113.5", 5, 60, now + 1)
        await instance_b.commit()
    assert (first.count, second.count) == (1, 2)
    async with signed_in.sessions() as instance_c:   # a new window starts from one
        assert (await hit(instance_c, "login:ip:203.0.113.5", 5, 60, now + 61)).count == 1
        await instance_c.commit()


@pytest.mark.asyncio
@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs PostgreSQL for truly parallel connections")
async def test_parallel_hits_on_postgresql_lose_no_increments(signed_in):
    await signed_in()
    from core.rate_limit import hit

    async def one():
        async with signed_in.sessions() as db:
            await hit(db, "parallel:key", 100, 3600, 1_800_000_000.0)
            await db.commit()

    await asyncio.gather(*(one() for _ in range(25)))
    async with signed_in.sessions() as db:
        assert (await db.get(RateLimitBucket, "parallel:key")).count == 25


@pytest.mark.asyncio
async def test_spoofed_forwarded_for_is_ignored_by_default(signed_in):
    await signed_in(email="spoof@example.com")
    codes = []
    async with anon("198.51.100.20") as client:
        for n in range(6):
            response = await client.post("/api/auth/login", json={"email": "spoof@example.com", "password": PASSWORD},
                                         headers={"X-Forwarded-For": f"10.9.9.{n}", "X-Real-IP": f"10.8.8.{n}"})
            codes.append(response.status_code)
    assert codes[-1] == 429      # rotating headers did not create new buckets


def _request(peer: str, headers: dict) -> SimpleNamespace:
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers={k.lower(): v for k, v in headers.items()})


def test_client_ip_rules(monkeypatch):
    from core.client_ip import client_ip
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "")
    monkeypatch.setattr(settings, "TRUSTED_PROXY_COUNT", 0)
    assert client_ip(_request("192.0.2.1", {"X-Forwarded-For": "1.1.1.1"})) == "192.0.2.1"
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "x-forwarded-for")
    assert client_ip(_request("192.0.2.1", {"X-Forwarded-For": "203.0.113.9"})) == "203.0.113.9"
    assert client_ip(_request("192.0.2.1", {"X-Forwarded-For": "6.6.6.6, 203.0.113.9"})) == "203.0.113.9"  # right-most
    assert client_ip(_request("192.0.2.1", {"X-Forwarded-For": "not-an-ip"})) == "192.0.2.1"
    assert client_ip(_request("192.0.2.1", {})) == "192.0.2.1"
    assert client_ip(_request("192.0.2.1", {"X-Forwarded-For": "[2001:db8::7]:443"})) == "2001:db8::7"
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "")
    monkeypatch.setattr(settings, "TRUSTED_PROXY_COUNT", 2)
    assert client_ip(_request("192.0.2.1", {"X-Forwarded-For": "6.6.6.6, 203.0.113.9, 10.0.0.2"})) == "203.0.113.9"
    assert client_ip(_request("192.0.2.1", {"X-Forwarded-For": "10.0.0.2"})) == "192.0.2.1"   # too few hops: peer


@pytest.mark.asyncio
async def test_trusted_header_gives_each_visitor_their_own_bucket_behind_a_proxy(signed_in, monkeypatch):
    await signed_in(email="proxy@example.com")
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "x-forwarded-for")
    async with anon("10.0.0.1") as proxy:   # every request arrives from the same proxy address
        for _ in range(5):
            await proxy.post("/api/auth/login", json={"email": "x@example.com", "password": PASSWORD},
                             headers={"X-Forwarded-For": "203.0.113.50"})
        blocked = await proxy.post("/api/auth/login", json={"email": "x@example.com", "password": PASSWORD},
                                   headers={"X-Forwarded-For": "203.0.113.50"})
        other_visitor = await proxy.post("/api/auth/login", json={"email": "proxy@example.com", "password": "shared-test-password-2026"},
                                         headers={"X-Forwarded-For": "203.0.113.51"})
    assert blocked.status_code == 429
    assert other_visitor.status_code == 200


# ── Per-account login throttling ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_failed_logins_from_many_ips_lock_only_that_account(signed_in):
    await signed_in(email="target@example.com")
    await signed_in(email="bystander@example.com")
    for _ in range(settings.LOGIN_FAILURES_PER_ACCOUNT):
        assert (await login("target@example.com", "wrong-password-xyz")).status_code == 401   # new IP every time
    locked = await login("target@example.com", "shared-test-password-2026")
    assert locked.status_code == 429 and "reset your password" in locked.json()["detail"]
    assert int(locked.headers["retry-after"]) > 60
    assert (await login("bystander@example.com", "shared-test-password-2026")).status_code == 200


@pytest.mark.asyncio
async def test_unknown_addresses_are_throttled_the_same_way(signed_in):
    await signed_in()
    answers = [await login("no-such-user@example.com", "wrong-password-xyz") for _ in range(settings.LOGIN_FAILURES_PER_ACCOUNT + 1)]
    assert answers[-1].status_code == 429
    assert answers[0].json() == {"detail": "Email or password is incorrect."}


@pytest.mark.asyncio
async def test_successful_login_and_password_reset_clear_the_failure_count(signed_in):
    await signed_in(email="clears@example.com")
    for _ in range(settings.LOGIN_FAILURES_PER_ACCOUNT - 1):
        await login("clears@example.com", "wrong-password-xyz")
    assert (await login("clears@example.com", "shared-test-password-2026")).status_code == 200
    for _ in range(settings.LOGIN_FAILURES_PER_ACCOUNT - 1):          # counting restarted from zero
        assert (await login("clears@example.com", "wrong-password-xyz")).status_code == 401
    assert (await login("clears@example.com", "wrong-password-xyz")).status_code == 401
    assert (await login("clears@example.com", "shared-test-password-2026")).status_code == 429
    async with anon() as client:
        await client.post("/api/auth/password-reset/request", json={"email": "clears@example.com"})
        raw = token_from(mails("password_reset")[0])
        await client.post("/api/auth/password-reset/confirm", json={"token": raw, "password": NEW_PASSWORD})
    assert (await login("clears@example.com", NEW_PASSWORD)).status_code == 200


@pytest.mark.asyncio
async def test_rate_limit_keys_never_store_email_addresses(signed_in):
    await signed_in()
    await login("private@example.com", "wrong-password-xyz")
    async with signed_in.sessions() as db:
        keys = (await db.scalars(select(RateLimitBucket.key))).all()
    assert keys and not any("private@example.com" in key for key in keys)


# ── Public routes, headers ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_new_public_routes_refuse_other_sites(signed_in):
    await signed_in()
    async with anon(Origin="https://evil.example") as client:
        for path, body in [("/api/auth/password-reset/request", {"email": "a@example.com"}),
                           ("/api/auth/password-reset/confirm", {"token": "x" * 40, "password": NEW_PASSWORD}),
                           ("/api/auth/verify-email/resend", {"email": "a@example.com"}),
                           ("/api/auth/verify-email/confirm", {"token": "x" * 40})]:
            assert (await client.post(path, json=body)).status_code == 403, path


@pytest.mark.asyncio
async def test_api_responses_carry_a_locked_down_csp():
    async with anon() as client:
        health = await client.get("/api/health")
        docs = await client.get("/api/docs")
    csp = health.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert "content-security-policy" not in docs.headers   # Swagger UI loads from a CDN


# ── Sessions: expiry, logout, cleanup ──────────────────────────────────────

@pytest.mark.asyncio
async def test_expired_session_is_refused_and_removed(signed_in):
    client = await signed_in(email="expiry@example.com")
    async with signed_in.sessions() as db:
        await db.execute(update(AuthSession).values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
        await db.commit()
    response = await client.get("/api/auth/me")
    assert response.status_code == 401 and "expired" in response.json()["detail"]
    async with signed_in.sessions() as db:
        assert (await db.scalars(select(AuthSession))).all() == []


@pytest.mark.asyncio
async def test_session_cookie_lifetime_matches_server_expiry(signed_in):
    await signed_in()
    async with anon() as client:
        response = await client.post("/api/auth/register", json={"email": "cookie-age@example.com", "password": PASSWORD, "display_name": "Cookie User"})
    cookie = response.headers["set-cookie"].lower()
    assert f"max-age={settings.SESSION_MAX_AGE_DAYS * 86400}" in cookie
    async with signed_in.sessions() as db:
        owner = await db.scalar(select(User.id).where(User.email == "cookie-age@example.com"))
        row = (await db.scalars(select(AuthSession).where(AuthSession.user_id == owner))).one()
    expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    remaining = expires - datetime.now(timezone.utc)
    assert timedelta(days=settings.SESSION_MAX_AGE_DAYS) - timedelta(minutes=1) < remaining <= timedelta(days=settings.SESSION_MAX_AGE_DAYS)


@pytest.mark.asyncio
async def test_logout_ends_the_session_on_the_server(signed_in):
    client = await signed_in()
    cookie = client.cookies.get("valuation_session")
    assert (await client.post("/api/auth/logout")).status_code == 204
    async with anon() as replay:
        replay.cookies.set("valuation_session", cookie)
        assert (await replay.get("/api/auth/me")).status_code == 401


@pytest.mark.asyncio
async def test_cleanup_removes_only_dead_rows(signed_in):
    live = await signed_in(email="live@example.com")
    await signed_in(email="dead@example.com")
    from services.session_cleanup import purge_expired
    now = datetime.now(timezone.utc)
    async with signed_in.sessions() as db:
        dead_user = await db.scalar(select(User).where(User.email == "dead@example.com"))
        await db.execute(update(AuthSession).where(AuthSession.user_id == dead_user.id).values(expires_at=now - timedelta(days=1)))
        await db.execute(update(AccountToken).where(AccountToken.user_id == dead_user.id)
                         .values(expires_at=now - timedelta(days=2)))
        db.add(RateLimitBucket(key="old:window", window=1, count=3, reset_at=int(now.timestamp()) - 10))
        await db.commit()
        dry = await purge_expired(db, dry_run=True)
        # Counters created by the requests above may or may not have ended; the old one must have.
        assert dry["expired_sessions"] == 1 and dry["dead_email_tokens"] == 1 and dry["ended_rate_limit_windows"] >= 1
        applied = await purge_expired(db)
        await db.commit()
        assert applied == dry
        assert await db.get(RateLimitBucket, "old:window") is None
        users = (await db.scalars(select(User.email))).all()
        sessions = (await db.scalars(select(AuthSession))).all()
    assert sorted(users) == ["dead@example.com", "live@example.com"]    # no user is ever removed
    assert len(sessions) == 1
    assert (await live.get("/api/auth/me")).status_code == 200


# ── Email delivery and configuration ───────────────────────────────────────

@pytest.mark.asyncio
async def test_resend_request_shape_and_the_key_never_reaches_the_logs(monkeypatch, caplog):
    from pydantic import SecretStr
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "RESEND_API_KEY", SecretStr("re_unit_test_secret_key"))
    monkeypatch.setattr(settings, "EMAIL_FROM", "Startup Valuation <no-reply@example.com>")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["auth"] = str(request.url), request.headers["authorization"]
        seen["idempotency"] = request.headers.get("idempotency-key")
        seen["body"] = request.read().decode()
        return httpx.Response(200, json={"id": "test"})

    message = email_service.password_reset_email("owner@example.com", "https://app.example.com/reset-password#token=abc", 30)
    with caplog.at_level(logging.DEBUG):
        assert await email_service.send_email(message, transport=httpx.MockTransport(handler)) is True
        failed = await email_service.send_email(message, transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert failed is False
    assert seen["url"] == email_service.RESEND_URL and seen["auth"] == "Bearer re_unit_test_secret_key"
    assert seen["idempotency"] and '"to":["owner@example.com"]' in seen["body"].replace(" ", "")
    assert "re_unit_test_secret_key" not in caplog.text
    assert "HTTP 500" in caplog.text
    assert "re_unit_test_secret_key" not in repr(settings)


PROD = {"ENVIRONMENT": "production", "DEBUG": False, "CORS_ORIGINS": "https://app.example.com",
        "EMAIL_PROVIDER": "resend", "RESEND_API_KEY": "re_x", "EMAIL_FROM": "no-reply@example.com",
        "APP_BASE_URL": "https://app.example.com", "CLIENT_IP_HEADER": "x-forwarded-for"}


@pytest.mark.parametrize("change", [
    {"EMAIL_PROVIDER": "log"}, {"RESEND_API_KEY": ""}, {"EMAIL_FROM": ""}, {"APP_BASE_URL": "http://app.example.com"},
    {"EMAIL_VERIFICATION_REQUIRED": False}, {"CLIENT_IP_HEADER": ""}, {"RATE_LIMIT_ENABLED": False},
])
def test_production_refuses_unsafe_account_settings(change):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        Settings(**{**PROD, **change})


def test_production_defaults_require_verification_and_token_lifetimes_are_bounded():
    from pydantic import ValidationError
    assert Settings(**PROD).email_verification_required is True
    assert Settings(ENVIRONMENT="development").email_verification_required is False
    for minutes in (29, 61):
        with pytest.raises(ValidationError):
            Settings(PASSWORD_RESET_TOKEN_MINUTES=minutes)
    assert Settings(PASSWORD_RESET_TOKEN_MINUTES=60).PASSWORD_RESET_TOKEN_MINUTES == 60
