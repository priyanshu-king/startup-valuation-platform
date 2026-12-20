"""Bootstrap or revoke explicit administrator access from the server shell.

Usage (from ``backend/``):
    python scripts/promote_admin.py --email founder@example.com
    python scripts/promote_admin.py --email founder@example.com --revoke

There is intentionally NO public HTTP endpoint to grant admin privileges.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from database.session import AsyncSessionLocal, ensure_schema  # noqa: E402
from models.security import User  # noqa: E402


async def set_admin_flag(db: AsyncSession, email: str, *, grant: bool) -> User | None:
    normalized = email.strip().lower()
    user = await db.scalar(select(User).where(User.email == normalized))
    if user is None:
        return None
    user.is_admin = bool(grant)
    await db.flush()
    return user


async def _main() -> int:
    parser = argparse.ArgumentParser(description="Grant or revoke users.is_admin for an existing account.")
    parser.add_argument("--email", required=True, help="Email address of an existing registered user.")
    parser.add_argument("--revoke", action="store_true", help="Revoke administrator access instead of granting it.")
    args = parser.parse_args()

    await ensure_schema()
    async with AsyncSessionLocal() as db:
        user = await set_admin_flag(db, args.email, grant=not args.revoke)
        if user is None:
            print(f"Error: no account found for {args.email.strip().lower()}", file=sys.stderr)
            return 1
        await db.commit()
        state = "REVOKED" if args.revoke else "GRANTED"
        print(f"Admin access {state} for user #{user.id} ({user.email}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
