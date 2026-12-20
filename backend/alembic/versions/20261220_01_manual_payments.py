"""Manual payment system with admin approval.

Upgrade (additive, idempotent):
* adds ``users.is_admin``, ``users.current_plan`` and ``users.plan_expires_at``;
* creates ``payment_settings`` (singleton admin-configured UPI/bank details & prices);
* creates ``payment_requests`` (with partial unique index blocking duplicate UTRs
  across ``pending`` and ``approved`` rows while permitting resubmission after rejection);
* creates ``payment_proofs`` (private binary storage for uploaded proofs);
* creates ``subscriptions`` (append-only subscription history with unique ``payment_id``).

Downgrade drops the four billing tables and the three columns on ``users``.
"""

from alembic import op
from sqlalchemy import inspect

revision = "20261220_01"
down_revision = "20261215_01"
branch_labels = None
depends_on = None

TABLES = ("payment_settings", "payment_requests", "payment_proofs", "subscriptions")
USER_COLUMNS = ("plan_expires_at", "current_plan", "is_admin")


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
    present_cols = {c["name"] for c in inspector.get_columns("users")}
    for col in USER_COLUMNS:
        if col in present_cols:
            with op.batch_alter_table("users") as batch:
                batch.drop_column(col)
