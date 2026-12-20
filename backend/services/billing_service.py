"""Manual payment processing, file validation, settings, and subscription transitions."""

from __future__ import annotations

import hashlib
import os
import re
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import and_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.billing import (
    DEFAULT_ADVISOR_ANNUAL_INR,
    DEFAULT_ADVISOR_MONTHLY_INR,
    DEFAULT_PLACEHOLDER_ACCOUNT_HOLDER,
    DEFAULT_PLACEHOLDER_ACCOUNT_NUMBER,
    DEFAULT_PLACEHOLDER_BANK_NAME,
    DEFAULT_PLACEHOLDER_IFSC,
    DEFAULT_PLACEHOLDER_UPI_ID,
    DEFAULT_PRO_ANNUAL_INR,
    DEFAULT_PRO_MONTHLY_INR,
    PaymentProof,
    PaymentRequest,
    PaymentSettings,
    Subscription,
)
from models.security import User
from schemas.billing import AdminPaymentSettingsUpdate, PlanCatalogItem

PLAN_NAMES = {"pro": "Pro", "advisor": "Advisor"}
PLAN_RANK = {"free": 0, "pro": 1, "advisor": 2}
BILLING_DAYS = {"monthly": 30, "annual": 365}

MAX_PROOF_BYTES = 5 * 1024 * 1024   # 5 MB
MAX_QR_BYTES = 1 * 1024 * 1024      # 1 MB

ALLOWED_PROOF_MIMES = {"image/png", "image/jpeg", "image/webp", "application/pdf"}
ALLOWED_QR_MIMES = {"image/png", "image/jpeg", "image/webp"}

EXT_TO_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}

_IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
_UTR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_]{5,63}$")
_UPI_RE = re.compile(r"^[A-Za-z0-9._\-]{2,}@[A-Za-z0-9.\-]{2,}$")
_ACCOUNT_NUMBER_RE = re.compile(r"^[0-9]{6,22}$")
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._\-]+")


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def is_placeholder(value: str | None) -> bool:
    if not value:
        return True
    cleaned = value.strip()
    return not cleaned or cleaned.startswith("[PLACEHOLDER")


def settings_are_complete(row: PaymentSettings) -> bool:
    if any(
        is_placeholder(val)
        for val in (row.upi_id, row.account_holder_name, row.bank_name, row.account_number, row.ifsc_code)
    ):
        return False
    if not _UPI_RE.fullmatch(row.upi_id.strip()):
        return False
    if not _ACCOUNT_NUMBER_RE.fullmatch(re.sub(r"\s+", "", row.account_number)):
        return False
    if not _IFSC_RE.fullmatch(row.ifsc_code.strip().upper()):
        return False
    return all(
        isinstance(price, int) and 1 <= price <= 1_000_000
        for price in (row.pro_monthly_inr, row.pro_annual_inr, row.advisor_monthly_inr, row.advisor_annual_inr)
    )


def plan_catalog(row: PaymentSettings) -> list[PlanCatalogItem]:
    return [
        PlanCatalogItem(
            plan="pro",
            name="Pro",
            monthly_inr=row.pro_monthly_inr,
            annual_inr=row.pro_annual_inr,
        ),
        PlanCatalogItem(
            plan="advisor",
            name="Advisor",
            monthly_inr=row.advisor_monthly_inr,
            annual_inr=row.advisor_annual_inr,
        ),
    ]


def price_for(row: PaymentSettings, plan: str, billing_cycle: str) -> int:
    mapping = {
        ("pro", "monthly"): row.pro_monthly_inr,
        ("pro", "annual"): row.pro_annual_inr,
        ("advisor", "monthly"): row.advisor_monthly_inr,
        ("advisor", "annual"): row.advisor_annual_inr,
    }
    if (plan, billing_cycle) not in mapping:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid plan or billing cycle.")
    return int(mapping[(plan, billing_cycle)])


async def get_or_create_payment_settings(db: AsyncSession) -> PaymentSettings:
    row = await db.get(PaymentSettings, 1)
    if row is not None:
        return row
    row = PaymentSettings(
        id=1,
        upi_id=DEFAULT_PLACEHOLDER_UPI_ID,
        account_holder_name=DEFAULT_PLACEHOLDER_ACCOUNT_HOLDER,
        bank_name=DEFAULT_PLACEHOLDER_BANK_NAME,
        account_number=DEFAULT_PLACEHOLDER_ACCOUNT_NUMBER,
        ifsc_code=DEFAULT_PLACEHOLDER_IFSC,
        pro_monthly_inr=DEFAULT_PRO_MONTHLY_INR,
        pro_annual_inr=DEFAULT_PRO_ANNUAL_INR,
        advisor_monthly_inr=DEFAULT_ADVISOR_MONTHLY_INR,
        advisor_annual_inr=DEFAULT_ADVISOR_ANNUAL_INR,
        is_configured=False,
        purchases_enabled=False,
    )
    db.add(row)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        existing = await db.get(PaymentSettings, 1)
        if existing is None:
            raise
        return existing
    return row


