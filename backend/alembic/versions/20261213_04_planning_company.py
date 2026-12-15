"""Financial planning linked to startups (Stage 4).

Upgrade (additive, idempotent): adds a nullable, indexed ``company_id`` column
to ``planning_scenarios``. No row is changed: every scenario saved before this
revision keeps ``company_id`` NULL and is shown as "Not linked to a startup"
until its owner moves it. Safe on a database the API has already upgraded at
startup.

Downgrade removes only that column (and its index); every scenario row is
kept, and only the link to a startup is lost.
"""

from alembic import op
from sqlalchemy import inspect

revision = "20261213_04"
down_revision = "20261213_03"
branch_labels = None
depends_on = None

TABLE = "planning_scenarios"


def upgrade() -> None:
    from database.session import _add_missing_columns  # noqa: PLC0415
    from models import Base  # noqa: F401, PLC0415

    _add_missing_columns(op.get_bind())


def downgrade() -> None:
    inspector = inspect(op.get_bind())
    if "company_id" not in {c["name"] for c in inspector.get_columns(TABLE)}:
        return
    index_names = [ix["name"] for ix in inspector.get_indexes(TABLE) if ix["column_names"] == ["company_id"]]
    with op.batch_alter_table(TABLE) as batch:
        for name in index_names:
            batch.drop_index(name)
        batch.drop_column("company_id")
