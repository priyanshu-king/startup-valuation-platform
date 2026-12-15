"""Investor Readiness Center.

Upgrade (additive, idempotent): creates ``readiness_items`` and
``readiness_snapshots`` with their indexes. No existing table or row is
changed. Safe on a database the API has already upgraded at startup.

Downgrade drops only these two tables — saved readiness checklists and
progress snapshots are removed; every other record is kept.
"""

from alembic import op
from sqlalchemy import inspect

revision = "20261213_03"
down_revision = "20261213_02"
branch_labels = None
depends_on = None

TABLES = ("readiness_items", "readiness_snapshots")


def upgrade() -> None:
    from models import Base  # noqa: PLC0415

    Base.metadata.create_all(bind=op.get_bind(), tables=[Base.metadata.tables[name] for name in TABLES])


def downgrade() -> None:
    existing = set(inspect(op.get_bind()).get_table_names())
    for name in reversed(TABLES):
        if name in existing:
            op.drop_table(name)