async def update_payment_settings(
    db: AsyncSession,
    payload: AdminPaymentSettingsUpdate,
    admin_user: User,
) -> PaymentSettings:
    row = await get_or_create_payment_settings(db)
    upi_id = payload.upi_id.strip()
    holder = payload.account_holder_name.strip()
    bank = payload.bank_name.strip()
    account_number = re.sub(r"\s+", "", payload.account_number.strip())
    ifsc = payload.ifsc_code.strip().upper()

    if not is_placeholder(upi_id) and not _UPI_RE.fullmatch(upi_id):
        raise HTTPException(status_code=422, detail="Enter a valid UPI ID (for example: name@bank).")
    if not is_placeholder(account_number) and not _ACCOUNT_NUMBER_RE.fullmatch(account_number):
        raise HTTPException(status_code=422, detail="Account number must contain 6 to 22 digits.")
    if not is_placeholder(ifsc) and not _IFSC_RE.fullmatch(ifsc):
        raise HTTPException(status_code=422, detail="IFSC code must be 11 characters (e.g. HDFC0001234).")

    row.upi_id = upi_id
    row.account_holder_name = holder
    row.bank_name = bank
    row.account_number = account_number
    row.ifsc_code = ifsc
    row.pro_monthly_inr = payload.pro_monthly_inr
    row.pro_annual_inr = payload.pro_annual_inr
    row.advisor_monthly_inr = payload.advisor_monthly_inr
    row.advisor_annual_inr = payload.advisor_annual_inr

    complete = settings_are_complete(row)
    row.is_configured = complete

    if payload.purchases_enabled and not complete:
        raise HTTPException(
            status_code=422,
            detail=(
                "Complete all UPI ID and bank transfer fields with real non-placeholder values "
                "before enabling purchases."
            ),
        )
    row.purchases_enabled = bool(payload.purchases_enabled and complete)
    row.updated_by_id = admin_user.id
    row.updated_at = datetime.now(timezone.utc)
    await db.flush()
    return row


def normalize_utr(raw: str) -> tuple[str, str]:
    display = re.sub(r"\s+", "", (raw or "").strip())
    if not _UTR_RE.fullmatch(display):
        raise HTTPException(
            status_code=422,
            detail="Enter a valid transaction reference / UTR (6–64 letters, digits, hyphens, or underscores).",
        )
    return display, display.upper()


def _detect_mime(raw: bytes) -> str | None:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def _sanitize_filename(filename: str | None, detected_mime: str) -> str:
    default_ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "application/pdf": ".pdf"}
    base = os.path.basename(filename or "").strip()
    base = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    if not base:
        return f"proof{default_ext[detected_mime]}"
    return base[:180]


def validate_uploaded_file(
    raw: bytes,
    filename: str | None,
    declared_mime: str | None,
    *,
    allowed_mimes: set[str],
    max_bytes: int,
    label: str = "file",
) -> tuple[str, str, str]:
    """Validate uploaded bytes strictly by size and magic-byte signature.

    Returns ``(sanitized_filename, detected_mime, sha256_hex)``.
    """
    if not raw:
        raise HTTPException(status_code=422, detail=f"The uploaded {label} is empty.")
    if len(raw) > max_bytes:
        limit_mb = max_bytes / (1024 * 1024)
        raise HTTPException(
            status_code=422,
            detail=f"The uploaded {label} exceeds the {limit_mb:g} MB limit.",
        )

    detected = _detect_mime(raw)
    if detected is None or detected not in allowed_mimes:
        allowed_labels = ", ".join(sorted(m.split("/")[-1].upper() for m in allowed_mimes))
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported {label} format. Allowed formats: {allowed_labels}.",
        )

    ext = os.path.splitext(filename or "")[1].lower()
    if ext and ext in EXT_TO_MIME and EXT_TO_MIME[ext] != detected:
        raise HTTPException(
            status_code=422,
            detail=f"The {label} extension does not match its actual file content.",
        )

    if declared_mime and declared_mime.lower() not in {"application/octet-stream", ""}:
        if declared_mime.lower() == "image/jpg":
            declared_norm = "image/jpeg"
        else:
            declared_norm = declared_mime.lower()
        if declared_norm != detected:
            raise HTTPException(
                status_code=422,
                detail=f"The {label} content type does not match its actual file content.",
            )

    safe_name = _sanitize_filename(filename, detected)
    digest = hashlib.sha256(raw).hexdigest()
    return safe_name, detected, digest


