"""Owner-scoped saved planning scenarios (planner, runway, fundraising, cap table).

Every scenario kind belongs to one of the owner's startups through
``company_id`` (financial plans and runway since Stage 4; fundraising and cap
tables since the startup-aware fundraising stage). Scenarios saved earlier keep
NULL ("not linked to a startup") until the owner moves them; they are never
assigned automatically. Investors and use-of-funds rows live inside each
scenario's inputs, so they belong to the same startup.
"""

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base, TimestampMixin

SCENARIO_KINDS = ("financial_plan", "runway", "fundraising", "cap_table")
COMPANY_KINDS = SCENARIO_KINDS   # every kind is saved under a startup


class PlanningScenario(TimestampMixin, Base):
    __tablename__ = "planning_scenarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    company_id: Mapped[int | None] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), index=True, nullable=True,
    )
    kind: Mapped[str] = mapped_column(String(30), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Inputs exactly as submitted (validated); results are always recomputed by
    # the server from those inputs, never accepted from the client.
    inputs_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    results_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
