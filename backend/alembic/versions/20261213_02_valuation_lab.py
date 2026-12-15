"""Valuation Lab (Stage 3).

Upgrade (additive, idempotent): creates ``valuation_lab_runs`` with its
indexes. No existing table or row is changed. Safe on a database the API has
already upgraded at startup.

Downgrade drops only ``valuation_lab_runs`` — saved Lab analyses are removed;
every other record is kept.
"""

from alembic import op
from sqlalchemy import inspect

revision = "20261213_02"
down_revision = "20261213_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from models import Base  # noqa: PLC0415

    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, tables=[Base.metadata.tables["valuation_lab_runs"]])


def downgrade() -> None:
    if "valuation_lab_runs" in set(inspect(op.get_bind()).get_table_names()):
        op.drop_table("valuation_lab_runs")