async def sync_user_subscription_state(db: AsyncSession, user: User) -> tuple[Subscription | None, Subscription | None]:
    """Expire ended active subscriptions and promote due scheduled downgrades.

    Returns ``(active_subscription, scheduled_subscription)``.
    """
    now = datetime.now(timezone.utc)
    rows = (
        await db.scalars(
            select(Subscription)
            .where(Subscription.user_id == user.id, Subscription.status.in_(("active", "scheduled")))
            .order_by(Subscription.starts_at.asc(), Subscription.id.asc())
        )
    ).all()

    dirty = False
    active: Subscription | None = None
    scheduled: Subscription | None = None

    for sub in rows:
        starts = _as_utc(sub.starts_at)
        expires = _as_utc(sub.expires_at)
        if expires is not None and expires <= now:
            sub.status = "expired"
            dirty = True
            continue
        if sub.status == "active":
            active = sub
        elif sub.status == "scheduled":
            if active is None and starts is not None and starts <= now:
                sub.status = "active"
                active = sub
                dirty = True
            else:
                scheduled = sub

    target_plan = active.plan if active is not None else "free"
    target_expiry = _as_utc(active.expires_at) if active is not None else None
    if (user.current_plan or "free") != target_plan or _as_utc(user.plan_expires_at) != target_expiry:
        user.current_plan = target_plan
        user.plan_expires_at = target_expiry
        dirty = True

    if dirty:
        await db.flush()
    return active, scheduled


async def submit_manual_payment(
    db: AsyncSession,
    *,
    user: User,
    plan: str,
    billing_cycle: str,
    utr_raw: str,
    payment_date: date,
    expected_amount_inr: int | None,
    proof_bytes: bytes,
    filename: str | None,
    content_type: str | None,
) -> tuple[PaymentRequest, PaymentProof]:
    """Validate and record a ``pending`` manual payment claim. Never activates a plan."""
    settings_row = await get_or_create_payment_settings(db)
    if not settings_row.is_configured or not settings_row.purchases_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Manual purchases are not enabled yet. Please try again after the administrator finishes setup.",
        )

    plan_key = (plan or "").strip().lower()
    cycle_key = (billing_cycle or "").strip().lower()
    authoritative_amount = price_for(settings_row, plan_key, cycle_key)

    if expected_amount_inr is not None and int(expected_amount_inr) != authoritative_amount:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"The payable amount for {PLAN_NAMES[plan_key]} ({cycle_key}) is ₹{authoritative_amount:,}. "
                "Please refresh the checkout page and try again."
            ),
        )

    today = datetime.now(timezone.utc).date()
    if payment_date > today + timedelta(days=1):
        raise HTTPException(status_code=422, detail="Payment date cannot be in the future.")
    if payment_date < today - timedelta(days=90):
        raise HTTPException(status_code=422, detail="Payment date must be within the last 90 days.")

    utr_display, utr_normalized = normalize_utr(utr_raw)

    # Duplicate UTR check: strictly block pending and approved; allow resubmission if previous was rejected.
    conflict = await db.scalar(
        select(PaymentRequest.id).where(
            PaymentRequest.utr_normalized == utr_normalized,
            PaymentRequest.status.in_(("pending", "approved")),
        )
    )
    if conflict is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "This transaction reference / UTR has already been submitted and is pending review or approved. "
                "Please check your payment history."
            ),
        )

    safe_name, detected_mime, sha256 = validate_uploaded_file(
        proof_bytes,
        filename,
        content_type,
        allowed_mimes=ALLOWED_PROOF_MIMES,
        max_bytes=MAX_PROOF_BYTES,
        label="payment proof",
    )

    now = datetime.now(timezone.utc)
    payment = PaymentRequest(
        user_id=user.id,
        plan=plan_key,
        billing_cycle=cycle_key,
        amount_inr=authoritative_amount,
        currency="INR",
        utr=utr_display,
        utr_normalized=utr_normalized,
        payment_date=payment_date,
        status="pending",
    )
    db.add(payment)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This transaction reference / UTR has already been submitted and is pending review or approved.",
        ) from exc

    proof = PaymentProof(
        payment_id=payment.id,
        filename=safe_name,
        content_type=detected_mime,
        size_bytes=len(proof_bytes),
        sha256=sha256,
        data=proof_bytes,
        created_at=now,
    )
    db.add(proof)
    await db.flush()
    await db.refresh(payment, attribute_names=["created_at", "updated_at"])
    return payment, proof


