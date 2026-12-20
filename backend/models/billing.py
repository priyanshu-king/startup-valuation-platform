"""Manual payment configuration, payment requests, private proofs, and subscriptions."""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    false,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, TimestampMixin

DEFAULT_PLACEHOLDER_UPI_ID = "[PLACEHOLDER — Configure UPI ID in Admin Settings]"
DEFAULT_PLACEHOLDER_ACCOUNT_HOLDER = "[PLACEHOLDER — Account Holder Name]"
DEFAULT_PLACEHOLDER_BANK_NAME = "[PLACEHOLDER — Bank Name]"
DEFAULT_PLACEHOLDER_ACCOUNT_NUMBER = "[PLACEHOLDER — Account Number]"
DEFAULT_PLACEHOLDER_IFSC = "[PLACEHOLDER — IFSC Code]"

DEFAULT_PRO_MONTHLY_INR = 999
DEFAULT_PRO_ANNUAL_INR = 9990
DEFAULT_ADVISOR_MONTHLY_INR = 2999
DEFAULT_ADVISOR_ANNUAL_INR = 29990


class PaymentSettings(Base):
    """Singleton (id=1) admin-managed manual payment instructions and plan pricing.

    Starts with clearly marked placeholders and ``purchases_enabled = False`` so
    real purchases remain blocked until an administrator configures actual payment
    details and explicitly enables checkout.
    """

    __tablename__ = "payment_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    upi_id: Mapped[str] = mapped_column(String(120), nullable=False, default=DEFAULT_PLACEHOLDER_UPI_ID)
    upi_qr_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    upi_qr_mime: Mapped[str | None] = mapped_column(String(50), nullable=True)
    account_holder_name: Mapped[str] = mapped_column(
        String(120), nullable=False, default=DEFAULT_PLACEHOLDER_ACCOUNT_HOLDER
    )
    bank_name: Mapped[str] = mapped_column(String(120), nullable=False, default=DEFAULT_PLACEHOLDER_BANK_NAME)
    account_number: Mapped[str] = mapped_column(
        String(64), nullable=False, default=DEFAULT_PLACEHOLDER_ACCOUNT_NUMBER
    )
    ifsc_code: Mapped[str] = mapped_column(String(32), nullable=False, default=DEFAULT_PLACEHOLDER_IFSC)

    pro_monthly_inr: Mapped[int] = mapped_column(Integer, nullable=False, default=DEFAULT_PRO_MONTHLY_INR)
    pro_annual_inr: Mapped[int] = mapped_column(Integer, nullable=False, default=DEFAULT_PRO_ANNUAL_INR)
    advisor_monthly_inr: Mapped[int] = mapped_column(Integer, nullable=False, default=DEFAULT_ADVISOR_MONTHLY_INR)
    advisor_annual_inr: Mapped[int] = mapped_column(Integer, nullable=False, default=DEFAULT_ADVISOR_ANNUAL_INR)

    is_configured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    purchases_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaymentRequest(TimestampMixin, Base):
    """A user-submitted manual payment claim awaiting explicit admin verification.

    The partial unique index ``uq_payment_requests_active_utr`` enforces that a
    normalized UTR cannot exist in more than one ``pending`` or ``approved`` row
    while allowing resubmission after a previous submission was ``rejected``.
    """

    __tablename__ = "payment_requests"
    __table_args__ = (
        Index(
            "uq_payment_requests_active_utr",
            "utr_normalized",
            unique=True,
            sqlite_where=text("status IN ('pending', 'approved')"),
            postgresql_where=text("status IN ('pending', 'approved')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    plan: Mapped[str] = mapped_column(String(20), nullable=False)             # pro | advisor
    billing_cycle: Mapped[str] = mapped_column(String(20), nullable=False)    # monthly | annual
    amount_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="INR", server_default="INR")
    utr: Mapped[str] = mapped_column(String(64), nullable=False)
    utr_normalized: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), index=True, nullable=False, default="pending", server_default="pending")
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Internal admin-only note; must NEVER be serialized to non-admin endpoints.
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaymentProof(Base):
    """Binary payment proof stored privately in the database (never in a public folder)."""

    __tablename__ = "payment_proofs"

    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payment_requests.id", ondelete="CASCADE"), primary_key=True
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(50), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Subscription(TimestampMixin, Base):
    """Append-only subscription history activated exclusively by admin approval.

    ``payment_id`` is UNIQUE so a payment can never activate more than one
    subscription even under concurrent requests.
    """

    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payment_requests.id", ondelete="RESTRICT"), unique=True, nullable=False
    )
    plan: Mapped[str] = mapped_column(String(20), nullable=False)             # pro | advisor
    billing_cycle: Mapped[str] = mapped_column(String(20), nullable=False)    # monthly | annual
    status: Mapped[str] = mapped_column(String(20), index=True, nullable=False)  # active | scheduled | superseded | expired
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
