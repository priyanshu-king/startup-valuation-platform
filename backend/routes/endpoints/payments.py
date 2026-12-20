"""Manual payment endpoints for customers (plans, instructions, proof submission, history)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.rate_limit import ip_limit
from database.session import get_db
from models.billing import PaymentProof, PaymentRequest, Subscription
from routes.dependencies import CurrentUser, require_csrf, require_trusted_origin
from schemas.billing import (
    PaymentInstructionsResponse,
    PaymentRequestPublic,
    PlanCatalogResponse,
    SubscriptionPublic,
    UserBillingSummaryResponse,
)
from services.billing_service import (
    MAX_PROOF_BYTES,
    get_or_create_payment_settings,
    plan_catalog,
    submit_manual_payment,
    sync_user_subscription_state,
)
from services.email_service import admin_payment_submitted_email, notify_admin

router = APIRouter()
DbSession = Annotated[AsyncSession, Depends(get_db)]
Mutating = [Depends(require_csrf), Depends(require_trusted_origin)]


def _serialize_payment(payment: PaymentRequest, proof: PaymentProof | None) -> PaymentRequestPublic:
    return PaymentRequestPublic(
        id=payment.id,
        plan=payment.plan,
        billing_cycle=payment.billing_cycle,
        amount_inr=payment.amount_inr,
        currency=payment.currency,
        utr=payment.utr,
        payment_date=payment.payment_date,
        status=payment.status,
        rejection_reason=payment.rejection_reason,
        proof_filename=proof.filename if proof else None,
        proof_content_type=proof.content_type if proof else None,
        proof_size_bytes=proof.size_bytes if proof else None,
        created_at=payment.created_at,
        reviewed_at=payment.reviewed_at,
    )


def _private_file_response(data: bytes, content_type: str, filename: str) -> Response:
    disposition = f'inline; filename="{filename}"'
    return Response(
        content=data,
        media_type=content_type,
        headers={
            "Content-Disposition": disposition,
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/plans", response_model=PlanCatalogResponse, summary="Public plan names and INR prices only")
async def get_plan_catalog(db: DbSession) -> PlanCatalogResponse:
    row = await get_or_create_payment_settings(db)
    return PlanCatalogResponse(
        currency="INR",
        is_configured=row.is_configured,
        purchases_enabled=bool(row.is_configured and row.purchases_enabled),
        plans=plan_catalog(row),
    )


@router.get("/instructions", response_model=PaymentInstructionsResponse, summary="Authenticated UPI and bank details")
async def get_payment_instructions(user: CurrentUser, db: DbSession) -> PaymentInstructionsResponse:
    _ = user
    row = await get_or_create_payment_settings(db)
    return PaymentInstructionsResponse(
        currency="INR",
        is_configured=row.is_configured,
        purchases_enabled=bool(row.is_configured and row.purchases_enabled),
        upi_id=row.upi_id,
        has_qr=bool(row.upi_qr_data and row.upi_qr_mime),
        account_holder_name=row.account_holder_name,
        bank_name=row.bank_name,
        account_number=row.account_number,
        ifsc_code=row.ifsc_code,
        plans=plan_catalog(row),
    )


@router.get("/qr", summary="Stream the configured UPI QR image (authenticated only)")
async def get_payment_qr(user: CurrentUser, db: DbSession) -> Response:
    _ = user
    row = await get_or_create_payment_settings(db)
    if not row.upi_qr_data or not row.upi_qr_mime:
        raise HTTPException(status_code=404, detail="UPI QR code has not been configured yet.")
    ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(row.upi_qr_mime, "png")
    return _private_file_response(row.upi_qr_data, row.upi_qr_mime, f"upi-qr.{ext}")


@router.post(
    "/submit",
    response_model=PaymentRequestPublic,
    status_code=status.HTTP_201_CREATED,
    dependencies=[*Mutating, ip_limit("payment-submit", 10)],
    summary="Submit a manual payment claim and proof (always creates Pending status)",
)
async def submit_payment(
    request: Request,
    tasks: BackgroundTasks,
    user: CurrentUser,
    db: DbSession,
    plan: str = Form(...),
    billing_cycle: str = Form(...),
    utr: str = Form(...),
    payment_date: date = Form(...),
    expected_amount_inr: int | None = Form(default=None),
    proof: UploadFile = File(...),
) -> PaymentRequestPublic:
    _ = request
    # Read at most MAX_PROOF_BYTES + 1 so oversized uploads fail without exhausting memory.
    raw = await proof.read(MAX_PROOF_BYTES + 1)
    payment, proof_row = await submit_manual_payment(
        db,
        user=user,
        plan=plan,
        billing_cycle=billing_cycle,
        utr_raw=utr,
        payment_date=payment_date,
        expected_amount_inr=expected_amount_inr,
        proof_bytes=raw,
        filename=proof.filename,
        content_type=proof.content_type,
    )

    admin_to = settings.ADMIN_NOTIFICATION_EMAIL.strip()
    if admin_to:
        tasks.add_task(
            notify_admin,
            admin_payment_submitted_email(
                admin_to,
                payment_id=payment.id,
                user_name=user.display_name,
                user_email=user.email,
                plan=payment.plan,
                billing_cycle=payment.billing_cycle,
                amount_inr=payment.amount_inr,
                utr=payment.utr,
                payment_date=payment.payment_date.isoformat(),
            ),
        )
    return _serialize_payment(payment, proof_row)


@router.get("/mine", response_model=UserBillingSummaryResponse, summary="Current plan, subscriptions, and payment history")
async def get_my_billing(user: CurrentUser, db: DbSession) -> UserBillingSummaryResponse:
    active, scheduled = await sync_user_subscription_state(db, user)
    settings_row = await get_or_create_payment_settings(db)

    subs = (
        await db.scalars(
            select(Subscription)
            .where(Subscription.user_id == user.id)
            .order_by(Subscription.created_at.desc(), Subscription.id.desc())
        )
    ).all()
    payments = (
        await db.scalars(
            select(PaymentRequest)
            .where(PaymentRequest.user_id == user.id)
            .order_by(PaymentRequest.created_at.desc(), PaymentRequest.id.desc())
        )
    ).all()
    proofs_by_id: dict[int, PaymentProof] = {}
    if payments:
        proof_rows = (
            await db.scalars(
                select(PaymentProof).where(PaymentProof.payment_id.in_([p.id for p in payments]))
            )
        ).all()
        proofs_by_id = {pr.payment_id: pr for pr in proof_rows}

    return UserBillingSummaryResponse(
        current_plan=user.current_plan or "free",
        plan_expires_at=user.plan_expires_at,
        has_pending_payment=any(p.status == "pending" for p in payments),
        active_subscription=SubscriptionPublic.model_validate(active) if active else None,
        scheduled_subscription=SubscriptionPublic.model_validate(scheduled) if scheduled else None,
        subscriptions=[SubscriptionPublic.model_validate(s) for s in subs],
        payments=[_serialize_payment(p, proofs_by_id.get(p.id)) for p in payments],
        purchases_enabled=bool(settings_row.is_configured and settings_row.purchases_enabled),
        is_configured=settings_row.is_configured,
        plans=plan_catalog(settings_row),
    )


@router.get("/{payment_id}/proof", summary="Download or view your own uploaded payment proof")
async def get_my_payment_proof(payment_id: int, user: CurrentUser, db: DbSession) -> Response:
    payment = await db.get(PaymentRequest, payment_id)
    if payment is None or payment.user_id != user.id:
        raise HTTPException(status_code=404, detail="Payment proof not found.")
    proof = await db.get(PaymentProof, payment_id)
    if proof is None:
        raise HTTPException(status_code=404, detail="Payment proof not found.")
    return _private_file_response(proof.data, proof.content_type, proof.filename)