async def approve_payment(
    db: AsyncSession,
    *,
    payment_id: int,
    admin_user: User,
    admin_note: str | None = None,
) -> tuple[PaymentRequest, Subscription, User]:
    """Atomically approve a pending payment and apply safe subscription transitions.

    Rules when a user already has an active subscription:
    - Free / expired: start immediately (``now`` to ``now + duration``).
    - Same plan renewal: supersede old active row, extend from ``old.expires_at``.
    - Upgrade (``pro`` → ``advisor``): supersede old active row, activate new plan immediately.
    - Downgrade (``advisor`` → ``pro``): keep active ``advisor`` untouched, queue ``pro``
      as ``scheduled`` starting at ``advisor.expires_at`` (extending any existing scheduled row).
    """
    now = datetime.now(timezone.utc)
    cleaned_note = admin_note.strip() if admin_note is not None else None

    values: dict = {
        "status": "approved",
        "reviewed_by_id": admin_user.id,
        "reviewed_at": now,
        "updated_at": now,
    }
    if cleaned_note is not None:
        values["admin_note"] = cleaned_note or None

    result = await db.execute(
        update(PaymentRequest)
        .where(and_(PaymentRequest.id == payment_id, PaymentRequest.status == "pending"))
        .values(**values)
    )
    if result.rowcount != 1:
        existing = await db.get(PaymentRequest, payment_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Payment request not found.")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This payment is already {existing.status} and cannot be approved again.",
        )

    payment = await db.get(PaymentRequest, payment_id)
    assert payment is not None
    # Ensure we read updated values after the bulk UPDATE statement.
    await db.refresh(payment)

    duplicate_sub = await db.scalar(select(Subscription.id).where(Subscription.payment_id == payment.id))
    if duplicate_sub is not None:
        raise HTTPException(status_code=409, detail="A subscription has already been created for this payment.")

    user = await db.get(User, payment.user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Customer account not found.")

    active, scheduled = await sync_user_subscription_state(db, user)
    duration = timedelta(days=BILLING_DAYS[payment.billing_cycle])

    new_rank = PLAN_RANK.get(payment.plan, 0)
    active_rank = PLAN_RANK.get(active.plan, 0) if active is not None else 0

    if active is None:
        sub_status = "active"
        starts_at = now
        expires_at = now + duration
    elif new_rank == active_rank:
        # Same-plan renewal: extend from current expiry, preserve history.
        active.status = "superseded"
        base = max(now, _as_utc(active.expires_at) or now)
        sub_status = "active"
        starts_at = now
        expires_at = base + duration
    elif new_rank > active_rank:
        # Upgrade: immediately activate higher tier and supersede lower tier.
        active.status = "superseded"
        sub_status = "active"
        starts_at = now
        expires_at = now + duration
    else:
        # Downgrade: preserve active higher tier; schedule lower tier after expiry.
        base = _as_utc(active.expires_at) or now
        if scheduled is not None:
            scheduled_end = _as_utc(scheduled.expires_at) or base
            if scheduled.plan == payment.plan and scheduled_end > base:
                scheduled.status = "superseded"
                base = scheduled_end
            else:
                scheduled.status = "superseded"
        sub_status = "scheduled"
        starts_at = base
        expires_at = base + duration

    subscription = Subscription(
        user_id=user.id,
        payment_id=payment.id,
        plan=payment.plan,
        billing_cycle=payment.billing_cycle,
        status=sub_status,
        starts_at=starts_at,
        expires_at=expires_at,
        approved_by_id=admin_user.id,
    )
    db.add(subscription)

    if sub_status == "active":
        user.current_plan = payment.plan
        user.plan_expires_at = expires_at

    try:
        await db.flush()
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A subscription has already been activated for this payment.",
        ) from exc

    await db.refresh(subscription, attribute_names=["created_at", "updated_at"])
    return payment, subscription, user


async def reject_payment(
    db: AsyncSession,
    *,
    payment_id: int,
    admin_user: User,
    rejection_reason: str,
    admin_note: str | None = None,
) -> tuple[PaymentRequest, User]:
    """Atomically reject a pending payment without touching any active subscription."""
    reason = rejection_reason.strip()
    if len(reason) < 5:
        raise HTTPException(status_code=422, detail="Provide a clear rejection reason (at least 5 characters).")

    now = datetime.now(timezone.utc)
    values: dict = {
        "status": "rejected",
        "rejection_reason": reason,
        "reviewed_by_id": admin_user.id,
        "reviewed_at": now,
        "updated_at": now,
    }
    if admin_note is not None:
        values["admin_note"] = admin_note.strip() or None

    result = await db.execute(
        update(PaymentRequest)
        .where(and_(PaymentRequest.id == payment_id, PaymentRequest.status == "pending"))
        .values(**values)
    )
    if result.rowcount != 1:
        existing = await db.get(PaymentRequest, payment_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Payment request not found.")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This payment is already {existing.status} and cannot be rejected.",
        )

    payment = await db.get(PaymentRequest, payment_id)
    assert payment is not None
    await db.refresh(payment)
    user = await db.get(User, payment.user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Customer account not found.")
    return payment, user
