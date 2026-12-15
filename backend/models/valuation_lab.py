"""Saved Valuation Lab analyses (DCF, VC Method, Scorecard).

One row per saved analysis, always owned by one user and filed under one of
that user's companies. Inputs and the full result are stored as JSON so a
saved run shows exactly what was calculated, under the formula version it was
calculated with.
"""

from sqlalchemy import Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, TimestampMixin


class ValuationLabRun(TimestampMixin, Base):
    __tablename__ = "valuation_lab_runs"
    __table_args__ = (Index("ix_valuation_lab_runs_owner_company", "owner_id", "company_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    method: Mapped[str] = mapped_column(String(20), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    headline_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    inputs_json: Mapped[str] = mapped_column(Text, nullable=False)
    result_json: Mapped[str] = mapped_column(Text, nullable=False)
    formula_version: Mapped[str] = mapped_column(String(30), nullable=False)
