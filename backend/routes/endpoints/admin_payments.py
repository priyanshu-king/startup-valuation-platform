"""Administrator endpoints for manual payment review and payment configuration.

Every route in this router requires explicit administrator authorization
(``users.is_admin=True`` or email listed in ``ADMIN_EMAILS``).
All mutating routes additionally require CSRF token and trusted origin.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from database.session import get_db
from models.billing import PaymentProof, PaymentRequest, PaymentSettings
from models.security import User
from routes.dependencies import CurrentAdmin, require_csrf, require_trusted_origin
from schemas.billing import (
    AdminApproveInput,
    AdminNoteInput,
    AdminPaymentActionResponse,
    AdminPaymentItem,
    AdminPaymentSettingsResponse,
    AdminPaymentSettingsUpdate,
    AdminRejectInput,
    SubscriptionPublic,
)
from services.billing_service import (
    ALLOWED_QR_MIMES,
    MAX_QR_BYTES,
    approve_payment,
    get_or_create_payment_settings,
    reject_payment,
    update_payment_settings,
    validate_uploaded_file,
)
from services.email_service import payment_approved_email, payment_rejected_email, send_email

router = APIRouter()
DbSession = Annotated[AsyncSession, Depends(get_db)]
Mutating = [Depends(require_csrf), Depends(require_trusted_origin)]


def _settings_response(row: PaymentSettings) -> AdminPaymentSettingsResponse:
    return AdminPaymentSettingsResponse(
        upi_id=row.upi_id,
        has_qr=bool(row.upi_qr_data and row.upi_qr_mime),
        account_holder_name=row.account_holder_name,
        bank_name=row.bank_name,
        account_number=row.account_number,
        ifsc_code=row.ifsc_code,
        pro_monthly_inr=row.pro_monthly_inr,
        pro_annual_inr=row.pro_annual_inr,
        advisor_monthly_inr=row.advisor_monthly_inr,
        advisor_annual_inr=row.advisor_annual_inr,
        is_configured=row.is_configured,
        purchases_enabled=bool(row.is_configured and row.purchases_enabled),
        updated_by_id=row.updated_by_id,
        updated_at=row.updated_at,
    )


def _admin_item(
    payment: PaymentRequest,
    customer: User | None,
    reviewer: User | None,
    proof: PaymentProof | None,
) -> AdminPaymentItem:
    return AdminPaymentItem(
        id=payment.id,
        user_id=payment.user_id,
        user_name=customer.display_name if customer else None,
        user_email=customer.email if customer else "deleted-account",
        plan=payment.plan,
        billing_cycle=payment.billing_cycle,
        amount_inr=payment.amount_inr,
        currency=payment.currency,
        utr=payment.utr,
        payment_date=payment.payment_date,
        status=payment.status,
        rejection_reason=payment.rejection_reason,
        admin_note=payment.admin_note,
        proof_filename=proof.filename if proof else None,
        proof_content_type=proof.content_type if proof else None,
        proof_size_bytes=proof.size_bytes if proof else None,
        created_at=payment.created_at,
        reviewed_at=payment.reviewed_at,
        reviewed_by_id=payment.reviewed_by_id,
        reviewed_by_email=reviewer.email if reviewer else None,
        reviewed_by_name=reviewer.display_name if reviewer else None,
    )


async def _load_admin_item(db: AsyncSession, payment: PaymentRequest) -> AdminPaymentItem:
    customer = await db.get(User, payment.user_id)
    reviewer = await db.get(User, payment.reviewed_by_id) if payment.reviewed_by_id else None
    proof = await db.get(PaymentProof, payment.id)
    return _admin_item(payment, customer, reviewer, proof)


@router.get("/payments", response_model=list[AdminPaymentItem], summary="List manual payment requests for admin review")
async def list_payments(
    admin: CurrentAdmin,
    db: DbSession,
    status_filter: Literal["all", "pending", "approved", "rejected"] = Query(default="all", alias="status"),
) -> list[AdminPaymentItem]:
    _ = admin
    stmt = select(PaymentRequest).order_by(PaymentRequest.created_at.desc(), PaymentRequest.id.desc())
    if status_filter != "all":
        stmt = stmt.where(PaymentRequest.status == status_filter)
    payments = (await db.scalars(stmt)).all()
    if not payments:
        return []

    user_ids = {p.user_id for p in payments} | {p.reviewed_by_id for p in payments if p.reviewed_by_id}
    users = (await db.scalars(select(User).where(User.id.in_(user_ids)))).all()
    users_by_id = {u.id: u for u in users}

    proofs = (
        await db.scalars(select(PaymentProof).where(PaymentProof.payment_id.in_([p.id for p in payments])))
    ).all()
    proofs_by_id = {pr.payment_id: pr for pr in proofs}

    return [
        _admin_item(
            p,
            users_by_id.get(p.user_id),
            users_by_id.get(p.reviewed_by_id) if p.reviewed_by_id else None,
            proofs_by_id.get(p.id),
        )
        for p in payments
    ]


@router.get("/payments/{payment_id}/proof", summary="Download or preview any customer's payment proof (admin only)")
async def get_admin_payment_proof(payment_id: int, admin: CurrentAdmin, db: DbSession) -> Response:
    _ = admin
    proof = await db.get(PaymentProof, payment_id)
    if proof is None:
        raise HTTPException(status_code=404, detail="Payment proof not found.")
    return Response(
        content=proof.data,
        media_type=proof.content_type,
        headers={
            "Content-Disposition": f'inline; filename="{proof.filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/payments/{payment_id}/approve",
    response_model=AdminPaymentActionResponse,
    dependencies=Mutating,
    summary="Approve a pending payment and activate/schedule the subscription",
)
async def approve_payment_endpoint(
    payment_id: int,
    payload: AdminApproveInput,
    tasks: BackgroundTasks,
    admin: CurrentAdmin,
    db: DbSession,
) -> AdminPaymentActionResponse:
    payment, subscription, customer = await approve_payment(
        db,
        payment_id=payment_id,
        admin_user=admin,
        admin_note=payload.admin_note,
    )
    tasks.add_task(
        send_email,
        payment_approved_email(
            customer.email,
            user_name=customer.display_name,
            plan=payment.plan,
            billing_cycle=payment.billing_cycle,
            amount_inr=payment.amount_inr,
            utr=payment.utr,
            starts_at=subscription.starts_at,
            expires_at=subscription.expires_at,
            subscription_status=subscription.status,
            plan_url=f"{settings.app_base_url}/app/settings?section=plan",
        ),
    )
    return AdminPaymentActionResponse(
        payment=await _load_admin_item(db, payment),
        subscription=SubscriptionPublic.model_validate(subscription),
    )


@router.post(
    "/payments/{payment_id}/reject",
    response_model=AdminPaymentActionResponse,
    dependencies=Mutating,
    summary="Reject a pending payment without activating any subscription",
)
async def reject_payment_endpoint(
    payment_id: int,
    payload: AdminRejectInput,
    tasks: BackgroundTasks,
    admin: CurrentAdmin,
    db: DbSession,
) -> AdminPaymentActionResponse:
    payment, customer = await reject_payment(
        db,
        payment_id=payment_id,
        admin_user=admin,
        rejection_reason=payload.rejection_reason,
        admin_note=payload.admin_note,
    )
    tasks.add_task(
        send_email,
        payment_rejected_email(
            customer.email,
            user_name=customer.display_name,
            plan=payment.plan,
            billing_cycle=payment.billing_cycle,
            amount_inr=payment.amount_inr,
            utr=payment.utr,
            rejection_reason=payment.rejection_reason or payload.rejection_reason.strip(),
            retry_url=f"{settings.app_base_url}/app/checkout?plan={payment.plan}&billing={payment.billing_cycle}",
        ),
    )
    return AdminPaymentActionResponse(payment=await _load_admin_item(db, payment), subscription=None)


@router.patch(
    "/payments/{payment_id}/note",
    response_model=AdminPaymentItem,
    dependencies=Mutating,
    summary="Update the internal admin note on a payment request",
)
async def update_payment_note(
    payment_id: int,
    payload: AdminNoteInput,
    admin: CurrentAdmin,
    db: DbSession,
) -> AdminPaymentItem:
    _ = admin
    payment = await db.get(PaymentRequest, payment_id)
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    payment.admin_note = payload.admin_note.strip() or None
    await db.flush()
    return await _load_admin_item(db, payment)


@router.get("/payment-settings", response_model=AdminPaymentSettingsResponse, summary="Read manual payment configuration")
async def get_admin_payment_settings(admin: CurrentAdmin, db: DbSession) -> AdminPaymentSettingsResponse:
    _ = admin
    row = await get_or_create_payment_settings(db)
    return _settings_response(row)


@router.put(
    "/payment-settings",
    response_model=AdminPaymentSettingsResponse,
    dependencies=Mutating,
    summary="Update UPI/bank details, prices, and purchase availability",
)
async def put_admin_payment_settings(
    payload: AdminPaymentSettingsUpdate,
    admin: CurrentAdmin,
    db: DbSession,
) -> AdminPaymentSettingsResponse:
    row = await update_payment_settings(db, payload, admin)
    return _settings_response(row)


@router.put(
    "/payment-settings/qr",
    response_model=AdminPaymentSettingsResponse,
    dependencies=Mutating,
    summary="Upload or replace the UPI QR code image",
)
async def upload_payment_qr(
    admin: CurrentAdmin,
    db: DbSession,
    qr: UploadFile = File(...),
) -> AdminPaymentSettingsResponse:
    raw = await qr.read(MAX_QR_BYTES + 1)
    _, detected_mime, _ = validate_uploaded_file(
        raw,
        qr.filename,
        qr.content_type,
        allowed_mimes=ALLOWED_QR_MIMES,
        max_bytes=MAX_QR_BYTES,
        label="UPI QR image",
    )
    row = await get_or_create_payment_settings(db)
    row.upi_qr_data = raw
    row.upi_qr_mime = detected_mime
    row.updated_by_id = admin.id
    row.updated_at = datetime.now(timezone.utc)
    await db.flush()
    return _settings_response(row)


@router.delete(
    "/payment-settings/qr",
    response_model=AdminPaymentSettingsResponse,
    dependencies=Mutating,
    summary="Remove the uploaded UPI QR code image",
)
async def delete_payment_qr(admin: CurrentAdmin, db: DbSession) -> AdminPaymentSettingsResponse:
    row = await get_or_create_payment_settings(db)
    row.upi_qr_data = None
    row.upi_qr_mime = None
    row.updated_by_id = admin.id
    row.updated_at = datetime.now(timezone.utc)
    await db.flush()
    return _settings_response(row)
