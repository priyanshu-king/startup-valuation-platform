"""Pydantic schemas for manual payments, subscription history, and admin configuration."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.timeutils import UTCDateTime

PlanKey = Literal["pro", "advisor"]
BillingCycle = Literal["monthly", "annual"]
PaymentStatus = Literal["pending", "approved", "rejected"]


class PlanCatalogItem(BaseModel):
    plan: PlanKey
    name: str
    monthly_inr: int
    annual_inr: int


class PlanCatalogResponse(BaseModel):
    currency: str = "INR"
    purchases_enabled: bool
    is_configured: bool
    plans: list[PlanCatalogItem]


class PaymentInstructionsResponse(BaseModel):
    currency: str = "INR"
    is_configured: bool
    purchases_enabled: bool
    upi_id: str
    has_qr: bool
    account_holder_name: str
    bank_name: str
    account_number: str
    ifsc_code: str
    plans: list[PlanCatalogItem]


class PaymentRequestPublic(BaseModel):
    """User-visible payment request representation (never includes internal ``admin_note``)."""

    id: int
    plan: str
    billing_cycle: str
    amount_inr: int
    currency: str
    utr: str
    payment_date: date
    status: str
    rejection_reason: str | None = None
    proof_filename: str | None = None
    proof_content_type: str | None = None
    proof_size_bytes: int | None = None
    created_at: UTCDateTime
    reviewed_at: UTCDateTime | None = None


class SubscriptionPublic(BaseModel):
    id: int
    plan: str
    billing_cycle: str
    status: str
    starts_at: UTCDateTime
    expires_at: UTCDateTime
    payment_id: int
    created_at: UTCDateTime

    model_config = ConfigDict(from_attributes=True)


class UserBillingSummaryResponse(BaseModel):
    current_plan: str
    plan_expires_at: UTCDateTime | None = None
    has_pending_payment: bool
    active_subscription: SubscriptionPublic | None = None
    scheduled_subscription: SubscriptionPublic | None = None
    subscriptions: list[SubscriptionPublic]
    payments: list[PaymentRequestPublic]
    purchases_enabled: bool
    is_configured: bool
    plans: list[PlanCatalogItem]


class AdminPaymentItem(PaymentRequestPublic):
    user_id: int
    user_name: str | None = None
    user_email: str
    admin_note: str | None = None
    reviewed_by_id: int | None = None
    reviewed_by_email: str | None = None
    reviewed_by_name: str | None = None


class AdminApproveInput(BaseModel):
    admin_note: str | None = Field(default=None, max_length=1000)


class AdminRejectInput(BaseModel):
    rejection_reason: str = Field(..., min_length=5, max_length=1000)
    admin_note: str | None = Field(default=None, max_length=1000)


class AdminNoteInput(BaseModel):
    admin_note: str = Field(default="", max_length=1000)


class AdminPaymentActionResponse(BaseModel):
    payment: AdminPaymentItem
    subscription: SubscriptionPublic | None = None


class AdminPaymentSettingsResponse(BaseModel):
    upi_id: str
    has_qr: bool
    account_holder_name: str
    bank_name: str
    account_number: str
    ifsc_code: str
    pro_monthly_inr: int
    pro_annual_inr: int
    advisor_monthly_inr: int
    advisor_annual_inr: int
    is_configured: bool
    purchases_enabled: bool
    updated_by_id: int | None = None
    updated_at: UTCDateTime | None = None


class AdminPaymentSettingsUpdate(BaseModel):
    upi_id: str = Field(..., min_length=1, max_length=120)
    account_holder_name: str = Field(..., min_length=1, max_length=120)
    bank_name: str = Field(..., min_length=1, max_length=120)
    account_number: str = Field(..., min_length=1, max_length=64)
    ifsc_code: str = Field(..., min_length=1, max_length=32)
    pro_monthly_inr: int = Field(..., ge=1, le=1_000_000)
    pro_annual_inr: int = Field(..., ge=1, le=1_000_000)
    advisor_monthly_inr: int = Field(..., ge=1, le=1_000_000)
    advisor_annual_inr: int = Field(..., ge=1, le=1_000_000)
    purchases_enabled: bool = False
