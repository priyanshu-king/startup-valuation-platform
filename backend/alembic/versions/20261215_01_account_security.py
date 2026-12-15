"""Account security (Phase 4A).

Upgrade (additive, idempotent):
* adds a nullable ``users.email_verified_at`` column — existing accounts keep
  NULL ("not verified yet") and no row is changed;
* creates ``account_tokens`` (hashed, single-use password-reset and
  email-verification tokens);
* creates ``rate_limit_buckets`` (request counters shared by every API
  instance).
Safe on a database the API has already upgraded at startup.

Downgrade drops the two new tables and the new column. Users, sessions and all
workspace records are kept; only verification state, outstanding email links
and rate-limit counters are lost.
"""

from alembic import op
from sqlalchemy import inspect

revision = "20261215_01"
down_revision = "20261213_04"
branch_labels = None
depends_on = None

TABLES = ("account_tokens", "rate_limit_buckets")


def upgrade() -> None:
    from database.session import _add_missing_columns  # noqa: PLC0415
    from models import Base  # noqa: PLC0415

    bind = op.get_bind()
    _add_missing_columns(bind)
    Base.metadata.create_all(bind=bind, tables=[Base.metadata.tables[name] for name in TABLES])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing = set(inspector.get_table_names())
    for name in reversed(TABLES):
        if name in existing:
            op.drop_table(name)
    if "email_verified_at" in {c["name"] for c in inspector.get_columns("users")}:
        with op.batch_alter_table("users") as batch:
            batch.drop_column("email_verified_at")
