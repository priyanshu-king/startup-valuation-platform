"""Company management (Stage 2).

Upgrade (additive, idempotent, no data removed):
  * creates ``companies`` (unique per owner on the normalised name, indexed on owner)
  * adds nullable, indexed ``company_id`` to ``startup_profiles`` and ``valuation_results``
  * backfills: one company per (owner, normalised name) from existing owned
    profiles; links those profiles and their valuations. Rows without an owner
    stay unlinked and invisible, as before.
Safe on a database the API has already upgraded at startup.

Downgrade removes only what this revision added: the two ``company_id``
columns (and their indexes) and the ``companies`` table. Every profile,
valuation and report row is kept; the link to companies and any company
edits/renames made in the app are lost (profiles keep the names they were
saved with, which is how the app grouped startups before Stage 2).
"""

from alembic import op
from sqlalchemy import inspect

revision = "20261213_01"
down_revision = "20261212_01"
branch_labels = None
depends_on = None

LINKED_TABLES = ("startup_profiles", "valuation_results")


def upgrade() -> None:
    from database.session import _add_missing_columns  # noqa: PLC0415
    from models import Base  # noqa: PLC0415
    from services.company_service import backfill_companies  # noqa: PLC0415

    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    _add_missing_columns(bind)
    backfill_companies(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    for table in LINKED_TABLES:
        if "company_id" not in {c["name"] for c in inspector.get_columns(table)}:
            continue
        index_names = [ix["name"] for ix in inspector.get_indexes(table) if ix["column_names"] == ["company_id"]]
        with op.batch_alter_table(table) as batch:
            for name in index_names:
                batch.drop_index(name)
            batch.drop_column("company_id")
    if "companies" in set(inspect(bind).get_table_names()):
        op.drop_table("companies")
