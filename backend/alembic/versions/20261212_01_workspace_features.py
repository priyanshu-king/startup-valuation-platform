"""Planning scenarios, roadmaps, progress tracker and account settings.

Additive and idempotent: creates any missing tables (planning_scenarios,
roadmaps, projects, milestones, tasks) and adds missing nullable / defaulted
columns (users.display_name, users.avatar_data_url, users.preferences_json,
auth_sessions.created_at / last_seen_at / user_agent). Existing rows are never
modified or deleted. Safe to run on a database the API has already
self-healed at startup.
"""

from alembic import op

revision = "20261212_01"
down_revision = "20261028_01"
branch_labels = None
depends_on = None

NEW_TABLES = ("tasks", "milestones", "projects", "roadmaps", "planning_scenarios")


def upgrade() -> None:
    from database.session import _add_missing_columns  # noqa: PLC0415
    from models import Base  # noqa: PLC0415

    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    _add_missing_columns(bind)


def downgrade() -> None:
    # Only drops the tables this revision introduced; columns added to users and
    # auth_sessions are left in place because dropping them would destroy data.
    from sqlalchemy import inspect  # noqa: PLC0415

    existing = set(inspect(op.get_bind()).get_table_names())
    for table in NEW_TABLES:
        if table in existing:
            op.drop_table(table)
