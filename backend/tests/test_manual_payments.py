"""Comprehensive tests for manual payments, admin approval, UTR rules,
subscription upgrade/downgrade/renewal logic, file upload validation,
security authorization, and Alembic migration 20261220_01.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from core.config import settings
from main import app
from models.billing import PaymentProof, PaymentRequest, PaymentSettings, Subscription
from models.security import User
from scripts.promote_admin import set_admin_flag
from services import email_service
from services.billing_service import sync_user_subscription_state

BACKEND_DIR = Path(__file__).resolve().parents[1]

# Minimal valid PNG / PDF magic bytes for upload verification.
VALID_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
VALID_PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
FAKE_PNG = b"<html><script>alert(1)</script></html>"

REAL_SETTINGS = {
    "upi_id": "merchant.test@okicici",
    "account_holder_name": "Startup Valuation Test Pvt Ltd",
    "bank_name": "Example National Bank",
    "account_number": "123456789012",
    "ifsc_code": "HDFC0001234",
    "pro_monthly_inr": 999,
    "pro_annual_inr": 9990,
    "advisor_monthly_inr": 2999,
    "advisor_annual_inr": 29990,
    "purchases_enabled": True,
}


@pytest.fixture(autouse=True)
def _memory_email(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "memory")
    monkeypatch.setattr(settings, "ADMIN_EMAILS", "")
    monkeypatch.setattr(settings, "ADMIN_NOTIFICATION_EMAIL", "")
    email_service.OUTBOX.clear()
    yield email_service.OUTBOX
    email_service.OUTBOX.clear()


async def _make_admin(signed_in, email: str = "admin.owner@example.com"):
    client = await signed_in(email=email)
    async with signed_in.sessions() as db:
        await set_admin_flag(db, email, grant=True)
        await db.commit()
    return client


async def _configure_and_enable(admin_client, **overrides):
    payload = {**REAL_SETTINGS, **overrides}
    res = await admin_client.put("/api/admin/payment-settings", json=payload)
    assert res.status_code == 200, res.text
    return res.json()


def _proof_files(name="receipt.png", content=VALID_PNG, mime="image/png"):
    return {"proof": (name, content, mime)}


def _payment_data(plan="pro", billing_cycle="monthly", utr="UTR123456789", payment_date=None, expected_amount=None):
    data = {
        "plan": plan,
        "billing_cycle": billing_cycle,
        "utr": utr,
        "payment_date": (payment_date or date.today()).isoformat(),
    }
    if expected_amount is not None:
        data["expected_amount_inr"] = str(expected_amount)
    return data


@pytest.mark.asyncio
async def test_default_placeholders_block_purchases_and_hide_bank_details_from_public(signed_in):
    customer = await signed_in(email="buyer@example.com")
    async with AsyncClient(transport=ASGITransport(app=app, client=("10.9.0.1", 1)), base_url="http://test") as anon:
        catalog = await anon.get("/api/payments/plans")
    assert catalog.status_code == 200
    body = catalog.json()
    assert body["purchases_enabled"] is False
    assert body["is_configured"] is False
    assert "upi_id" not in body and "account_number" not in body and "ifsc_code" not in body
    by_plan = {p["plan"]: p for p in body["plans"]}
    assert by_plan["pro"]["monthly_inr"] == 999
    assert by_plan["pro"]["annual_inr"] == 9990
    assert by_plan["advisor"]["monthly_inr"] == 2999
    assert by_plan["advisor"]["annual_inr"] == 29990

    # Submission must be refused while placeholders / purchases_enabled=False.
    submit = await customer.post("/api/payments/submit", data=_payment_data(), files=_proof_files())
    assert submit.status_code == 400
    assert "not enabled" in submit.json()["detail"].lower()


@pytest.mark.asyncio
async def test_admin_notification_email_never_grants_admin_access(signed_in, monkeypatch):
    notif_user = await signed_in(email="alerts@example.com")
    monkeypatch.setattr(settings, "ADMIN_NOTIFICATION_EMAIL", "alerts@example.com")

    assert (await notif_user.get("/api/auth/me")).json()["user"]["is_admin"] is False
    assert (await notif_user.get("/api/admin/payments")).status_code == 403
    assert (await notif_user.get("/api/admin/payment-settings")).status_code == 403
    assert (await notif_user.put("/api/admin/payment-settings", json=REAL_SETTINGS)).status_code == 403


@pytest.mark.asyncio
async def test_explicit_admin_emails_and_is_admin_flag_grant_access(signed_in, monkeypatch):
    env_admin = await signed_in(email="ops-admin@example.com")
    flag_admin = await _make_admin(signed_in, email="db-admin@example.com")
    regular = await signed_in(email="normal@example.com")

    monkeypatch.setattr(settings, "ADMIN_EMAILS", "OPS-ADMIN@example.com, second@example.com")

    assert (await env_admin.get("/api/auth/me")).json()["user"]["is_admin"] is True
    assert (await env_admin.get("/api/admin/payments")).status_code == 200
    assert (await flag_admin.get("/api/auth/me")).json()["user"]["is_admin"] is True
    assert (await flag_admin.get("/api/admin/payment-settings")).status_code == 200

    assert (await regular.get("/api/auth/me")).json()["user"]["is_admin"] is False
    assert (await regular.get("/api/admin/payments")).status_code == 403

    # Revoking flag_admin removes access immediately.
    async with signed_in.sessions() as db:
        await set_admin_flag(db, "db-admin@example.com", grant=False)
        await db.commit()
    assert (await flag_admin.get("/api/admin/payments")).status_code == 403


@pytest.mark.asyncio
async def test_cannot_enable_purchases_with_placeholder_values(signed_in):
    admin = await _make_admin(signed_in)
    bad = await admin.put("/api/admin/payment-settings", json={
        **REAL_SETTINGS,
        "upi_id": "[PLACEHOLDER — Configure UPI ID in Admin Settings]",
        "purchases_enabled": True,
    })
    assert bad.status_code == 422
    assert "placeholder" in bad.json()["detail"].lower()


@pytest.mark.asyncio
async def test_qr_upload_and_authenticated_stream(signed_in):
    admin = await _make_admin(signed_in)
    customer = await signed_in(email="qr-viewer@example.com")

    spoofed = await admin.put("/api/admin/payment-settings/qr", files={"qr": ("qr.png", FAKE_PNG, "image/png")})
    assert spoofed.status_code == 422

    uploaded = await admin.put("/api/admin/payment-settings/qr", files={"qr": ("qr.png", VALID_PNG, "image/png")})
    assert uploaded.status_code == 200 and uploaded.json()["has_qr"] is True

    qr = await customer.get("/api/payments/qr")
    assert qr.status_code == 200
    assert qr.headers["content-type"] == "image/png"
    assert qr.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in qr.headers["cache-control"]
    assert qr.content == VALID_PNG

    removed = await admin.delete("/api/admin/payment-settings/qr")
    assert removed.status_code == 200 and removed.json()["has_qr"] is False
    assert (await customer.get("/api/payments/qr")).status_code == 404


@pytest.mark.asyncio
async def test_submit_validation_price_tampering_and_proof_privacy(signed_in, monkeypatch):
    admin = await _make_admin(signed_in)
    customer = await signed_in(email="founder.pay@example.com")
    other = await signed_in(email="other.user@example.com")
    monkeypatch.setattr(settings, "ADMIN_NOTIFICATION_EMAIL", "owner-notify@example.org")
    await _configure_and_enable(admin)

    # Price tampering rejected.
    tampered = await customer.post(
        "/api/payments/submit",
        data=_payment_data(expected_amount=1),
        files=_proof_files(),
    )
    assert tampered.status_code == 409

    # Spoofed image magic bytes rejected.
    fake = await customer.post(
        "/api/payments/submit",
        data=_payment_data(utr="UTRFAKE0001"),
        files=_proof_files(content=FAKE_PNG),
    )
    assert fake.status_code == 422

    # Oversized file (>5 MB) rejected.
    big = await customer.post(
        "/api/payments/submit",
        data=_payment_data(utr="UTRBIG00001"),
        files=_proof_files(content=VALID_PNG + b"\x00" * (5 * 1024 * 1024)),
    )
    assert big.status_code == 422

    # Valid submission creates PENDING request and NEVER activates subscription.
    created = await customer.post(
        "/api/payments/submit",
        data=_payment_data(utr="UTR20261220A", expected_amount=999),
        files=_proof_files(name="receipt.pdf", content=VALID_PDF, mime="application/pdf"),
    )
    assert created.status_code == 201, created.text
    payment = created.json()
    assert payment["status"] == "pending"
    assert payment["amount_inr"] == 999
    assert "admin_note" not in payment

    # User stays on free plan while pending.
    mine = (await customer.get("/api/payments/mine")).json()
    assert mine["current_plan"] == "free"
    assert mine["has_pending_payment"] is True
    assert "admin_note" not in mine["payments"][0]

    # Proof is private: owner & admin can read; another user gets 404.
    assert (await customer.get(f"/api/payments/{payment['id']}/proof")).status_code == 200
    assert (await admin.get(f"/api/admin/payments/{payment['id']}/proof")).status_code == 200
    assert (await other.get(f"/api/payments/{payment['id']}/proof")).status_code == 404

    # Admin notification queued.
    admin_mails = [m for m in email_service.OUTBOX if m.kind == "admin_payment_submitted"]
    assert len(admin_mails) == 1 and "UTR20261220A" in admin_mails[0].text


@pytest.mark.asyncio
async def test_duplicate_utr_blocked_when_pending_or_approved_allowed_after_rejection(signed_in):
    admin = await _make_admin(signed_in)
    customer = await signed_in(email="utr.rules@example.com")
    await _configure_and_enable(admin)

    first = await customer.post(
        "/api/payments/submit",
        data=_payment_data(utr="UTR-SHARED-001"),
        files=_proof_files(),
    )
    assert first.status_code == 201
    first_id = first.json()["id"]

    # Duplicate while pending (case-insensitive) -> 409.
    dup_pending = await customer.post(
        "/api/payments/submit",
        data=_payment_data(utr="utr-shared-001"),
        files=_proof_files(),
    )
    assert dup_pending.status_code == 409

    # Reject first submission (internal note must not leak to customer).
    rejected = await admin.post(
        f"/api/admin/payments/{first_id}/reject",
        json={"rejection_reason": "Screenshot is blurry, please re-upload.", "admin_note": "Secret internal check"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["payment"]["status"] == "rejected"
    assert rejected.json()["payment"]["admin_note"] == "Secret internal check"

    # Customer stays Free, sees rejection reason, never sees admin_note.
    mine = (await customer.get("/api/payments/mine")).json()
    assert mine["current_plan"] == "free"
    assert mine["payments"][0]["rejection_reason"] == "Screenshot is blurry, please re-upload."
    assert "admin_note" not in mine["payments"][0]

    # Resubmitting same UTR after rejection is ALLOWED; history preserves both rows.
    resubmit = await customer.post(
        "/api/payments/submit",
        data=_payment_data(utr="UTR-SHARED-001"),
        files=_proof_files(),
    )
    assert resubmit.status_code == 201
    second_id = resubmit.json()["id"]
    assert second_id != first_id

    # Approve second submission.
    approved = await admin.post(
        f"/api/admin/payments/{second_id}/approve",
        json={"admin_note": "Matched bank statement"},
    )
    assert approved.status_code == 200
    assert approved.json()["subscription"]["status"] == "active"
    assert approved.json()["payment"]["reviewed_by_email"] == "admin.owner@example.com"

    # Duplicate approval blocked -> 409.
    double_approve = await admin.post(f"/api/admin/payments/{second_id}/approve", json={})
    assert double_approve.status_code == 409

    # Duplicate UTR while approved -> 409.
    dup_approved = await customer.post(
        "/api/payments/submit",
        data=_payment_data(utr="UTR-SHARED-001"),
        files=_proof_files(),
    )
    assert dup_approved.status_code == 409

    # User sees full history (2 rows: rejected + approved) and active Pro plan.
    mine_after = (await customer.get("/api/payments/mine")).json()
    assert mine_after["current_plan"] == "pro"
    assert mine_after["plan_expires_at"] is not None
    assert sorted(p["status"] for p in mine_after["payments"]) == ["approved", "rejected"]

    # Both rejection and approval emails were sent.
    assert any(m.kind == "payment_rejected" for m in email_service.OUTBOX)
    assert any(m.kind == "payment_approved" for m in email_service.OUTBOX)


@pytest.mark.asyncio
async def test_subscription_renewal_upgrade_and_scheduled_downgrade(signed_in):
    admin = await _make_admin(signed_in)
    customer = await signed_in(email="lifecycle@example.com")
    await _configure_and_enable(admin)

    # 1. Initial Pro monthly activation.
    p1 = (await customer.post(
        "/api/payments/submit",
        data=_payment_data(plan="pro", billing_cycle="monthly", utr="UTRLIFE0001"),
        files=_proof_files(),
    )).json()["id"]
    sub1 = (await admin.post(f"/api/admin/payments/{p1}/approve", json={})).json()["subscription"]
    assert sub1["plan"] == "pro" and sub1["status"] == "active"
    exp1 = datetime.fromisoformat(sub1["expires_at"])

    # 2. Same-plan renewal extends from existing expiry (30 days added to exp1).
    p2 = (await customer.post(
        "/api/payments/submit",
        data=_payment_data(plan="pro", billing_cycle="monthly", utr="UTRLIFE0002"),
        files=_proof_files(),
    )).json()["id"]
    sub2 = (await admin.post(f"/api/admin/payments/{p2}/approve", json={})).json()["subscription"]
    exp2 = datetime.fromisoformat(sub2["expires_at"])
    assert abs((exp2 - exp1) - timedelta(days=30)) < timedelta(seconds=5)

    # 3. Upgrade Pro -> Advisor activates immediately and supersedes Pro.
    p3 = (await customer.post(
        "/api/payments/submit",
        data=_payment_data(plan="advisor", billing_cycle="monthly", utr="UTRLIFE0003"),
        files=_proof_files(),
    )).json()["id"]
    sub3 = (await admin.post(f"/api/admin/payments/{p3}/approve", json={})).json()["subscription"]
    assert sub3["plan"] == "advisor" and sub3["status"] == "active"
    assert (await customer.get("/api/auth/me")).json()["user"]["current_plan"] == "advisor"

    # 4. Downgrade Advisor -> Pro schedules Pro after Advisor expires; Advisor stays active.
    p4 = (await customer.post(
        "/api/payments/submit",
        data=_payment_data(plan="pro", billing_cycle="annual", utr="UTRLIFE0004"),
        files=_proof_files(),
    )).json()["id"]
    sub4 = (await admin.post(f"/api/admin/payments/{p4}/approve", json={})).json()["subscription"]
    assert sub4["plan"] == "pro" and sub4["status"] == "scheduled"
    assert (await customer.get("/api/auth/me")).json()["user"]["current_plan"] == "advisor"
    assert sub4["starts_at"] == sub3["expires_at"]

    # 5. Simulate Advisor expiry -> sync promotes scheduled Pro to active automatically.
    async with signed_in.sessions() as db:
        past = datetime.now(timezone.utc) - timedelta(seconds=5)
        adv_sub = await db.get(Subscription, sub3["id"])
        adv_sub.expires_at = past
        pro_sub = await db.get(Subscription, sub4["id"])
        pro_sub.starts_at = past
        pro_sub.expires_at = past + timedelta(days=365)
        user = await db.scalar(select(User).where(User.email == "lifecycle@example.com"))
        active, scheduled = await sync_user_subscription_state(db, user)
        await db.commit()
    assert active is not None and active.plan == "pro" and active.status == "active"
    assert scheduled is None
    assert (await customer.get("/api/auth/me")).json()["user"]["current_plan"] == "pro"


def test_alembic_migration_20261220_01_upgrade_and_downgrade(tmp_path):
    db_file = tmp_path / "migration_test.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_file.as_posix()}"}
    repo_root = BACKEND_DIR.parent
    alembic_cmd = [sys.executable, "-m", "alembic"]

    up = subprocess.run([*alembic_cmd, "upgrade", "head"], cwd=repo_root, env=env, capture_output=True, text=True)
    assert up.returncode == 0, f"{up.stdout}\n{up.stderr}"

    down = subprocess.run([*alembic_cmd, "downgrade", "20261215_01"], cwd=repo_root, env=env, capture_output=True, text=True)
    assert down.returncode == 0, f"{down.stdout}\n{down.stderr}"

    re_up = subprocess.run([*alembic_cmd, "upgrade", "head"], cwd=repo_root, env=env, capture_output=True, text=True)
    assert re_up.returncode == 0, f"{re_up.stdout}\n{re_up.stderr}"
