"""Company (startup) owned by one user.

A company is the stable identity a founder manages: its valuations, profile
snapshots and reports point at it through ``company_id``. Names are unique per
owner after normalisation (trimmed, inner spaces collapsed, case-folded) via
``name_key``, so "Acme Labs" and " acme  labs" are the same startup.
"""

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, TimestampMixin


def company_name_key(name: str) -> str:
    """Normalised form used for per-owner uniqueness."""
    return " ".join((name or "").split()).casefold()


class Company(TimestampMixin, Base):
    __tablename__ = "companies"
    __table_args__ = (UniqueConstraint("owner_id", "name_key", name="uq_companies_owner_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    name_key: Mapped[str] = mapped_column(String(200), nullable=False)
    industry: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    founded_year: Mapped[int] = mapped_column(Integer, nullable=False)
    business_model: Mapped[str] = mapped_column(String(50), nullable=False)
    stage: Mapped[str] = mapped_column(String(30), nullable=False)
