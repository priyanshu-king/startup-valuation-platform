"""Investor Readiness Center records.

``ReadinessItem`` holds one checklist item's status and notes for one startup.
A row exists only once the founder has changed that item; an item without a
row is "not started" (or "not applicable" by default when the framework says it
does not apply at the startup's stage).

``ReadinessSnapshot`` is a point-in-time copy of the scores, saved when the
founder chooses to record progress. Both are always owned by one user and filed
under one of that user's companies.
"""

from sqlalchemy import Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, TimestampMixin


class ReadinessItem(TimestampMixin, Base):
    __tablename__ = "readiness_items"
    __table_args__ = (
        UniqueConstraint("owner_id", "company_id", "item_key", name="uq_readiness_items_company_item"),
        Index("ix_readiness_items_owner_company", "owner_id", "company_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    item_key: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class ReadinessSnapshot(TimestampMixin, Base):
    __tablename__ = "readiness_snapshots"
    __table_args__ = (Index("ix_readiness_snapshots_owner_company", "owner_id", "company_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    fundraising_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    earned_points: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    applicable_points: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    sections_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    framework_version: Mapped[str] = mapped_column(String(30), nullable=False)
